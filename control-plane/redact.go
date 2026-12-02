package main

import (
	"encoding/json"
	"regexp"
	"sort"
	"strings"
)

// Redactor replaces sensitive text in outgoing requests before they leave the building.
type Redactor struct {
	rules []redactRule
}

type redactRule struct {
	kind string // counted and logged under this name
	re   *regexp.Regexp
	repl string
	keep func(match string) bool // when set and true, the match is left as it is
}

var (
	emailRE = regexp.MustCompile(`[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}`)

	// Common credential shapes. Deliberately specific: a redactor that fires on
	// ordinary text makes answers worse and gets switched off.
	secretREs = []*regexp.Regexp{
		regexp.MustCompile(`-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----`),
		regexp.MustCompile(`\bsk-(?:ant-|proj-|or-)?[A-Za-z0-9_\-]{20,}\b`),                        // OpenAI / Anthropic / OpenRouter style
		regexp.MustCompile(`\bxox[abeprs]-[A-Za-z0-9\-]{10,}\b`),                                   // Slack
		regexp.MustCompile(`\bxapp-[0-9]-[A-Za-z0-9\-]{10,}\b`),                                    // Slack app-level
		regexp.MustCompile(`\bgh[pousr]_[A-Za-z0-9]{30,}\b`),                                       // GitHub
		regexp.MustCompile(`\bgithub_pat_[A-Za-z0-9_]{30,}\b`),                                     // GitHub fine-grained
		regexp.MustCompile(`\b(?:AKIA|ASIA)[0-9A-Z]{16}\b`),                                        // AWS access key id
		regexp.MustCompile(`\bAIza[0-9A-Za-z_\-]{35}\b`),                                           // Google API key
		regexp.MustCompile(`\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b`), // JWT
		regexp.MustCompile(`(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{20,}=*`),                             // Authorization header pasted into chat
	}
)

func NewRedactor(cfg RedactionConfig) *Redactor {
	r := &Redactor{}
	if !cfg.Enabled {
		return r
	}
	if cfg.Secrets {
		for _, re := range secretREs {
			r.rules = append(r.rules, redactRule{kind: "secret", re: re, repl: "[REDACTED_SECRET]"})
		}
	}
	if cfg.Emails {
		var allowed []string
		for _, d := range cfg.EmailAllowDomains {
			if d = strings.ToLower(strings.TrimPrefix(strings.TrimSpace(d), "@")); d != "" {
				allowed = append(allowed, d)
			}
		}
		keep := func(address string) bool {
			at := strings.LastIndex(address, "@")
			domain := strings.ToLower(address[at+1:])
			for _, d := range allowed {
				if domain == d || strings.HasSuffix(domain, "."+d) {
					return true
				}
			}
			return false
		}
		r.rules = append(r.rules, redactRule{kind: "email", re: emailRE, repl: "[REDACTED_EMAIL]", keep: keep})
	}
	names := make([]string, 0, len(cfg.Custom))
	for name := range cfg.Custom {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		kind := strings.ToLower(name)
		r.rules = append(r.rules, redactRule{kind: kind, re: regexp.MustCompile(cfg.Custom[name]), repl: "[REDACTED_" + strings.ToUpper(name) + "]"})
	}
	return r
}

// Text redacts one string and adds what it replaced to counts.
func (r *Redactor) Text(s string, counts map[string]int) string {
	for _, rule := range r.rules {
		s = rule.re.ReplaceAllStringFunc(s, func(match string) string {
			if rule.keep != nil && rule.keep(match) {
				return match
			}
			counts[rule.kind]++
			return rule.repl
		})
	}
	return s
}

// Messages redacts the text of every message in a chat-completions "messages" array, in place.
// It handles string content, the multi-part form ([{type:"text",text:"..."}]), and the arguments
// of tool calls. Anything it does not recognise is left untouched.
func (r *Redactor) Messages(messages []any, counts map[string]int) {
	if len(r.rules) == 0 {
		return
	}
	for _, m := range messages {
		msg, ok := m.(map[string]any)
		if !ok {
			continue
		}
		switch content := msg["content"].(type) {
		case string:
			msg["content"] = r.Text(content, counts)
		case []any:
			for _, part := range content {
				if p, ok := part.(map[string]any); ok {
					if text, ok := p["text"].(string); ok {
						p["text"] = r.Text(text, counts)
					}
				}
			}
		}
		if calls, ok := msg["tool_calls"].([]any); ok {
			for _, call := range calls {
				if c, ok := call.(map[string]any); ok {
					if fn, ok := c["function"].(map[string]any); ok {
						if args, ok := fn["arguments"].(string); ok {
							fn["arguments"] = r.Text(args, counts)
						}
					}
				}
			}
		}
	}
}

// decodeJSONObject parses a JSON object keeping numbers exact, so re-encoding does not change them.
func decodeJSONObject(raw []byte) (map[string]any, error) {
	dec := json.NewDecoder(strings.NewReader(string(raw)))
	dec.UseNumber()
	var obj map[string]any
	if err := dec.Decode(&obj); err != nil {
		return nil, err
	}
	return obj, nil
}
