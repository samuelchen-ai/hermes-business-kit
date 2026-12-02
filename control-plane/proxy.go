package main

import (
	"bufio"
	"bytes"
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"strings"
	"time"
)

// Server is the proxy. Every dependency is a field so tests can replace it.
type Server struct {
	cfg         *Config
	keys        map[string]string // department key -> department name
	upstreamKey string
	ledger      *Ledger
	audit       *AuditLog
	metrics     *Metrics
	redactor    *Redactor
	client      *http.Client
	now         func() time.Time
}

const maxResponseBytes = 64 << 20

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("POST /v1/chat/completions", s.handleChat)
	mux.HandleFunc("GET /v1/models", s.handleModels)
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "text/plain; charset=utf-8")
		io.WriteString(w, "ok\n")
	})
	mux.HandleFunc("GET /metrics", s.handleMetrics)
	return mux
}

// apiError writes an error in the shape OpenAI clients already understand.
func apiError(w http.ResponseWriter, status int, typ, code, message string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(map[string]any{
		"error": map[string]any{"message": message, "type": typ, "code": code, "param": nil},
	})
}

// department identifies the caller from its bearer key, comparing in constant time.
func (s *Server) department(r *http.Request) (string, bool) {
	auth := r.Header.Get("Authorization")
	token, ok := strings.CutPrefix(auth, "Bearer ")
	if !ok || token == "" {
		return "", false
	}
	found := ""
	for key, name := range s.keys {
		if subtle.ConstantTimeCompare([]byte(token), []byte(key)) == 1 {
			found = name
		}
	}
	return found, found != ""
}

func newRequestID() string {
	b := make([]byte, 8)
	rand.Read(b)
	return "hbk-" + hex.EncodeToString(b)
}

// modelLabel keeps metric labels bounded: only models with a configured price get their own series.
func (s *Server) modelLabel(model string) string {
	if _, ok := s.cfg.Pricing.Models[model]; ok {
		return model
	}
	return "other"
}

