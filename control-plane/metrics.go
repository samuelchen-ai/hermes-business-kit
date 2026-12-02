package main

import (
	"fmt"
	"io"
	"sort"
	"strings"
	"sync"
)

// Metrics is a small Prometheus text-format registry. It exists so the proxy
// has no dependencies outside the Go standard library.
type Metrics struct {
	mu     sync.Mutex
	series map[string]map[string]float64 // metric name -> rendered labels -> value
	meta   map[string][2]string          // metric name -> {type, help}
}

func NewMetrics() *Metrics {
	m := &Metrics{series: map[string]map[string]float64{}, meta: map[string][2]string{}}
	m.define("hbk_requests_total", "counter", "Chat completion requests, by outcome.")
	m.define("hbk_tokens_total", "counter", "Tokens used, by kind (prompt or completion).")
	m.define("hbk_cost_usd_total", "counter", "Estimated cost in US dollars.")
	m.define("hbk_redactions_total", "counter", "Pieces of text replaced before sending, by kind.")
	m.define("hbk_budget_rejections_total", "counter", "Requests refused because the monthly budget was used up.")
	m.define("hbk_month_spend_usd", "gauge", "Estimated spend this calendar month (UTC).")
	m.define("hbk_month_budget_usd", "gauge", "Monthly budget. 0 means no limit.")
	m.define("hbk_upstream_seconds_sum", "counter", "Total seconds spent waiting for the provider.")
	m.define("hbk_upstream_seconds_count", "counter", "Number of provider calls timed.")
	return m
}

func (m *Metrics) define(name, typ, help string) {
	m.meta[name] = [2]string{typ, help}
	m.series[name] = map[string]float64{}
}

func labels(kv ...string) string {
	if len(kv) == 0 {
		return ""
	}
	parts := make([]string, 0, len(kv)/2)
	for i := 0; i+1 < len(kv); i += 2 {
		v := strings.NewReplacer(`\`, `\\`, `"`, `\"`, "\n", `\n`).Replace(kv[i+1])
		parts = append(parts, kv[i]+`="`+v+`"`)
	}
	return "{" + strings.Join(parts, ",") + "}"
}

func (m *Metrics) Add(name string, v float64, kv ...string) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.series[name][labels(kv...)] += v
}

func (m *Metrics) Set(name string, v float64, kv ...string) {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.series[name][labels(kv...)] = v
}

func (m *Metrics) Render(w io.Writer) {
	m.mu.Lock()
	defer m.mu.Unlock()
	names := make([]string, 0, len(m.series))
	for name := range m.series {
		names = append(names, name)
	}
	sort.Strings(names)
	for _, name := range names {
		fmt.Fprintf(w, "# HELP %s %s\n# TYPE %s %s\n", name, m.meta[name][1], name, m.meta[name][0])
		keys := make([]string, 0, len(m.series[name]))
		for k := range m.series[name] {
			keys = append(keys, k)
		}
		sort.Strings(keys)
		for _, k := range keys {
			fmt.Fprintf(w, "%s%s %g\n", name, k, m.series[name][k])
		}
	}
}
