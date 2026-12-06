package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/client"
)

// This file drives `start` itself — the whole command, against a server that answers and a CLI
// that runs — because the thing it is about is not in any package: it is which context the run
// is started on, and that choice exists only in main.go.
//
// Everything is real except the two edges a test cannot have: the server is an httptest handler
// speaking the daemon's own wire format, and the agent CLI is a script on a PATH of this test's
// own making. The daemon does not know either of them is not the real thing.

// fakeServer is the server side of one machine's whole life, for as long as one test needs it.
type fakeServer struct {
	mu sync.Mutex

	// grant is handed out once, on the first ask. A second ask comes back empty, the way a
	// server with nothing left to give answers.
	grant     map[string]any
	handedOut bool

	started      bool
	finished     map[string]any
	deregistered bool
	// runWasOverWhenWeSaidGoodbye is read at the moment the goodbye arrives, not afterwards.
	// Asked later, both facts are true and the order between them — which is the whole promise
	// — has already been lost.
	runWasOverWhenWeSaidGoodbye bool
	events                      int

	// Spec 004. workspaces is every workspace this machine serves; the answer to a report holds
	// one workplace in each, the first one always "wp-1". Left empty, it is the one workspace
	// "ws-1".
	workspaces []string
	// reports counts the lists this machine sent that were not its goodbye.
	reports int
	// push is written down the push road as it arrives. Nil leaves the road open and silent.
	push chan string
	// renewals counts POST /daemon/token/renew; renewedTo is what it answers.
	renewals  int
	renewedTo string
	// beatStatus, when set, is what every beat is answered with instead of 200.
	beatStatus int
}

func (f *fakeServer) handler(t *testing.T) http.Handler {
	t.Helper()
	mux := http.NewServeMux()

	mux.HandleFunc("PUT /daemon/workplaces", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Workplaces []map[string]any `json:"workplaces"`
			Stopping   bool             `json:"stopping"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		f.mu.Lock()
		if body.Stopping {
			f.deregistered = true
			f.runWasOverWhenWeSaidGoodbye = f.finished != nil
		} else {
			f.reports++
		}
		workspaces := f.workspaces
		f.mu.Unlock()
		if len(workspaces) == 0 {
			workspaces = []string{"ws-1"}
		}
		places := make([]map[string]any, 0, len(workspaces))
		for i, workspace := range workspaces {
			id := "wp-1"
			if i > 0 {
				id = "wp-" + workspace
			}
			places = append(places, map[string]any{
				"id": id, "workspace_id": workspace, "cli_kind": "claude_code", "ready": true,
				"not_ready_reason": "", "machine_name": "testbox",
			})
		}
		reply(w, map[string]any{"workplaces": places})
	})

	mux.HandleFunc("POST /daemon/heartbeat", func(w http.ResponseWriter, _ *http.Request) {
		f.mu.Lock()
		status := f.beatStatus
		f.mu.Unlock()
		if status != 0 {
			w.WriteHeader(status)
			reply(w, map[string]any{"code": "refused"})
			return
		}
		reply(w, map[string]any{"pending_work": false, "cancel": []string{}})
	})

	mux.HandleFunc("POST /daemon/token/renew", func(w http.ResponseWriter, _ *http.Request) {
		f.mu.Lock()
		f.renewals++
		to := f.renewedTo
		f.mu.Unlock()
		if to == "" {
			to = time.Now().Add(90 * 24 * time.Hour).UTC().Format(time.RFC3339)
		}
		reply(w, map[string]any{"renewed": true, "expires_at": to})
	})

	mux.HandleFunc("POST /daemon/runs/claim", func(w http.ResponseWriter, _ *http.Request) {
		f.mu.Lock()
		runs := []map[string]any{}
		if !f.handedOut {
			f.handedOut = true
			runs = append(runs, f.grant)
		}
		f.mu.Unlock()
		reply(w, map[string]any{"runs": runs})
	})

	mux.HandleFunc("POST /daemon/runs/{id}/start", func(w http.ResponseWriter, _ *http.Request) {
		f.mu.Lock()
		f.started = true
		f.mu.Unlock()
		reply(w, map[string]any{"still_yours": true})
	})

	mux.HandleFunc("POST /daemon/runs/{id}/events", func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Events []map[string]any `json:"events"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		f.mu.Lock()
		f.events += len(body.Events)
		f.mu.Unlock()
		reply(w, map[string]any{})
	})

	mux.HandleFunc("POST /daemon/runs/{id}/finish", func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		f.mu.Lock()
		f.finished = body
		f.mu.Unlock()
		reply(w, map[string]any{})
	})

	mux.HandleFunc("POST /daemon/tasks/states", func(w http.ResponseWriter, _ *http.Request) {
		reply(w, map[string]any{"tasks": []map[string]any{}})
	})

	// The push road. Held open and silent: this test drives work through the ask loop, which
	// is the road that has to work whether or not a nudge ever arrives (FR-055d).
	mux.HandleFunc("GET /daemon/events", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/event-stream")
		w.WriteHeader(http.StatusOK)
		flusher, _ := w.(http.Flusher)
		if flusher != nil {
			flusher.Flush()
		}
		for {
			select {
			case <-r.Context().Done():
				return
			case line := <-f.push: // a nil channel never delivers, so the road stays silent
				_, _ = io.WriteString(w, line)
				if flusher != nil {
					flusher.Flush()
				}
			}
		}
	})

	return mux
}