func (s *Server) handleMetrics(w http.ResponseWriter, _ *http.Request) {
	for _, d := range s.cfg.Departments {
		s.metrics.Set("hbk_month_spend_usd", s.ledger.Spent(d.Name), "department", d.Name)
		s.metrics.Set("hbk_month_budget_usd", d.MonthlyBudgetUSD, "department", d.Name)
	}
	w.Header().Set("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
	s.metrics.Render(w)
}

func (s *Server) handleModels(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.department(r); !ok {
		apiError(w, http.StatusUnauthorized, "invalid_request_error", "invalid_api_key", "Unknown or missing department key.")
		return
	}
	req, _ := http.NewRequestWithContext(r.Context(), http.MethodGet, s.cfg.Upstream.BaseURL+"/models", nil)
	req.Header.Set("Authorization", "Bearer "+s.upstreamKey)
	resp, err := s.client.Do(req)
	if err != nil {
		apiError(w, http.StatusBadGateway, "upstream_error", "upstream_unreachable", "The model provider could not be reached.")
		return
	}
	defer resp.Body.Close()
	w.Header().Set("Content-Type", resp.Header.Get("Content-Type"))
	w.WriteHeader(resp.StatusCode)
	io.Copy(w, io.LimitReader(resp.Body, maxResponseBytes))
}

func (s *Server) handleChat(w http.ResponseWriter, r *http.Request) {
	started := s.now()
	entry := AuditEntry{Time: started.UTC().Format(time.RFC3339), RequestID: newRequestID()}
	w.Header().Set("X-Request-Id", entry.RequestID)

	department, ok := s.department(r)
	if !ok {
		apiError(w, http.StatusUnauthorized, "invalid_request_error", "invalid_api_key", "Unknown or missing department key.")
		return
	}
	entry.Department = department
	entry.BudgetUSD = s.cfg.budgetFor(department)

	finish := func(status int, outcome string) {
		entry.Status, entry.Outcome = status, outcome
		entry.SpentUSD = s.ledger.Spent(department)
		entry.DurationMS = s.now().Sub(started).Milliseconds()
		if len(entry.Redactions) == 0 {
			entry.Redactions = nil
		}
		if err := s.audit.Write(entry); err != nil {
			log.Printf("audit write failed: %v", err)
		}
		s.metrics.Add("hbk_requests_total", 1, "department", department, "model", s.modelLabel(entry.Model), "outcome", outcome)
	}

	raw, err := io.ReadAll(http.MaxBytesReader(w, r.Body, s.cfg.MaxRequestBytes))
	if err != nil {
		apiError(w, http.StatusRequestEntityTooLarge, "invalid_request_error", "request_too_large", "The request body is too large.")
		finish(http.StatusRequestEntityTooLarge, "bad_request")
		return
	}
	body, err := decodeJSONObject(raw)
	if err != nil {
		apiError(w, http.StatusBadRequest, "invalid_request_error", "invalid_json", "The request body is not a JSON object.")
		finish(http.StatusBadRequest, "bad_request")
		return
	}
	entry.Model, _ = body["model"].(string)
	entry.Stream, _ = body["stream"].(bool)
	messages, _ := body["messages"].([]any)
	if entry.Model == "" || len(messages) == 0 {
		apiError(w, http.StatusBadRequest, "invalid_request_error", "missing_field", "\"model\" and a non-empty \"messages\" array are required.")
		finish(http.StatusBadRequest, "bad_request")
		return
	}

	// Budget: refuse before anything is sent to the provider.
	if entry.BudgetUSD > 0 && s.ledger.Spent(department) >= entry.BudgetUSD {
		s.metrics.Add("hbk_budget_rejections_total", 1, "department", department)
		apiError(w, http.StatusTooManyRequests, "insufficient_quota", "budget_exceeded",
			"Department \""+department+"\" has used its monthly budget of $"+formatUSD(entry.BudgetUSD)+
				". Requests resume on the 1st of next month (UTC), or when an administrator raises the limit.")
		finish(http.StatusTooManyRequests, "budget_exceeded")
		return
	}

	// Redact, then rebuild the body that actually leaves.
	entry.Redactions = map[string]int{}
	s.redactor.Messages(messages, entry.Redactions)
	for kind, n := range entry.Redactions {
		s.metrics.Add("hbk_redactions_total", float64(n), "department", department, "kind", kind)
	}
	if s.cfg.Audit.LogContent {
		entry.Messages = messages
	}
	if entry.Stream {
		// Ask the provider to report token usage at the end of the stream, so cost is measured, not guessed.
		opts, _ := body["stream_options"].(map[string]any)
		if opts == nil {
			opts = map[string]any{}
		}
		opts["include_usage"] = true
		body["stream_options"] = opts
	}
	out, err := json.Marshal(body)
	if err != nil {
		apiError(w, http.StatusInternalServerError, "server_error", "encode_failed", "Could not prepare the request.")
		finish(http.StatusInternalServerError, "bad_request")
		return
	}

	req, _ := http.NewRequestWithContext(r.Context(), http.MethodPost, s.cfg.Upstream.BaseURL+"/chat/completions", bytes.NewReader(out))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+s.upstreamKey) // the department key never goes upstream
	if accept := r.Header.Get("Accept"); accept != "" {
		req.Header.Set("Accept", accept)
	}
	callStart := s.now()
	resp, err := s.client.Do(req)
	if err != nil {
		apiError(w, http.StatusBadGateway, "upstream_error", "upstream_unreachable", "The model provider could not be reached.")
		finish(http.StatusBadGateway, "upstream_error")
		return
	}
	defer resp.Body.Close()

	for _, h := range []string{"Content-Type", "Cache-Control", "Retry-After"} {
		if v := resp.Header.Get(h); v != "" {
			w.Header().Set(h, v)
		}
	}
	w.WriteHeader(resp.StatusCode)

	var usage *tokenUsage
	var outputChars int
	if entry.Stream && strings.HasPrefix(resp.Header.Get("Content-Type"), "text/event-stream") {
		usage, outputChars = relayStream(w, resp.Body)
	} else {
		usage, outputChars = relayJSON(w, resp.Body)
	}
	s.metrics.Add("hbk_upstream_seconds_sum", s.now().Sub(callStart).Seconds(), "department", department)
	s.metrics.Add("hbk_upstream_seconds_count", 1, "department", department)

	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		finish(resp.StatusCode, "upstream_error") // provider errors are passed through and not charged
		return
	}
	if usage == nil {
		// The provider reported nothing: estimate at roughly four characters per token and say so.
		usage = &tokenUsage{Prompt: (len(out) + 3) / 4, Completion: (outputChars + 3) / 4}
		entry.UsageEstimated = true
	}
	entry.PromptTokens, entry.CompletionTokens = usage.Prompt, usage.Completion
	entry.CostUSD, entry.PriceKnown = s.cfg.cost(entry.Model, usage.Prompt, usage.Completion)
	if _, err := s.ledger.Add(department, entry.CostUSD); err != nil {
		log.Printf("could not save spend: %v", err)
	}
	label := s.modelLabel(entry.Model)
	s.metrics.Add("hbk_tokens_total", float64(usage.Prompt), "department", department, "model", label, "kind", "prompt")
	s.metrics.Add("hbk_tokens_total", float64(usage.Completion), "department", department, "model", label, "kind", "completion")
	s.metrics.Add("hbk_cost_usd_total", entry.CostUSD, "department", department, "model", label)
	finish(resp.StatusCode, "ok")
}

