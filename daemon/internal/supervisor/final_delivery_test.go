package supervisor

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/client"
	"github.com/gnust-company/armarius-daemon/internal/runtime"
)

func TestFinalDeliverySurvivesBadGateway(t *testing.T) {
	var batches, endings, saved, closed atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/daemon/runs/test/events":
			var body client.EventsRequest
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || len(body.Events) != 1 || body.Events[0].Seq != 42 {
				t.Error("retry changed the event")
			}
			if batches.Add(1) < 3 {
				w.WriteHeader(502)
				return
			}
			saved.Add(1)
		case "/daemon/runs/test/finish":
			if saved.Load() != 1 {
				t.Error("finish before events")
			}
			if endings.Add(1) < 3 {
				w.WriteHeader(502)
				return
			}
			closed.Add(1)
		default:
			t.Error(r.URL.Path)
		}
	}))
	defer server.Close()
	ledger := Reporting{Session: client.Session{Server: server.URL}}
	stream := newStream("test", 42, ledger, func(error) {}, func() {}, time.Now())
	stream.record(runtime.Event{Type: runtime.EventAssistantMessage, Payload: map[string]any{"text": "hello"}}, time.Now())
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	stream.deliver(ctx)
	RunOptions{Ledger: ledger, Report: func(err error) { t.Error(err) }}.close(ctx, Grant{RunID: "test"}, Conclusion{Status: "completed"})
	if batches.Load() != 3 || saved.Load() != 1 || endings.Load() != 3 || closed.Load() != 1 {
		t.Fatal("final delivery missing or duplicated")
	}
}

func TestFinalDeliveryStopsAtNotFound(t *testing.T) {
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { calls.Add(1); w.WriteHeader(404) }))
	defer server.Close()
	ledger := Reporting{Session: client.Session{Server: server.URL}}
	RunOptions{Ledger: ledger, Report: func(err error) { t.Error(err) }}.close(context.Background(), Grant{RunID: "test"}, Conclusion{Status: "completed"})
	if calls.Load() != 1 {
		t.Fatal("retried 404")
	}
}
