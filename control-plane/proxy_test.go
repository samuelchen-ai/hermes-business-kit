package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

const (
	salesKey    = "dept-sales-0123456789abcdef"
	supportKey  = "dept-support-0123456789abcdef"
	providerKey = "provider-secret-0123456789abcdef"
)

// fakeUpstream stands in for the model provider. It records what it was sent.
type fakeUpstream struct {
	mu       sync.Mutex
	requests []map[string]any
	auth     []string
	status   int
	noUsage  bool
}

func (f *fakeUpstream) handler(w http.ResponseWriter, r *http.Request) {
	raw, _ := io.ReadAll(r.Body)
	var body map[string]any
	json.Unmarshal(raw, &body)
	f.mu.Lock()
	f.requests = append(f.requests, body)
	f.auth = append(f.auth, r.Header.Get("Authorization"))
	status, noUsage := f.status, f.noUsage
	f.mu.Unlock()

	if r.URL.Path == "/v1/models" {
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"object":"list","data":[{"id":"test-model"}]}`)
		return
	}
	if status != 0 {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		io.WriteString(w, `{"error":{"message":"provider says no","type":"server_error"}}`)
		return
	}
	if stream, _ := body["stream"].(bool); stream {
		w.Header().Set("Content-Type", "text/event-stream")
		flusher := w.(http.Flusher)
		for _, piece := range []string{"Hel", "lo"} {
			io.WriteString(w, `data: {"choices":[{"delta":{"content":"`+piece+`"}}]}`+"\n\n")
			flusher.Flush()
		}
		if opts, _ := body["stream_options"].(map[string]any); opts != nil && opts["include_usage"] == true && !noUsage {
			io.WriteString(w, `data: {"choices":[],"usage":{"prompt_tokens":1000,"completion_tokens":500}}`+"\n\n")
		}
		io.WriteString(w, "data: [DONE]\n\n")
		return
	}
	w.Header().Set("Content-Type", "application/json")
	if noUsage {
		io.WriteString(w, `{"choices":[{"message":{"role":"assistant","content":"Hello"}}]}`)
		return
	}
	io.WriteString(w, `{"choices":[{"message":{"role":"assistant","content":"Hello"}}],"usage":{"prompt_tokens":1000,"completion_tokens":500}}`)
}

type harness struct {
	t        *testing.T
	upstream *fakeUpstream
	proxy    *httptest.Server
	server   *Server
	dir      string
	clock    time.Time
}

func newHarness(t *testing.T, mutate func(*Config)) *harness {
	t.Helper()
	h := &harness{t: t, upstream: &fakeUpstream{}, dir: t.TempDir(), clock: time.Date(2026, 12, 2, 10, 0, 0, 0, time.UTC)}
	up := httptest.NewServer(http.HandlerFunc(h.upstream.handler))
	t.Cleanup(up.Close)

	cfg := &Config{
		Upstream: UpstreamConfig{BaseURL: up.URL + "/v1", APIKeyEnv: "PROVIDER_KEY"},
		Departments: []DepartmentConf{
			{Name: "sales", KeyEnv: "SALES_KEY", MonthlyBudgetUSD: 0.01},
			{Name: "support", KeyEnv: "SUPPORT_KEY", MonthlyBudgetUSD: 0},
		},
		// test-model: $2 per million prompt tokens, $6 per million completion tokens.
		// 1000 prompt + 500 completion = $0.002 + $0.003 = $0.005 per call.
		Pricing:   PricingConfig{Models: map[string]Price{"test-model": {2, 6}}, Default: Price{10, 30}},
		Redaction: RedactionConfig{Enabled: true, Emails: true, Secrets: true},
		StateFile: filepath.Join(h.dir, "spend.json"),
		Audit:     AuditConfig{Path: filepath.Join(h.dir, "audit.jsonl")},
	}
	if mutate != nil {
		mutate(cfg)
	}
	env := map[string]string{"PROVIDER_KEY": providerKey, "SALES_KEY": salesKey, "SUPPORT_KEY": supportKey}
	keys, upstreamKey, err := cfg.resolve(func(k string) string { return env[k] })
	if err != nil {
		t.Fatal(err)
	}
	now := func() time.Time { return h.clock }
	ledger, err := OpenLedger(cfg.StateFile, now)
	if err != nil {
		t.Fatal(err)
	}
	audit, err := OpenAuditLog(cfg.Audit.Path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { audit.Close() })
	h.server = &Server{cfg: cfg, keys: keys, upstreamKey: upstreamKey, ledger: ledger, audit: audit,
		metrics: NewMetrics(), redactor: NewRedactor(cfg.Redaction), now: now, client: up.Client()}
	h.proxy = httptest.NewServer(h.server.Handler())
	t.Cleanup(h.proxy.Close)
	return h
}

func (h *harness) chat(key string, body string) (*http.Response, string) {
	h.t.Helper()
	req, _ := http.NewRequest(http.MethodPost, h.proxy.URL+"/v1/chat/completions", strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	if key != "" {
		req.Header.Set("Authorization", "Bearer "+key)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		h.t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	return resp, string(raw)
}

func (h *harness) auditLines() []AuditEntry {
	h.t.Helper()
	raw, _ := os.ReadFile(h.server.cfg.Audit.Path)
	var out []AuditEntry
	for _, line := range bytes.Split(bytes.TrimSpace(raw), []byte("\n")) {
		if len(line) == 0 {
			continue
		}
		var e AuditEntry
		if err := json.Unmarshal(line, &e); err != nil {
			h.t.Fatalf("bad audit line %q: %v", line, err)
		}
		out = append(out, e)
	}
	return out
}

func (h *harness) metricsText() string {
	resp, err := http.Get(h.proxy.URL + "/metrics")
	if err != nil {
		h.t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	return string(raw)
}

const hello = `{"model":"test-model","messages":[{"role":"user","content":"Hello there"}]}`

func TestProxiesAndSwapsTheKey(t *testing.T) {
	h := newHarness(t, nil)
	resp, body := h.chat(supportKey, hello)
	if resp.StatusCode != 200 || !strings.Contains(body, `"content":"Hello"`) {
		t.Fatalf("status %d body %s", resp.StatusCode, body)
	}
	if got := h.upstream.auth[0]; got != "Bearer "+providerKey {
		t.Errorf("upstream saw Authorization %q, want the provider key", got)
	}
	if strings.Contains(body, providerKey) || strings.Contains(h.metricsText(), providerKey) {
		t.Error("the provider key leaked to the client or the metrics")
	}
}

func TestRejectsUnknownAndMissingKeys(t *testing.T) {
	h := newHarness(t, nil)
	for _, key := range []string{"", "wrong-key-0123456789abcdef", providerKey} {
		resp, body := h.chat(key, hello)
		if resp.StatusCode != 401 || !strings.Contains(body, "invalid_api_key") {
			t.Errorf("key %q: status %d body %s", key, resp.StatusCode, body)
		}
	}
	if len(h.upstream.requests) != 0 {
		t.Error("an unauthenticated request reached the provider")
	}
}

func TestRecordsUsageCostAndAudit(t *testing.T) {
	h := newHarness(t, nil)
	h.chat(supportKey, hello)
	lines := h.auditLines()
	if len(lines) != 1 {
		t.Fatalf("want 1 audit line, got %d", len(lines))
	}
	e := lines[0]
	if e.Department != "support" || e.Model != "test-model" || e.PromptTokens != 1000 || e.CompletionTokens != 500 {
		t.Errorf("audit entry wrong: %+v", e)
	}
	if e.CostUSD < 0.00499 || e.CostUSD > 0.00501 || !e.PriceKnown || e.UsageEstimated || e.Outcome != "ok" {
		t.Errorf("cost fields wrong: %+v", e)
	}
	raw, _ := os.ReadFile(h.server.cfg.Audit.Path)
	if strings.Contains(string(raw), "Hello there") {
		t.Error("the audit log contains the prompt although log_content is off")
	}
	m := h.metricsText()
	for _, want := range []string{
		`hbk_requests_total{department="support",model="test-model",outcome="ok"} 1`,
		`hbk_tokens_total{department="support",model="test-model",kind="prompt"} 1000`,
		`hbk_tokens_total{department="support",model="test-model",kind="completion"} 500`,
		`hbk_cost_usd_total{department="support",model="test-model"} 0.005`,
		`hbk_month_spend_usd{department="support"} 0.005`,
		`hbk_month_budget_usd{department="sales"} 0.01`,
	} {
		if !strings.Contains(m, want) {
			t.Errorf("metrics missing %q\n%s", want, m)
		}
	}
}

func TestBudgetStopsADepartmentAndOnlyThatDepartment(t *testing.T) {
	h := newHarness(t, nil) // sales budget $0.01, each call $0.005
	for i := 0; i < 2; i++ {
		if resp, body := h.chat(salesKey, hello); resp.StatusCode != 200 {
			t.Fatalf("call %d: status %d body %s", i+1, resp.StatusCode, body)
		}
	}
	resp, body := h.chat(salesKey, hello)
	if resp.StatusCode != 429 || !strings.Contains(body, "budget_exceeded") || !strings.Contains(body, `sales`) || !strings.Contains(body, "$0.01") {
		t.Fatalf("third call: status %d body %s", resp.StatusCode, body)
	}
	if len(h.upstream.requests) != 2 {
		t.Errorf("the refused call reached the provider (%d upstream calls)", len(h.upstream.requests))
	}
	if resp, _ := h.chat(supportKey, hello); resp.StatusCode != 200 {
		t.Errorf("support was blocked by sales' budget: %d", resp.StatusCode)
	}
	last := h.auditLines()[2]
	if last.Outcome != "budget_exceeded" || last.CostUSD != 0 {
		t.Errorf("refusal not audited correctly: %+v", last)
	}
	if !strings.Contains(h.metricsText(), `hbk_budget_rejections_total{department="sales"} 1`) {
		t.Error("budget rejection not counted")
	}
}

func TestBudgetSurvivesRestartAndResetsNextMonth(t *testing.T) {
	h := newHarness(t, nil)
	h.chat(salesKey, hello)
	h.chat(salesKey, hello)

	reopened, err := OpenLedger(h.server.cfg.StateFile, h.server.now)
	if err != nil {
		t.Fatal(err)
	}
	if got := reopened.Spent("sales"); got < 0.0099 || got > 0.0101 {
		t.Errorf("after restart sales spent %v, want 0.01", got)
	}
	info, _ := os.Stat(h.server.cfg.StateFile)
	if info.Mode().Perm() != 0o600 {
		t.Errorf("state file mode %v, want 0600", info.Mode().Perm())
	}

	h.clock = time.Date(2027, 1, 1, 0, 0, 1, 0, time.UTC)
	if resp, body := h.chat(salesKey, hello); resp.StatusCode != 200 {
		t.Errorf("new month: status %d body %s", resp.StatusCode, body)
	}
}

func TestRedactsBeforeSending(t *testing.T) {
	h := newHarness(t, nil)
	body := `{"model":"test-model","messages":[
	  {"role":"system","content":"You are helpful."},
	  {"role":"user","content":"Mail jane.doe@example.com, key sk-abcdefghijklmnopqrstuvwxyz123456 and xoxb-1234567890-abcdefghij"},
	  {"role":"user","content":[{"type":"text","text":"cc bob@corp.example"}]}]}`
	h.chat(supportKey, body)
	sent, _ := json.Marshal(h.upstream.requests[0])
	for _, leaked := range []string{"jane.doe@example.com", "sk-abcdefghijklmnopqrstuvwxyz123456", "xoxb-1234567890-abcdefghij", "bob@corp.example"} {
		if strings.Contains(string(sent), leaked) {
			t.Errorf("%q reached the provider: %s", leaked, sent)
		}
	}
	if !strings.Contains(string(sent), "[REDACTED_EMAIL]") || !strings.Contains(string(sent), "[REDACTED_SECRET]") || !strings.Contains(string(sent), "You are helpful.") {
		t.Errorf("unexpected body upstream: %s", sent)
	}
	e := h.auditLines()[0]
	if e.Redactions["email"] != 2 || e.Redactions["secret"] != 2 {
		t.Errorf("redaction counts wrong: %v", e.Redactions)
	}
	if !strings.Contains(h.metricsText(), `hbk_redactions_total{department="support",kind="email"} 2`) {
		t.Error("redactions not in metrics")
	}
}

func TestRedactionCanBeTurnedOffAndContentLoggingOn(t *testing.T) {
	h := newHarness(t, func(c *Config) { c.Redaction.Enabled = false; c.Audit.LogContent = true })
	h.chat(supportKey, `{"model":"test-model","messages":[{"role":"user","content":"Mail jane.doe@example.com"}]}`)
	sent, _ := json.Marshal(h.upstream.requests[0])
	if !strings.Contains(string(sent), "jane.doe@example.com") {
		t.Error("redaction ran although it is disabled")
	}
	raw, _ := os.ReadFile(h.server.cfg.Audit.Path)
	if !strings.Contains(string(raw), "jane.doe@example.com") {
		t.Error("log_content is on but the audit log has no messages")
	}
}

func TestStreamingIsRelayedAndMeasured(t *testing.T) {
	h := newHarness(t, nil)
	req, _ := http.NewRequest(http.MethodPost, h.proxy.URL+"/v1/chat/completions",
		strings.NewReader(`{"model":"test-model","stream":true,"messages":[{"role":"user","content":"Hi"}]}`))
	req.Header.Set("Authorization", "Bearer "+supportKey)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if ct := resp.Header.Get("Content-Type"); !strings.HasPrefix(ct, "text/event-stream") {
		t.Fatalf("content type %q", ct)
	}
	var text strings.Builder
	sawDone := false
	scanner := bufio.NewScanner(resp.Body)
	for scanner.Scan() {
		line := scanner.Text()
		if line == "data: [DONE]" {
			sawDone = true
		}
		var chunk struct {
			Choices []struct {
				Delta struct {
					Content string `json:"content"`
				} `json:"delta"`
			} `json:"choices"`
		}
		if data, ok := strings.CutPrefix(line, "data: "); ok && json.Unmarshal([]byte(data), &chunk) == nil {
			for _, c := range chunk.Choices {
				text.WriteString(c.Delta.Content)
			}
		}
	}
	if text.String() != "Hello" || !sawDone {
		t.Fatalf("stream content %q done=%v", text.String(), sawDone)
	}
	if opts, _ := h.upstream.requests[0]["stream_options"].(map[string]any); opts == nil || opts["include_usage"] != true {
		t.Error("the proxy did not ask the provider for usage on the stream")
	}
	e := h.auditLines()[0]
	if !e.Stream || e.PromptTokens != 1000 || e.CompletionTokens != 500 || e.UsageEstimated {
		t.Errorf("stream usage not recorded: %+v", e)
	}
}

func TestEstimatesWhenTheProviderReportsNoUsage(t *testing.T) {
	h := newHarness(t, nil)
	h.upstream.noUsage = true
	h.chat(supportKey, hello)
	e := h.auditLines()[0]
	if !e.UsageEstimated || e.PromptTokens == 0 || e.CompletionTokens == 0 || e.CostUSD <= 0 {
		t.Errorf("no estimate recorded: %+v", e)
	}
}

func TestUnknownModelIsChargedAtTheDefaultPrice(t *testing.T) {
	h := newHarness(t, nil)
	h.chat(supportKey, `{"model":"brand-new-model","messages":[{"role":"user","content":"Hi"}]}`)
	e := h.auditLines()[0]
	// default: $10 and $30 per million -> 1000*10/1e6 + 500*30/1e6 = 0.025
	if e.PriceKnown || e.CostUSD < 0.0249 || e.CostUSD > 0.0251 {
		t.Errorf("unknown model cost wrong: %+v", e)
	}
	if !strings.Contains(h.metricsText(), `model="other"`) || strings.Contains(h.metricsText(), "brand-new-model") {
		t.Error("an unlisted model name became a metric label")
	}
}

func TestProviderErrorsPassThroughAndAreNotCharged(t *testing.T) {
	h := newHarness(t, nil)
	h.upstream.status = 500
	resp, body := h.chat(salesKey, hello)
	if resp.StatusCode != 500 || !strings.Contains(body, "provider says no") {
		t.Fatalf("status %d body %s", resp.StatusCode, body)
	}
	if spent := h.server.ledger.Spent("sales"); spent != 0 {
		t.Errorf("a failed call was charged: %v", spent)
	}
	if e := h.auditLines()[0]; e.Outcome != "upstream_error" || e.Status != 500 {
		t.Errorf("audit: %+v", e)
	}
}

func TestBadRequestsNeverReachTheProvider(t *testing.T) {
	h := newHarness(t, func(c *Config) { c.MaxRequestBytes = 200 })
	cases := map[string]string{
		"not json":    `{"model":`,
		"no messages": `{"model":"test-model","messages":[]}`,
		"no model":    `{"messages":[{"role":"user","content":"x"}]}`,
		"too large":   `{"model":"test-model","messages":[{"role":"user","content":"` + strings.Repeat("x", 500) + `"}]}`,
	}
	for name, body := range cases {
		if resp, _ := h.chat(supportKey, body); resp.StatusCode < 400 || resp.StatusCode > 499 {
			t.Errorf("%s: status %d", name, resp.StatusCode)
		}
	}
	if len(h.upstream.requests) != 0 {
		t.Errorf("%d bad request(s) reached the provider", len(h.upstream.requests))
	}
}

func TestModelsEndpointNeedsAKey(t *testing.T) {
	h := newHarness(t, nil)
	resp, _ := http.Get(h.proxy.URL + "/v1/models")
	if resp.StatusCode != 401 {
		t.Errorf("no key: %d", resp.StatusCode)
	}
	req, _ := http.NewRequest(http.MethodGet, h.proxy.URL+"/v1/models", nil)
	req.Header.Set("Authorization", "Bearer "+supportKey)
	resp, _ = http.DefaultClient.Do(req)
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 || !strings.Contains(string(raw), "test-model") {
		t.Errorf("with key: %d %s", resp.StatusCode, raw)
	}
}