type tokenUsage struct{ Prompt, Completion int }

type usageJSON struct {
	Usage *struct {
		PromptTokens     int `json:"prompt_tokens"`
		CompletionTokens int `json:"completion_tokens"`
	} `json:"usage"`
}

func parseUsage(raw []byte) *tokenUsage {
	var u usageJSON
	if json.Unmarshal(raw, &u) != nil || u.Usage == nil || (u.Usage.PromptTokens == 0 && u.Usage.CompletionTokens == 0) {
		return nil
	}
	return &tokenUsage{u.Usage.PromptTokens, u.Usage.CompletionTokens}
}

// relayJSON copies a normal response to the client and reads its usage block.
func relayJSON(w http.ResponseWriter, body io.Reader) (*tokenUsage, int) {
	raw, _ := io.ReadAll(io.LimitReader(body, maxResponseBytes))
	w.Write(raw)
	return parseUsage(raw), len(raw)
}

// relayStream forwards a server-sent-event stream line by line, flushing as it goes,
// and picks the usage out of whichever chunk carries it. The bytes sent on are unchanged.
func relayStream(w http.ResponseWriter, body io.Reader) (*tokenUsage, int) {
	flusher, _ := w.(http.Flusher)
	reader := bufio.NewReaderSize(body, 64<<10)
	var usage *tokenUsage
	chars := 0
	for {
		line, err := reader.ReadBytes('\n')
		if len(line) > 0 {
			if _, werr := w.Write(line); werr != nil {
				return usage, chars // the client went away; keep what was counted
			}
			if flusher != nil {
				flusher.Flush()
			}
			if data, ok := bytes.CutPrefix(bytes.TrimSpace(line), []byte("data:")); ok {
				data = bytes.TrimSpace(data)
				if !bytes.Equal(data, []byte("[DONE]")) {
					chars += len(data)
					if u := parseUsage(data); u != nil {
						usage = u
					}
				}
			}
		}
		if err != nil {
			if !errors.Is(err, io.EOF) {
				log.Printf("stream ended early: %v", err)
			}
			return usage, chars
		}
	}
}

func formatUSD(v float64) string {
	b, _ := json.Marshal(float64(int64(v*100+0.5)) / 100)
	return string(b)
}
