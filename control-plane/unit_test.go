package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRedactorPatterns(t *testing.T) {
	r := NewRedactor(RedactionConfig{Enabled: true, Emails: true, Secrets: true,
		Custom: map[string]string{"employee_id": `\bEMP-\d{6}\b`}})
	// Token-shaped fixtures are split in two so secret scanners do not take them for real ones.
	redacted := map[string]string{
		"reach me at a.b+tag@mail.example.co.uk please":                          "[REDACTED_EMAIL]",
		"sk-ant-api03-abcdefghijklmnopqrstuvwx":                                  "[REDACTED_SECRET]",
		"gh" + "p_abcdefghijklmnopqrstuvwxyz0123456789":                          "[REDACTED_SECRET]",
		"AKIAIOSFODNN7EXAMPLE":                                                   "[REDACTED_SECRET]",
		"xapp-1-A0B1C2D3E4-1234567890-abcdef":                                    "[REDACTED_SECRET]",
		"Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123":                   "[REDACTED_SECRET]",
		"-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----": "[REDACTED_SECRET]",
		"my id is EMP-123456":                                                    "[REDACTED_EMPLOYEE_ID]",
	}
	for in, want := range redacted {
		counts := map[string]int{}
		if out := r.Text(in, counts); !strings.Contains(out, want) || len(counts) == 0 {
			t.Errorf("%q -> %q, want it to contain %s", in, out, want)
		}
	}
	untouched := []string{
		"The kettle costs $89 and ships in 3-5 days.",
		"Order #A-20261202-7781 was placed at 10:30.",
		"Use the ask-the-docs channel, see return-policy.md",
		"退貨要多久才會收到退款？",
	}
	for _, in := range untouched {
		counts := map[string]int{}
		if out := r.Text(in, counts); out != in {
			t.Errorf("ordinary text was changed: %q -> %q", in, out)
		}
	}
}

func TestEmailAllowDomainsKeepsYourOwnAddresses(t *testing.T) {
	r := NewRedactor(RedactionConfig{Enabled: true, Emails: true, EmailAllowDomains: []string{"Kettleandkiln.example", "@partner.example"}})
	counts := map[string]int{}
	in := "Write to returns@kettleandkiln.example or help@eu.kettleandkiln.example or bob@partner.example; customer is jane@gmail.example, and evil@notkettleandkiln.example"
	out := r.Text(in, counts)
	for _, kept := range []string{"returns@kettleandkiln.example", "help@eu.kettleandkiln.example", "bob@partner.example"} {
		if !strings.Contains(out, kept) {
			t.Errorf("%s was redacted although its domain is allowed: %s", kept, out)
		}
	}
	for _, gone := range []string{"jane@gmail.example", "evil@notkettleandkiln.example"} {
		if strings.Contains(out, gone) {
			t.Errorf("%s was kept: %s", gone, out)
		}
	}
	if counts["email"] != 2 {
		t.Errorf("counted %d redactions, want 2", counts["email"])
	}
}

func TestRedactorDisabledDoesNothing(t *testing.T) {
	r := NewRedactor(RedactionConfig{Enabled: false, Emails: true, Secrets: true})
	counts := map[string]int{}
	if out := r.Text("a@b.example sk-abcdefghijklmnopqrstuvwxyz", counts); out != "a@b.example sk-abcdefghijklmnopqrstuvwxyz" || len(counts) != 0 {
		t.Errorf("disabled redactor changed text: %q", out)
	}
}

func TestRedactsToolCallArguments(t *testing.T) {
	r := NewRedactor(RedactionConfig{Enabled: true, Emails: true})
	messages := []any{map[string]any{"role": "assistant", "tool_calls": []any{
		map[string]any{"function": map[string]any{"name": "send", "arguments": `{"to":"x@y.example"}`}}}}}
	counts := map[string]int{}
	r.Messages(messages, counts)
	args := messages[0].(map[string]any)["tool_calls"].([]any)[0].(map[string]any)["function"].(map[string]any)["arguments"].(string)
	if strings.Contains(args, "x@y.example") || counts["email"] != 1 {
		t.Errorf("tool call arguments not redacted: %s", args)
	}
}