func reply(w http.ResponseWriter, body map[string]any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(body)
}

// aStubCLI writes a script that answers the three questions the daemon asks a Claude Code
// installation — its version, its own help text, and a turn — and puts it on this test's PATH.
//
// `started` is touched the moment a turn begins and `ended` when it finishes on its own, so a
// test can tell "the agent was cut" from "the agent was let finish" without reading the clock.
func aStubCLI(t *testing.T, turnTakes time.Duration) (started, ended string) {
	t.Helper()
	dir := t.TempDir()
	started = filepath.Join(dir, "started")
	ended = filepath.Join(dir, "ended")

	// Every command is named absolutely and every other step is a shell builtin, because the
	// PATH this script runs under is the one below: a directory holding nothing but this file.
	// A `sleep` that cannot be found does not stop the script — it prints and carries on — and
	// a turn that finishes instantly would let every test in this file pass without proving
	// anything at all.
	nap, err := exec.LookPath("sleep")
	if err != nil {
		t.Skipf("this machine has no sleep(1), which the stub agent needs: %v", err)
	}

	script := fmt.Sprintf(`#!/bin/sh
case "$1" in
  --version) echo "9.9.9 (Claude Code)"; exit 0 ;;
  --help)
    echo "  -r, --resume     resume a session"
    echo "  -c, --continue   continue the last session"
    echo "  --output-format  one of text, json, stream-json"
    echo "  --effort <level> Effort level for the current session (low, medium, high, xhigh, max)"
    echo "  --model <model>  Provide an alias for the latest model (e.g. 'fable', 'opus', or 'sonnet')"
    exit 0 ;;
esac
# Asked for its model catalog at startup (FR-007k, revised 2026-10-26), it answers the way a
# Claude Code too old to know the request does: at once, and without starting a turn.
read -r first
case "$first" in
  *list_models*)
    echo '{"type":"control_response","response":{"subtype":"error","request_id":"armarius-list-models","error":"Unsupported control request subtype: list_models"}}'
    exit 0 ;;
esac
while read -r _; do :; done
: > %q
%q %.3f
: > %q
echo '{"type":"assistant","session_id":"sess-1","message":{"content":[{"type":"text","text":"done"}]}}'
echo '{"type":"result","session_id":"sess-1","subtype":"success","is_error":false}'
`, started, nap, turnTakes.Seconds(), ended)

	binDir := t.TempDir()
	path := filepath.Join(binDir, "claude")
	if err := os.WriteFile(path, []byte(script), 0o700); err != nil { //nolint:gosec // a test's own scratch script
		t.Fatal(err)
	}
	t.Setenv("PATH", binDir)
	// And nobody's shell to ask where else to look (FR-002a): with one set, the CLIs missing
	// from the directory above would be looked for on whatever machine runs this test, and a
	// real agent CLI found there would be started and questioned.
	t.Setenv("SHELL", "")
	return started, ended
}

