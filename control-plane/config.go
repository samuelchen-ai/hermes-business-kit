package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"regexp"
	"strings"
)

// Config is the whole configuration, read from one JSON file.
// Secrets never appear in it: keys are named by environment variable.
type Config struct {
	Listen      string           `json:"listen"`
	Upstream    UpstreamConfig   `json:"upstream"`
	Departments []DepartmentConf `json:"departments"`
	Pricing     PricingConfig    `json:"pricing"`
	Redaction   RedactionConfig  `json:"redaction"`
	Audit       AuditConfig      `json:"audit"`
	StateFile   string           `json:"state_file"`
	// MaxRequestBytes caps a request body. Default 10 MiB.
	MaxRequestBytes int64 `json:"max_request_bytes"`
}

type UpstreamConfig struct {
	// BaseURL of the provider's OpenAI-compatible API, including /v1.
	BaseURL string `json:"base_url"`
	// APIKeyEnv names the environment variable holding the provider key.
	APIKeyEnv string `json:"api_key_env"`
	// TimeoutSeconds bounds one upstream call. Default 600.
	TimeoutSeconds int `json:"timeout_seconds"`
}

type DepartmentConf struct {
	Name string `json:"name"`
	// KeyEnv names the environment variable holding this department's key,
	// the value its Hermes profile sends as "Authorization: Bearer ...".
	KeyEnv string `json:"key_env"`
	// MonthlyBudgetUSD is the spending limit per calendar month (UTC). 0 means no limit.
	MonthlyBudgetUSD float64 `json:"monthly_budget_usd"`
}

// Price is in US dollars per million tokens.
type Price struct {
	InputPerMTok  float64 `json:"input_per_mtok"`
	OutputPerMTok float64 `json:"output_per_mtok"`
}

type PricingConfig struct {
	Models map[string]Price `json:"models"`
	// Default is used for a model with no entry, so an unknown model is
	// never free. Set it at least as high as your most expensive model.
	Default Price `json:"default"`
}

type RedactionConfig struct {
	Enabled bool `json:"enabled"`
	Emails  bool `json:"emails"`
	// EmailAllowDomains lists domains whose addresses are left alone, typically
	// your own: the assistant has to be able to tell people to write to
	// support@yourcompany.com. Subdomains are included.
	EmailAllowDomains []string `json:"email_allow_domains"`
	Secrets           bool     `json:"secrets"`
	// Custom patterns: name -> regular expression. Matches become [REDACTED_<NAME>].
	Custom map[string]string `json:"custom"`
}

type AuditConfig struct {
	Path string `json:"path"`
	// LogContent also writes the (already redacted) request messages. Off by default.
	LogContent bool `json:"log_content"`
}

var nameRE = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,62}$`)

// LoadConfig reads and validates the file, then resolves keys from the environment.
func LoadConfig(path string, getenv func(string) string) (*Config, map[string]string, string, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, nil, "", fmt.Errorf("read config: %w", err)
	}
	var cfg Config
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&cfg); err != nil {
		return nil, nil, "", fmt.Errorf("parse config %s: %w", path, err)
	}
	keys, upstreamKey, err := cfg.resolve(getenv)
	if err != nil {
		return nil, nil, "", err
	}
	return &cfg, keys, upstreamKey, nil
}

// resolve applies defaults, validates, and returns department key -> name and the upstream key.
func (c *Config) resolve(getenv func(string) string) (map[string]string, string, error) {
	if c.Listen == "" {
		c.Listen = "127.0.0.1:8787"
	}
	if c.MaxRequestBytes <= 0 {
		c.MaxRequestBytes = 10 << 20
	}
	if c.Upstream.TimeoutSeconds <= 0 {
		c.Upstream.TimeoutSeconds = 600
	}
	if c.StateFile == "" {
		c.StateFile = "spend.json"
	}
	if c.Audit.Path == "" {
		c.Audit.Path = "audit.jsonl"
	}
	u, err := url.Parse(c.Upstream.BaseURL)
	if err != nil || (u.Scheme != "https" && u.Scheme != "http") || u.Host == "" {
		return nil, "", errors.New("upstream.base_url must be an http(s) URL such as https://openrouter.ai/api/v1")
	}
	c.Upstream.BaseURL = strings.TrimRight(c.Upstream.BaseURL, "/")
	if c.Upstream.APIKeyEnv == "" {
		return nil, "", errors.New("upstream.api_key_env is required")
	}
	upstreamKey := getenv(c.Upstream.APIKeyEnv)
	if upstreamKey == "" {
		return nil, "", fmt.Errorf("environment variable %s (upstream.api_key_env) is not set", c.Upstream.APIKeyEnv)
	}
	if len(c.Departments) == 0 {
		return nil, "", errors.New("at least one department is required")
	}
	if c.Pricing.Default.InputPerMTok <= 0 || c.Pricing.Default.OutputPerMTok <= 0 {
		return nil, "", errors.New("pricing.default must have positive input_per_mtok and output_per_mtok, so an unlisted model is never free")
	}
	keys := map[string]string{}
	names := map[string]bool{}
	for _, d := range c.Departments {
		if !nameRE.MatchString(d.Name) {
			return nil, "", fmt.Errorf("department name %q must be lowercase letters, digits, dashes or underscores", d.Name)
		}
		if names[d.Name] {
			return nil, "", fmt.Errorf("department %q is listed twice", d.Name)
		}
		names[d.Name] = true
		if d.MonthlyBudgetUSD < 0 {
			return nil, "", fmt.Errorf("department %q: monthly_budget_usd cannot be negative", d.Name)
		}
		key := getenv(d.KeyEnv)
		if d.KeyEnv == "" || key == "" {
			return nil, "", fmt.Errorf("department %q: environment variable %q (key_env) is not set", d.Name, d.KeyEnv)
		}
		if len(key) < 16 {
			return nil, "", fmt.Errorf("department %q: the key in %s is shorter than 16 characters", d.Name, d.KeyEnv)
		}
		if key == upstreamKey {
			return nil, "", fmt.Errorf("department %q: its key must not be the provider key", d.Name)
		}
		if other, dup := keys[key]; dup {
			return nil, "", fmt.Errorf("departments %q and %q share the same key", other, d.Name)
		}
		keys[key] = d.Name
	}
	for name, expr := range c.Redaction.Custom {
		if _, err := regexp.Compile(expr); err != nil {
			return nil, "", fmt.Errorf("redaction.custom[%q]: %w", name, err)
		}
	}
	return keys, upstreamKey, nil
}

func (c *Config) budgetFor(department string) float64 {
	for _, d := range c.Departments {
		if d.Name == department {
			return d.MonthlyBudgetUSD
		}
	}
	return 0
}

// cost returns the estimated dollars for a call and whether the model had its own price.
func (c *Config) cost(model string, promptTokens, completionTokens int) (float64, bool) {
	p, known := c.Pricing.Models[model]
	if !known {
		p = c.Pricing.Default
	}
	return (float64(promptTokens)*p.InputPerMTok + float64(completionTokens)*p.OutputPerMTok) / 1e6, known
}