func validConfig() *Config {
	return &Config{
		Upstream:    UpstreamConfig{BaseURL: "https://provider.example/v1/", APIKeyEnv: "P"},
		Departments: []DepartmentConf{{Name: "sales", KeyEnv: "S", MonthlyBudgetUSD: 50}},
		Pricing:     PricingConfig{Default: Price{1, 2}},
	}
}

func TestConfigValidation(t *testing.T) {
	env := map[string]string{"P": "provider-key-0123456789", "S": "sales-key-0123456789abc", "T": "short"}
	get := func(k string) string { return env[k] }

	c := validConfig()
	keys, upstream, err := c.resolve(get)
	if err != nil || upstream != env["P"] || keys[env["S"]] != "sales" {
		t.Fatalf("valid config rejected: %v", err)
	}
	if c.Listen != "127.0.0.1:8787" || c.Upstream.BaseURL != "https://provider.example/v1" {
		t.Errorf("defaults not applied: listen %q base %q", c.Listen, c.Upstream.BaseURL)
	}

	bad := map[string]func(*Config){
		"missing provider key": func(c *Config) { c.Upstream.APIKeyEnv = "NOPE" },
		"bad url":              func(c *Config) { c.Upstream.BaseURL = "provider.example" },
		"no departments":       func(c *Config) { c.Departments = nil },
		"free default price":   func(c *Config) { c.Pricing.Default = Price{} },
		"bad department name":  func(c *Config) { c.Departments[0].Name = "Sales Team" },
		"short department key": func(c *Config) { c.Departments[0].KeyEnv = "T" },
		"dept key = provider":  func(c *Config) { c.Departments[0].KeyEnv = "P" },
		"negative budget":      func(c *Config) { c.Departments[0].MonthlyBudgetUSD = -1 },
		"duplicate key":        func(c *Config) { c.Departments = append(c.Departments, DepartmentConf{Name: "ops", KeyEnv: "S"}) },
		"duplicate name":       func(c *Config) { c.Departments = append(c.Departments, c.Departments[0]) },
		"bad custom redaction": func(c *Config) { c.Redaction.Custom = map[string]string{"x": "("} },
	}
	for name, mutate := range bad {
		c := validConfig()
		mutate(c)
		if _, _, err := c.resolve(get); err == nil {
			t.Errorf("%s: accepted, want an error", name)
		}
	}
}

func TestLoadConfigRejectsUnknownFields(t *testing.T) {
	path := filepath.Join(t.TempDir(), "config.json")
	os.WriteFile(path, []byte(`{"upstream":{"base_url":"https://p.example/v1","api_key_env":"P"},"departmnets":[]}`), 0o600)
	if _, _, _, err := LoadConfig(path, func(string) string { return "provider-key-0123456789" }); err == nil {
		t.Error("a misspelled field was accepted")
	}
}

func TestExampleConfigIsValid(t *testing.T) {
	env := map[string]string{
		"OPENROUTER_API_KEY": "provider-key-0123456789",
		"HBK_KEY_SUPPORT":    "support-key-0123456789abc",
		"HBK_KEY_SALES":      "sales-key-0123456789abcde",
	}
	if _, _, _, err := LoadConfig("config.example.json", func(k string) string { return env[k] }); err != nil {
		t.Errorf("config.example.json does not load: %v", err)
	}
}

func TestLedgerRefusesACorruptStateFile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "spend.json")
	os.WriteFile(path, []byte("{not json"), 0o600)
	if _, err := OpenLedger(path, nil); err == nil {
		t.Error("a corrupt state file was accepted, which would reset every budget")
	}
}

func TestMetricsLabelEscaping(t *testing.T) {
	m := NewMetrics()
	m.Add("hbk_requests_total", 1, "department", `a"b`, "model", "x\ny", "outcome", "ok")
	var b strings.Builder
	m.Render(&b)
	if !strings.Contains(b.String(), `department="a\"b",model="x\ny"`) {
		t.Errorf("labels not escaped:\n%s", b.String())
	}
}