// aLinkedMachine writes what `login` would have left behind, pointed at a server of this test's
// own, and returns the config path `start` is given.
func aLinkedMachine(t *testing.T, server string) string {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, "daemon.json")
	written, err := json.Marshal(map[string]any{
		"server":       server,
		"token":        "armd_test",
		"workspace_id": "ws-1",
		"machine_id":   "m-1",
		// Short, so a test that has to see two beats does not take half a minute.
		"heartbeat_interval": "1s",
		"poll_interval":      "200ms",
		"drain_patience":     "20s",
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, written, 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

func waitFor(t *testing.T, what string, ok func() bool) {
	t.Helper()
	deadline := time.Now().Add(20 * time.Second)
	for time.Now().Before(deadline) {
		if ok() {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %s", what)
}

func exists(path string) bool {
	_, err := os.Stat(path)
	return err == nil
}

// aRunningDaemon starts `start` against a server of this test's own and hands back the fake
// server, a way to stop the daemon, and a way to wait for it to have stopped.
func aRunningDaemon(t *testing.T, turnTakes time.Duration) (
	*fakeServer, string, string, func(), func() string,
) {
	t.Helper()
	startedMarker, endedMarker := aStubCLI(t, turnTakes)

	fake := &fakeServer{grant: map[string]any{
		"run_id":           "11111111-1111-1111-1111-111111111111",
		"task_id":          "22222222-2222-2222-2222-222222222222",
		"project_id":       "33333333-3333-3333-3333-333333333333",
		"workplace_id":     "wp-1",
		"run_token":        "armr_test",
		"claim_expires_at": time.Now().Add(2 * time.Minute).Format(time.RFC3339Nano),
		"prompt":           "Do the thing.",
		"skills":           []map[string]any{},
		"runtime_options":  map[string]string{},
		"first_seq":        1,
	}}
	server := httptest.NewServer(fake.handler(t))
	t.Cleanup(server.Close)

	// The agent's callback program: named rather than found beside the binary, which is what
	// this variable is for. Any file will do — nothing in this test asks the agent to call back.
	t.Setenv("ARMARIUS_CALLBACK_PROGRAM", filepath.Join(t.TempDir(), "armarius"))
	if err := os.WriteFile(os.Getenv("ARMARIUS_CALLBACK_PROGRAM"), []byte("#!/bin/sh\n"), 0o700); err != nil { //nolint:gosec // a test's own scratch file
		t.Fatal(err)
	}

	config := aLinkedMachine(t, server.URL)
	ctx, stop := context.WithCancel(context.Background())
	var out bytes.Buffer
	var printed sync.Mutex
	done := make(chan struct{})
	go func() {
		defer close(done)
		printed.Lock()
		w := &lockedWriter{mu: &printed, to: &out}
		printed.Unlock()
		// In the foreground: the daemon under test is this process, not one it launches.
		_ = runStart(ctx, []string{"-foreground", "-config", config}, w)
	}()

	wait := func() string {
		select {
		case <-done:
		case <-time.After(30 * time.Second):
			t.Fatal("the daemon never came back after being told to stop")
		}
		printed.Lock()
		defer printed.Unlock()
		return out.String()
	}
	t.Cleanup(func() { stop(); <-done })
	return fake, startedMarker, endedMarker, stop, wait
}

// lockedWriter lets the test read what the daemon printed while it is still printing.
type lockedWriter struct {
	mu *sync.Mutex
	to *bytes.Buffer
}

func (l *lockedWriter) Write(p []byte) (int, error) {
	l.mu.Lock()
	defer l.mu.Unlock()
	return l.to.Write(p)
}

// FR-034: the whole point, and the only place it can be seen. Stopping the daemon stops it
// asking for work; the work it already took is allowed to end the way it was going to end.
//
// Before this, both were the same context, so a stop cut every agent mid-sentence. Nothing
// looked broken — the run still reported — it reported a failure this machine had caused, which
// on an upgrade means every machine in a fleet fails its in-flight work on every release.
func TestStoppingTheDaemonDoesNotCutTheRunItAlreadyTook(t *testing.T) {
	fake, startedMarker, endedMarker, stop, wait := aRunningDaemon(t, 2*time.Second)

	waitFor(t, "the agent to start its turn", func() bool { return exists(startedMarker) })
	if exists(endedMarker) {
		t.Fatal("the agent finished before the daemon was told to stop; the test proves nothing")
	}

	stop()
	printed := wait()

	if !exists(endedMarker) {
		t.Fatal("stopping the daemon cut the agent mid-turn")
	}

	fake.mu.Lock()
	defer fake.mu.Unlock()
	if fake.finished == nil {
		t.Fatal("the run was never reported as over")
	}
	if got := fake.finished["status"]; got != "completed" {
		t.Errorf("the run ended as %v, want completed — the stop must not turn it into a failure", got)
	}
	if !strings.Contains(printed, "Waiting up to") {
		t.Errorf("the operator was not told the stop was waiting on a run:\n%s", printed)
	}
}

// FR-005: and once there is genuinely nothing left running here, the workplaces go back.
func TestTheWorkplacesAreHandedBackOnlyAfterTheLastRunIsDone(t *testing.T) {
	fake, startedMarker, _, stop, wait := aRunningDaemon(t, time.Second)

	waitFor(t, "the agent to start its turn", func() bool { return exists(startedMarker) })
	stop()
	wait()

	fake.mu.Lock()
	defer fake.mu.Unlock()
	if !fake.deregistered {
		t.Fatal("the daemon exited without handing its workplaces back")
	}
	if !fake.runWasOverWhenWeSaidGoodbye {
		t.Error(
			"the workplaces were handed back while a run was still going: " +
				"for that moment this machine reads as gone and is still working",
		)
	}
}

// The bound on the wait is not decoration: an unbounded drain is a stop that never returns, and
// a service manager answers that with SIGKILL — which cuts the run *and* skips the goodbye.
func TestARunThatOutlastsThePatienceIsCutAndSaidOutLoud(t *testing.T) {
	startedMarker, endedMarker := aStubCLI(t, time.Minute)

	fake := &fakeServer{grant: map[string]any{
		"run_id":           "11111111-1111-1111-1111-111111111111",
		"task_id":          "22222222-2222-2222-2222-222222222222",
		"workplace_id":     "wp-1",
		"run_token":        "armr_test",
		"claim_expires_at": time.Now().Add(2 * time.Minute).Format(time.RFC3339Nano),
		"prompt":           "Do the thing.",
		"skills":           []map[string]any{},
		"runtime_options":  map[string]string{},
		"first_seq":        1,
	}}
	server := httptest.NewServer(fake.handler(t))
	t.Cleanup(server.Close)

	t.Setenv("ARMARIUS_CALLBACK_PROGRAM", filepath.Join(t.TempDir(), "armarius"))
	if err := os.WriteFile(os.Getenv("ARMARIUS_CALLBACK_PROGRAM"), []byte("#!/bin/sh\n"), 0o700); err != nil { //nolint:gosec // a test's own scratch file
		t.Fatal(err)
	}

	dir := t.TempDir()
	config := filepath.Join(dir, "daemon.json")
	written, _ := json.Marshal(map[string]any{
		"server": server.URL, "token": "armd_test", "workspace_id": "ws-1", "machine_id": "m-1",
		"heartbeat_interval": "1s", "poll_interval": "200ms",
		// Shorter than the turn, so the drain is the thing that ends this run.
		"drain_patience": "1s",
	})
	if err := os.WriteFile(config, written, 0o600); err != nil {
		t.Fatal(err)
	}

	ctx, stop := context.WithCancel(context.Background())
	var out bytes.Buffer
	var printed sync.Mutex
	done := make(chan struct{})
	go func() {
		defer close(done)
		_ = runStart(ctx, []string{"-foreground", "-config", config}, &lockedWriter{mu: &printed, to: &out})
	}()

	waitFor(t, "the agent to start its turn", func() bool { return exists(startedMarker) })
	stop()
	select {
	case <-done:
	case <-time.After(30 * time.Second):
		t.Fatal("the drain never gave up on a run that would not end")
	}

	if exists(endedMarker) {
		t.Fatal("the stub finished, so this test never exercised the patience running out")
	}
	printed.Lock()
	said := out.String()
	printed.Unlock()
	if !strings.Contains(said, "Cutting run") {
		t.Errorf("a run was cut without the operator being told:\n%s", said)
	}

	fake.mu.Lock()
	defer fake.mu.Unlock()
	if !fake.deregistered {
		t.Error("a stop that had to cut a run still owes the server its goodbye")
	}
}

// FR-001e: a running daemon says which link it runs on. `login` can replace the config file
// underneath it, and without this `status` paired the new link from the file with the old
// daemon's beats — reporting a machine that had never beaten once as healthy.
func TestARunningDaemonRecordsTheLinkItRunsOn(t *testing.T) {
	aStubCLI(t, time.Second) // PATH holds nothing but a stub, so no real agent CLI is asked anything
	fake := &fakeServer{handedOut: true}
	server := httptest.NewServer(fake.handler(t))
	t.Cleanup(server.Close)
	t.Setenv("ARMARIUS_CALLBACK_PROGRAM", filepath.Join(t.TempDir(), "armarius"))
	if err := os.WriteFile(os.Getenv("ARMARIUS_CALLBACK_PROGRAM"), []byte("#!/bin/sh\n"), 0o700); err != nil { //nolint:gosec // a test's own scratch file
		t.Fatal(err)
	}

	config := aLinkedMachine(t, server.URL)
	ctx, stop := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		_ = runStart(ctx, []string{"-foreground", "-config", config}, io.Discard)
	}()
	t.Cleanup(func() { stop(); <-done })

	statePath := client.StatePath(config)
	waitFor(t, "the daemon to write its state file", func() bool { return exists(statePath) })
	state, _, err := client.LoadState(statePath)
	if err != nil {
		t.Fatal(err)
	}
	if state.MachineID != "m-1" || state.Server != server.URL {
		t.Errorf("daemon không ghi lại kết nối nó đang chạy: máy %q, server %q", state.MachineID, state.Server)
	}
}

// ── spec 004: resync, renewal and the new state fields, through `start` itself ──────────────

// aDaemonAgainst starts `start` in the foreground against the fake and stops it when the test
// ends. PATH holds nothing but a stub CLI, so no real agent CLI is asked anything.
func aDaemonAgainst(t *testing.T, fake *fakeServer) (config string) {
	t.Helper()
	return aDaemonWithConfig(t, fake, nil)
}

// aDaemonWithConfig is aDaemonAgainst with extra fields written into the config file first.
func aDaemonWithConfig(t *testing.T, fake *fakeServer, extra map[string]any) (config string) {
	t.Helper()
	aStubCLI(t, time.Second)
	if fake.grant == nil {
		fake.handedOut = true
	}
	server := httptest.NewServer(fake.handler(t))
	t.Cleanup(server.Close)
	t.Setenv("ARMARIUS_CALLBACK_PROGRAM", filepath.Join(t.TempDir(), "armarius"))
	if err := os.WriteFile(os.Getenv("ARMARIUS_CALLBACK_PROGRAM"), []byte("#!/bin/sh\n"), 0o700); err != nil { //nolint:gosec // a test's own scratch file
		t.Fatal(err)
	}

	config = aLinkedMachine(t, server.URL)
	if extra != nil {
		raw, err := os.ReadFile(config)
		if err != nil {
			t.Fatal(err)
		}
		fields := map[string]any{}
		if err := json.Unmarshal(raw, &fields); err != nil {
			t.Fatal(err)
		}
		for key, value := range extra {
			fields[key] = value
		}
		raw, _ = json.Marshal(fields)
		if err := os.WriteFile(config, raw, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	ctx, stop := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() {
		defer close(done)
		_ = runStart(ctx, []string{"-foreground", "-config", config}, io.Discard)
	}()
	t.Cleanup(func() { stop(); <-done })
	waitFor(t, "the daemon to write its state file", func() bool { return exists(client.StatePath(config)) })
	return config
}

// The server decides when to renew (FR-014d of spec 002), so `start` asks even when this
// machine's own record says the token has months left — that record may be stale, and an
// expiry moved on the server is picked up this way (quickstart D16).
func TestStartAsksForARenewalEvenWhenTheCachedExpiryIsFarAway(t *testing.T) {
	fake := &fakeServer{renewedTo: "2026-12-16T00:00:00+00:00"}
	config := aDaemonWithConfig(t, fake, map[string]any{
		"token_expires_at": time.Now().Add(80 * 24 * time.Hour).UTC().Format(time.RFC3339),
	})

	waitFor(t, "start to ask the server for a renewal", func() bool {
		fake.mu.Lock()
		defer fake.mu.Unlock()
		return fake.renewals == 1
	})
	waitFor(t, "state.json to carry the server's expiry rather than the cached one", func() bool {
		state := stateNow(t, config)
		return state.TokenExpiresAt != nil && state.TokenExpiresAt.UTC().Format(time.RFC3339) == "2026-12-16T00:00:00Z"
	})
}

func stateNow(t *testing.T, config string) client.RunState {
	t.Helper()
	state, _, err := client.LoadState(client.StatePath(config))
	if err != nil {
		// Written by rename, so a reader never sees half a file.
		t.Fatalf("state.json could not be read while the daemon runs: %v", err)
	}
	return state
}

// The machine was brought into a second workspace: the server says *resync*, the machine sends
// its list again at once, and state.json carries the new list with each workplace's workspace.
func TestAResyncSendsTheListAgainAndTheStateCarriesTheNewWorkplaces(t *testing.T) {
	fake := &fakeServer{push: make(chan string, 4)}
	config := aDaemonAgainst(t, fake)
	reports := func() int {
		fake.mu.Lock()
		defer fake.mu.Unlock()
		return fake.reports
	}
	// Once at start, and once more when the push road opens (it keeps no backlog).
	waitFor(t, "the list to be sent when the push road opened", func() bool { return reports() >= 2 })
	before := reports()

	fake.mu.Lock()
	fake.workspaces = []string{"ws-1", "ws-2"}
	fake.mu.Unlock()
	fake.push <- "event: workplaces.resync\ndata: {}\n\n"

	waitFor(t, "the list to be sent again after the resync", func() bool { return reports() > before })
	waitFor(t, "state.json to carry the workplace in the new workspace", func() bool {
		state := stateNow(t, config)
		for _, place := range state.Workplaces {
			if place.WorkspaceID == "ws-2" && place.ID == "wp-ws-2" {
				return len(state.Workplaces) == 2
			}
		}
		return false
	})
}

// The daemon renews at start when it does not know its token's expiry, and the state and the
// config file both say when the token now runs out.
func TestStartRenewsATokenOfUnknownExpiryAndTheStateSaysWhen(t *testing.T) {
	fake := &fakeServer{renewedTo: "2027-03-06T12:00:00+00:00"}
	config := aDaemonAgainst(t, fake)

	waitFor(t, "state.json to carry the token's expiry", func() bool {
		state := stateNow(t, config)
		return state.TokenExpiresAt != nil && state.TokenExpiresAt.UTC().Format(time.RFC3339) == "2027-03-06T12:00:00Z"
	})
	fake.mu.Lock()
	renewals := fake.renewals
	fake.mu.Unlock()
	if renewals != 1 {
		t.Errorf("the token was renewed %d times at start, want once", renewals)
	}
	creds, err := client.LoadCredentials(config)
	if err != nil {
		t.Fatal(err)
	}
	if creds.Token != "armd_test" || creds.TokenExpiresAt.UTC().Format(time.RFC3339) != "2027-03-06T12:00:00Z" {
		t.Errorf("the config file was not brought up to date (expiry %s, token kept: %v)",
			creds.TokenExpiresAt, creds.Token == "armd_test")
	}

	state := stateNow(t, config)
	if state.TokenRenewError != "" || state.TokenRejected {
		t.Errorf("a renewal that worked left the state saying otherwise: %+v", state)
	}
	if state.Version != version {
		t.Errorf("state.json says version %q, want %q", state.Version, version)
	}
	// Linux and macOS temp directories take symbolic links; that is what the probe found.
	if !state.SymlinkCapable {
		t.Error("state.json says this machine cannot make symbolic links")
	}
	var raw map[string]any
	rawBytes, _ := os.ReadFile(client.StatePath(config))
	_ = json.Unmarshal(rawBytes, &raw)
	if _, there := raw["running_runs"]; !there {
		t.Error("state.json has no running_runs")
	}
}

// A 401 on the beat is the server refusing this machine's token. The state says so, so the app
// can ask its person to sign in again (FR-007a); the next beat that gets through clears it.
func TestARefusedBeatMarksTheTokenRejectedUntilABeatGetsThrough(t *testing.T) {
	fake := &fakeServer{beatStatus: http.StatusUnauthorized}
	config := aDaemonAgainst(t, fake)

	waitFor(t, "state.json to say the token was refused", func() bool { return stateNow(t, config).TokenRejected })

	fake.mu.Lock()
	fake.beatStatus = 0
	fake.mu.Unlock()
	waitFor(t, "a beat that got through to clear it", func() bool {
		state := stateNow(t, config)
		return !state.TokenRejected && state.LastBeatError == ""
	})
}
