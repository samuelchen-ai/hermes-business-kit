// Command control-plane is an OpenAI-compatible proxy that sits between Hermes
// and the model provider. It gives each department its own key and monthly
// budget, removes emails and credentials from prompts before they leave,
// writes an audit line per call and exposes Prometheus metrics.
package main

import (
	"context"
	"errors"
	"flag"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
)

func main() {
	configPath := flag.String("config", "config.json", "path to the configuration file")
	check := flag.Bool("check", false, "validate the configuration and exit")
	flag.Parse()

	cfg, keys, upstreamKey, err := LoadConfig(*configPath, os.Getenv)
	if err != nil {
		log.Fatalf("configuration error: %v", err)
	}
	if *check {
		log.Printf("configuration ok: %d department(s), upstream %s", len(cfg.Departments), cfg.Upstream.BaseURL)
		return
	}
	ledger, err := OpenLedger(cfg.StateFile, time.Now)
	if err != nil {
		log.Fatalf("spend state: %v", err)
	}
	audit, err := OpenAuditLog(cfg.Audit.Path)
	if err != nil {
		log.Fatalf("audit log: %v", err)
	}
	defer audit.Close()

	srv := &Server{
		cfg: cfg, keys: keys, upstreamKey: upstreamKey, ledger: ledger, audit: audit,
		metrics: NewMetrics(), redactor: NewRedactor(cfg.Redaction), now: time.Now,
		client: &http.Client{Timeout: time.Duration(cfg.Upstream.TimeoutSeconds) * time.Second},
	}
	httpServer := &http.Server{
		Addr:              cfg.Listen,
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 15 * time.Second,
		IdleTimeout:       120 * time.Second,
	}

	stop, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer cancel()
	go func() {
		<-stop.Done()
		ctx, done := context.WithTimeout(context.Background(), 30*time.Second)
		defer done()
		httpServer.Shutdown(ctx) // let in-flight calls finish so they are counted
	}()

	log.Printf("control plane listening on %s for %d department(s); upstream %s; redaction %v; audit content %v",
		cfg.Listen, len(cfg.Departments), cfg.Upstream.BaseURL, cfg.Redaction.Enabled, cfg.Audit.LogContent)
	if err := httpServer.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
