package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// Ledger tracks dollars spent per department per calendar month (UTC) and
// keeps it on disk so a restart does not reset anyone's budget.
type Ledger struct {
	mu    sync.Mutex
	path  string
	now   func() time.Time
	Month string             `json:"month"` // "2026-12"
	Spend map[string]float64 `json:"spend_usd"`
}

func monthOf(t time.Time) string { return t.UTC().Format("2006-01") }

func OpenLedger(path string, now func() time.Time) (*Ledger, error) {
	l := &Ledger{path: path, now: now, Spend: map[string]float64{}}
	raw, err := os.ReadFile(path)
	if errors.Is(err, os.ErrNotExist) {
		l.Month = monthOf(now())
		return l, nil
	}
	if err != nil {
		return nil, err
	}
	if err := json.Unmarshal(raw, l); err != nil {
		// Refuse to start rather than silently forget what was spent.
		return nil, errors.New("state file " + path + " is not valid JSON; fix or remove it: " + err.Error())
	}
	if l.Spend == nil {
		l.Spend = map[string]float64{}
	}
	return l, nil
}

// rollover resets the ledger when the month changes. Caller holds the lock.
func (l *Ledger) rollover() {
	if m := monthOf(l.now()); m != l.Month {
		l.Month = m
		l.Spend = map[string]float64{}
	}
}

// Spent returns this month's total for a department.
func (l *Ledger) Spent(department string) float64 {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.rollover()
	return l.Spend[department]
}

// Add records a cost and saves the ledger.
func (l *Ledger) Add(department string, usd float64) (float64, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	l.rollover()
	l.Spend[department] += usd
	return l.Spend[department], l.save()
}

// save writes atomically: a crash leaves either the old file or the new one.
func (l *Ledger) save() error {
	raw, err := json.MarshalIndent(struct {
		Month string             `json:"month"`
		Spend map[string]float64 `json:"spend_usd"`
	}{l.Month, l.Spend}, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(l.path), ".spend-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(tmp.Name())
	if _, err := tmp.Write(append(raw, '\n')); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o600); err != nil {
		tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	return os.Rename(tmp.Name(), l.path)
}
