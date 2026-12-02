package main

import (
	"encoding/json"
	"os"
	"sync"
)

// AuditEntry is one line of the audit log: who called what, how much it cost.
// It holds no prompt or reply text unless audit.log_content is turned on.
type AuditEntry struct {
	Time             string         `json:"ts"`
	RequestID        string         `json:"request_id"`
	Department       string         `json:"department"`
	Model            string         `json:"model"`
	Stream           bool           `json:"stream"`
	Status           int            `json:"status"`
	Outcome          string         `json:"outcome"` // ok | budget_exceeded | upstream_error | bad_request
	PromptTokens     int            `json:"prompt_tokens"`
	CompletionTokens int            `json:"completion_tokens"`
	CostUSD          float64        `json:"cost_usd"`
	UsageEstimated   bool           `json:"usage_estimated"` // true when the provider sent no usage and tokens were estimated
	PriceKnown       bool           `json:"price_known"`     // false when the default price was used
	SpentUSD         float64        `json:"month_spent_usd"`
	BudgetUSD        float64        `json:"month_budget_usd"`
	Redactions       map[string]int `json:"redactions,omitempty"`
	DurationMS       int64          `json:"duration_ms"`
	Messages         any            `json:"messages,omitempty"`
}

type AuditLog struct {
	mu sync.Mutex
	f  *os.File
}

func OpenAuditLog(path string) (*AuditLog, error) {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err != nil {
		return nil, err
	}
	return &AuditLog{f: f}, nil
}

func (a *AuditLog) Write(e AuditEntry) error {
	line, err := json.Marshal(e)
	if err != nil {
		return err
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	_, err = a.f.Write(append(line, '\n'))
	return err
}

func (a *AuditLog) Close() error { return a.f.Close() }
