package client

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/config"
)

// noWait replaces the pause between polls so the whole wait-for-approval loop runs at test
// speed. It still honours cancellation, which is the one behaviour of the real sleep that the
// tests below actually depend on.
func noWait(ctx context.Context, _ time.Duration) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	return nil
}

// linkServer is a stand-in for the two endpoints login talks to. approveAfter says how many
// polls answer *pending* before the token is handed over.
func linkServer(t *testing.T, approveAfter int, expire bool) *httptest.Server {
	t.Helper()
	polls := 0
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/daemon/link/start":
			var body map[string]string
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				t.Errorf("link/start received a body that is not JSON: %v", err)
			}
			if body["hostname"] == "" {
				t.Error("link/start received no hostname; the approval screen would have nothing to show")
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code": "KQ7F-M2XD", "verify_url": "https://armarius.example/link?code=KQ7F-M2XD",
				"expires_in": 600, "interval": 5,
			})
		case "/daemon/link/poll":
			polls++
			if expire {
				w.WriteHeader(http.StatusGone)
				_ = json.NewEncoder(w).Encode(map[string]any{"status": "expired"})
				return
			}
			if polls <= approveAfter {
				w.WriteHeader(http.StatusAccepted)
				_ = json.NewEncoder(w).Encode(map[string]any{"status": "pending"})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"status": "approved", "machine_id": "m-1", "workspace_id": "w-1", "token": "armd_secret",
			})
		default:
			t.Errorf("login called an endpoint nobody built: %s", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
		}
	}))
}

// TestLoginEndsByNamingTheCommandThatActuallyRuns pins the last line login prints.
//
// `login` trades a code for credentials and exits. Nothing is running when it returns, so every
// agent placed on this machine reads as offline until `start` is up — and a person who followed
// the screen to the letter has no way to learn that. The owner hit exactly this on 2026-09-07:
// three steps done, machine listed, everything offline, nothing anywhere saying why.
//
// The assertion is the command name rather than the sentence around it: the wording is free to
// improve, the instruction is not free to disappear.
func TestLoginEndsByNamingTheCommandThatActuallyRuns(t *testing.T) {
	server := linkServer(t, 2, false)
	defer server.Close()

	var out bytes.Buffer
	path := filepath.Join(t.TempDir(), "daemon.json")
	if _, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: path, Hostname: "gnust-thinkpad",
		Platform: runtime.GOOS, Version: "0.1.0", Out: &out, Sleep: noWait,
	}); err != nil {
		t.Fatalf("login failed: %v", err)
	}

	if !strings.Contains(out.String(), "armarius-daemon start") {
		t.Errorf("login never named the command that runs the daemon; it printed:\n%s", out.String())
	}
}

func TestLoginPrintsTheCodeAndWaitsUntilSomeoneApproves(t *testing.T) {
	server := linkServer(t, 2, false)
	defer server.Close()

	var out bytes.Buffer
	path := filepath.Join(t.TempDir(), "daemon.json")
	creds, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: path, Hostname: "gnust-thinkpad",
		Platform: runtime.GOOS, Version: "0.1.0", Out: &out, Sleep: noWait,
	})
	if err != nil {
		t.Fatalf("login failed: %v", err)
	}

	// The code and the address are the whole point of the printout: without both of them the
	// person has nowhere to go and nothing to type.
	for _, want := range []string{"KQ7F-M2XD", "https://armarius.example/link"} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("login never told the operator %q; it printed:\n%s", want, out.String())
		}
	}
	if creds.Token != "armd_secret" || creds.MachineID != "m-1" {
		t.Fatalf("login came back with the wrong credentials: %+v", creds)
	}
	if creds.Server != server.URL {
		t.Errorf("credentials point at %q, not at the server that issued them (%q)", creds.Server, server.URL)
	}
}

// The token is the one secret on this machine that speaks for the whole machine (FR-014c). A
// file another account on the same box can read is the failure this checks for.
func TestTheTokenLandsInAFileOnlyItsOwnerCanRead(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Unix file modes do not describe what Windows enforces")
	}
	server := linkServer(t, 0, false)
	defer server.Close()

	path := filepath.Join(t.TempDir(), "nested", "daemon.json")
	if _, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: path, Hostname: "box", Sleep: noWait,
	}); err != nil {
		t.Fatalf("login failed: %v", err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("login reported success but wrote no file: %v", err)
	}
	if mode := info.Mode().Perm(); mode != 0o600 {
		t.Errorf("the machine token sits at mode %o; anything but 600 leaves it readable by other accounts", mode)
	}
}

// A file left readable by an earlier version, or by an operator's editor, is exactly the case
// worth tightening — writing to an existing file does not change its mode on its own.
func TestAnAlreadyLooseFileIsTightenedRatherThanTrusted(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Unix file modes do not describe what Windows enforces")
	}
	path := filepath.Join(t.TempDir(), "daemon.json")
	if err := os.WriteFile(path, []byte(`{}`), 0o644); err != nil {
		t.Fatalf("could not stage a world-readable file: %v", err)
	}
	if err := SaveCredentials(path, Credentials{Server: "https://s", Token: "armd_x"}); err != nil {
		t.Fatalf("saving credentials failed: %v", err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("stat failed: %v", err)
	}
	if mode := info.Mode().Perm(); mode != 0o600 {
		t.Errorf("a pre-existing file kept mode %o instead of being tightened to 600", mode)
	}
}

// The credentials and the operator's tuning knobs share one file. Login must not cost someone
// the settings they tuned, and `start` must still be able to read them back.
func TestLoggingInDoesNotWipeTheSettingsTheOperatorTuned(t *testing.T) {
	path := filepath.Join(t.TempDir(), "daemon.json")
	if err := os.WriteFile(path, []byte(`{"poll_interval":"30s","max_concurrent_runs":3}`), 0o600); err != nil {
		t.Fatalf("could not stage a tuned config: %v", err)
	}
	if err := SaveCredentials(path, Credentials{Server: "https://s", Token: "armd_x", MachineID: "m"}); err != nil {
		t.Fatalf("saving credentials failed: %v", err)
	}

	tuned, err := config.Load(path)
	if err != nil {
		t.Fatalf("the config half of the file no longer loads: %v", err)
	}
	if got := tuned.PollInterval.Duration(); got != 30*time.Second {
		t.Errorf("poll_interval came back as %s, not the 30s the operator set", got)
	}
	if tuned.MaxConcurrentRuns != 3 {
		t.Errorf("max_concurrent_runs came back as %d, not the 3 the operator set", tuned.MaxConcurrentRuns)
	}

	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("reading the merged file failed: %v", err)
	}
	var merged map[string]any
	if err := json.Unmarshal(raw, &merged); err != nil {
		t.Fatalf("the merged file is not JSON: %v", err)
	}
	if merged["token"] != "armd_x" {
		t.Errorf("the token is missing from the merged file: %v", merged)
	}
}

// Nothing is wrong when a code expires — the person took too long. The daemon has to say that
// rather than report a transport failure, because the fix is simply to run login again.
func TestAnExpiredCodeIsReportedAsExpiryAndNotAsBreakage(t *testing.T) {
	server := linkServer(t, 0, true)
	defer server.Close()

	path := filepath.Join(t.TempDir(), "daemon.json")
	_, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: path, Hostname: "box", Sleep: noWait,
	})
	if !errors.Is(err, ErrLinkExpired) {
		t.Fatalf("an expired code reported %v, not ErrLinkExpired", err)
	}
	if _, statErr := os.Stat(path); !errors.Is(statErr, os.ErrNotExist) {
		t.Error("a login that never got a token still wrote a credentials file")
	}
}

// Ctrl-C during the wait must not be mistaken for the code running out: the two lead a person
// to do completely different things next.
func TestGivingUpOnTheWaitIsNotTheSameAsTheCodeExpiring(t *testing.T) {
	server := linkServer(t, 1000, false)
	defer server.Close()

	// Cancelled at the first pause, not before the first call: the point is that giving up
	// *while waiting for a person* is reported as giving up, and the loop is the only place
	// that distinction can be got wrong.
	ctx, cancel := context.WithCancel(context.Background())
	_, err := Login(ctx, LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "box",
		Sleep: func(c context.Context, _ time.Duration) error {
			cancel()
			return c.Err()
		},
	})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("a cancelled login reported %v, not context.Canceled", err)
	}
}

// A server restart, or a lid closing on wifi, is a normal thing to live through while a person
// walks to a browser. Login must ride it out rather than throw the code away.
func TestATemporaryFailureWhileWaitingIsRiddenOutRatherThanFatal(t *testing.T) {
	polls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/daemon/link/start" {
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code": "KQ7F-M2XD", "verify_url": "https://armarius.example/link?code=KQ7F-M2XD",
				"expires_in": 600, "interval": 5,
			})
			return
		}
		polls++
		// Two hiccups, then a person approves.
		if polls <= 2 {
			w.WriteHeader(http.StatusBadGateway)
			return
		}
		_ = json.NewEncoder(w).Encode(map[string]any{
			"status": "approved", "machine_id": "m-1", "workspace_id": "w-1", "token": "armd_secret",
		})
	}))
	defer server.Close()

	creds, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "box", Sleep: noWait,
	})
	if err != nil {
		t.Fatalf("two failed polls ended the whole login: %v", err)
	}
	if creds.Token != "armd_secret" {
		t.Errorf("login recovered but came back with %q", creds.Token)
	}
}

// …but a server that is simply gone must not be waited on forever. The code's own expiry
// cannot end that wait: a server answering nothing never answers 410 either.
func TestAServerThatNeverAnswersIsGivenUpOnRatherThanWaitedOnForever(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/daemon/link/start" {
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code": "KQ7F-M2XD", "verify_url": "https://armarius.example/link?code=KQ7F-M2XD",
				"expires_in": 600, "interval": 5,
			})
			return
		}
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer server.Close()

	done := make(chan error, 1)
	go func() {
		_, err := Login(context.Background(), LoginOptions{
			Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
			Hostname: "box", Sleep: noWait,
		})
		done <- err
	}()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("login reported success against a server that only ever failed")
		}
		if errors.Is(err, ErrLinkExpired) {
			t.Errorf("a dead server was reported as an expired code: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("login never gave up on a server that only ever failed")
	}
}

func TestLoginRefusesToStartWithoutSomewhereToGo(t *testing.T) {
	for _, tc := range []struct {
		name string
		opts LoginOptions
	}{
		{"no server", LoginOptions{ConfigPath: "/tmp/x.json"}},
		{"no config path", LoginOptions{Server: "https://armarius.example"}},
	} {
		if _, err := Login(context.Background(), tc.opts); err == nil {
			t.Errorf("%s: login went ahead anyway", tc.name)
		}
	}
}

// ── being told to ask less often (T126a) ─────────────────────────────────────
//
// The poll door has a pace limit on it now, and a machine that trips it is told 429. That is
// a refusal, not a failure, and the two are counted differently on this side: five failures in
// a row end the login, while a refusal is an instruction to wait. Reading them the same way
// would abandon a link that is still perfectly alive.

// slowDownServer answers 429 for the first `refusals` polls, then behaves normally.
func slowDownServer(t *testing.T, refusals int, seconds string) *httptest.Server {
	t.Helper()
	polls := 0
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/daemon/link/start":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code": "KQ7F-M2XD", "verify_url": "https://armarius.example/link?code=KQ7F-M2XD",
				"expires_in": 600, "interval": 5,
			})
		case "/daemon/link/poll":
			polls++
			if polls <= refusals {
				w.Header().Set("Retry-After", seconds)
				w.WriteHeader(http.StatusTooManyRequests)
				_ = json.NewEncoder(w).Encode(map[string]any{
					"detail": "Asking too often.",
					"code":   "daemon_link_polled_too_often",
					"params": map[string]string{"seconds": seconds},
				})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{
				"status": "approved", "machine_id": "m-1", "workspace_id": "w-1", "token": "armd_secret",
			})
		default:
			t.Errorf("login called an endpoint nobody built: %s", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
		}
	}))
}

func TestBeingToldToAskLessOftenIsNotAFailedAttempt(t *testing.T) {
	// More refusals than maxPollFailures: if 429 were counted as a failure this login would
	// give up, which is exactly the regression the branch exists to prevent.
	server := slowDownServer(t, maxPollFailures+3, "30")
	defer server.Close()

	creds, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "box", Out: io.Discard, Sleep: noWait,
	})
	if err != nil {
		t.Fatalf("login gave up on a link that was still alive: %v", err)
	}
	if creds.Token != "armd_secret" {
		t.Fatalf("token = %q, want the one the server handed over", creds.Token)
	}
}

func TestTheWaitTheServerAsksForIsTheWaitTaken(t *testing.T) {
	server := slowDownServer(t, 1, "30")
	defer server.Close()

	var waits []time.Duration
	_, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "box", Out: io.Discard,
		Sleep: func(ctx context.Context, d time.Duration) error {
			waits = append(waits, d)
			return ctx.Err()
		},
	})
	if err != nil {
		t.Fatalf("login: %v", err)
	}
	// The first wait is the ordinary interval before the first poll; the second is the one the
	// refusal asked for.
	if len(waits) < 2 || waits[1] != 30*time.Second {
		t.Fatalf("waits = %v, want the second one to be the 30s the server asked for", waits)
	}
}

func TestAWaitThisMachineCannotReadFallsBackToTheInterval(t *testing.T) {
	// A number that is absent, malformed, or shorter than the pace already handed over must
	// never produce a tighter loop against a door that has just said it is being asked too
	// often.
	for _, asked := range []string{"", "soon", "-5", "1"} {
		server := slowDownServer(t, 1, asked)
		var waits []time.Duration
		_, err := Login(context.Background(), LoginOptions{
			Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
			Hostname: "box", Out: io.Discard,
			Sleep: func(ctx context.Context, d time.Duration) error {
				waits = append(waits, d)
				return ctx.Err()
			},
		})
		server.Close()
		if err != nil {
			t.Fatalf("seconds=%q: login: %v", asked, err)
		}
		if len(waits) < 2 || waits[1] != 5*time.Second {
			t.Fatalf("seconds=%q: waits = %v, want the 5s interval the server advertised", asked, waits)
		}
	}
}

// openRecorder stands in for the desktop: it remembers what it was asked to open and opens
// nothing. Every test in this file uses one, or leaves the field nil — a test that reaches a
// real browser is a test that opens tabs on whoever runs it.
type openRecorder struct {
	urls []string
	fail error
}

func (o *openRecorder) open(_ context.Context, url string) error {
	o.urls = append(o.urls, url)
	return o.fail
}

func TestLoginOpensTheApprovalPageSoNobodyHasToTypeTheCode(t *testing.T) {
	server := linkServer(t, 1, false)
	defer server.Close()

	desktop := &openRecorder{}
	var out bytes.Buffer
	if _, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "gnust-thinkpad", Platform: runtime.GOOS, Version: "0.1.0",
		Out: &out, Sleep: noWait, OpenBrowser: desktop.open,
	}); err != nil {
		t.Fatalf("login failed: %v", err)
	}

	if len(desktop.urls) != 1 {
		t.Fatalf("login opened %d pages, want exactly one: %v", len(desktop.urls), desktop.urls)
	}
	// The address the server gave, unaltered. It is the server that decides where approval
	// happens and what the address carries; this end must not be assembling one of its own.
	if desktop.urls[0] != "https://armarius.example/link?code=KQ7F-M2XD" {
		t.Errorf("login opened %q, not the address the server handed it", desktop.urls[0])
	}
	// Printed as well as opened. A page can open on a desktop nobody is looking at, and the
	// person may want to approve from another device entirely.
	for _, want := range []string{"https://armarius.example/link?code=KQ7F-M2XD", "KQ7F-M2XD"} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("login opened a page but never printed %q; it printed:\n%s", want, out.String())
		}
	}
}

func TestAskingForNoBrowserOpensNoneAndStillSaysWhereToGo(t *testing.T) {
	server := linkServer(t, 1, false)
	defer server.Close()

	desktop := &openRecorder{}
	var out bytes.Buffer
	if _, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "gnust-thinkpad", Platform: runtime.GOOS, Version: "0.1.0",
		Out: &out, Sleep: noWait, OpenBrowser: desktop.open, NoBrowser: true,
	}); err != nil {
		t.Fatalf("login failed: %v", err)
	}

	if len(desktop.urls) != 0 {
		t.Errorf("-no-browser still opened %v", desktop.urls)
	}
	for _, want := range []string{"https://armarius.example/link?code=KQ7F-M2XD", "KQ7F-M2XD"} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("-no-browser printed no %q; it printed:\n%s", want, out.String())
		}
	}
}

// A machine with no desktop is a normal place to link from — a server over SSH, a container,
// a box with no display. It must link exactly as well as a laptop does.
func TestAMachineWithNoBrowserStillLinks(t *testing.T) {
	server := linkServer(t, 1, false)
	defer server.Close()

	desktop := &openRecorder{fail: ErrNoBrowser}
	var out bytes.Buffer
	creds, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "headless-box", Platform: runtime.GOOS, Version: "0.1.0",
		Out: &out, Sleep: noWait, OpenBrowser: desktop.open,
	})
	if err != nil {
		t.Fatalf("a machine with no browser could not link: %v", err)
	}
	if creds.Token != "armd_secret" {
		t.Errorf("login came back without the token: %+v", creds)
	}
	for _, want := range []string{"https://armarius.example/link?code=KQ7F-M2XD", "KQ7F-M2XD"} {
		if !strings.Contains(out.String(), want) {
			t.Errorf("no browser and no %q printed either; it printed:\n%s", want, out.String())
		}
	}
}

// The field left nil is what every other test in this file does, and it must mean *open
// nothing* rather than *open with the real opener*. Stated as a test because the cost of
// getting it wrong is not a failure — it is browser tabs on whoever runs `go test`.
func TestNoOpenerNamedMeansNothingIsOpened(t *testing.T) {
	server := linkServer(t, 1, false)
	defer server.Close()

	var out bytes.Buffer
	if _, err := Login(context.Background(), LoginOptions{
		Server: server.URL, ConfigPath: filepath.Join(t.TempDir(), "daemon.json"),
		Hostname: "gnust-thinkpad", Platform: runtime.GOOS, Version: "0.1.0",
		Out: &out, Sleep: noWait,
	}); err != nil {
		t.Fatalf("login failed: %v", err)
	}
	if strings.Contains(out.String(), "Opening ") {
		t.Errorf("login claimed to have opened a page with no opener given; it printed:\n%s", out.String())
	}
	if !strings.Contains(out.String(), "Open https://armarius.example/link?code=KQ7F-M2XD") {
		t.Errorf("login did not tell the operator where to go; it printed:\n%s", out.String())
	}
}

// ── renewing the machine token (FR-021 of spec 004, T018) ─────────────────────

// renewCounter is the server side of POST /daemon/token/renew: it counts the calls, records
// the credential they carried, and answers with what the test hands it.
type renewCounter struct {
	mu     sync.Mutex
	calls  int
	auth   string
	status int
	answer map[string]any
}

func (r *renewCounter) serve(t *testing.T) *httptest.Server {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		if req.Method != http.MethodPost || req.URL.Path != "/daemon/token/renew" {
			t.Errorf("renewal called %s %s", req.Method, req.URL.Path)
			w.WriteHeader(http.StatusNotFound)
			return
		}
		r.mu.Lock()
		r.calls++
		r.auth = req.Header.Get("Authorization")
		status, answer := r.status, r.answer
		r.mu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		if status == 0 {
			status = http.StatusOK
		}
		w.WriteHeader(status)
		_ = json.NewEncoder(w).Encode(answer)
	}))
	t.Cleanup(server.Close)
	return server
}

func (r *renewCounter) count() int {
	r.mu.Lock()
	defer r.mu.Unlock()
	return r.calls
}

var renewNow = time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)

// aTokenExpiringIn is a linked machine whose config file says its token runs out `left` from
// now. A zero `left` writes no expiry at all, which is what `login` leaves behind.
func aTokenExpiringIn(t *testing.T, server string, left time.Duration) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "daemon.json")
	content := map[string]any{
		"server": server, "token": "armd_old", "machine_id": "m-1",
		// An operator's own setting, which a renewal must leave alone.
		"poll_interval": "30s",
	}
	if left != 0 {
		content["token_expires_at"] = renewNow.Add(left).Format(time.RFC3339)
	}
	raw, err := json.Marshal(content)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

func renewOptions(path string) RenewOptions {
	return RenewOptions{ConfigPath: path}
}

// withoutExpiry is the config file with the one field a renewal may change taken out.
func withoutExpiry(t *testing.T, path string) map[string]any {
	t.Helper()
	got := readConfigMap(t, path)
	delete(got, "token_expires_at")
	return got
}

// onlyDaemonJSON fails if anything but the config file is left in its directory: written
// beside and renamed over, nothing half-written may be left lying about.
func onlyDaemonJSON(t *testing.T, path string) {
	t.Helper()
	entries, _ := os.ReadDir(filepath.Dir(path))
	if len(entries) != 1 {
		names := make([]string, 0, len(entries))
		for _, e := range entries {
			names = append(names, e.Name())
		}
		t.Errorf("the directory holds %v, want only daemon.json", names)
	}
}

func readConfigMap(t *testing.T, path string) map[string]any {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var got map[string]any
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatalf("the config file is no longer JSON: %v", err)
	}
	return got
}

// The server decides (FR-014d of spec 002). Twenty days out it answers *not yet*, and the only
// thing that changes on this machine is the expiry it records — here a different one from the
// one cached, which is what an expiry moved on the server looks like (quickstart D16).
func TestNotYetChangesNothingButTheRecordedExpiry(t *testing.T) {
	serverSays := renewNow.Add(20 * 24 * time.Hour)
	server := &renewCounter{answer: map[string]any{
		"renewed": false, "expires_at": serverSays.Format("2006-01-02T15:04:05.000000-07:00"),
	}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 60*24*time.Hour) // what this machine last heard
	before := withoutExpiry(t, path)

	renewal, err := AskToRenewToken(context.Background(), renewOptions(path))
	if err != nil {
		t.Fatalf("*not yet* was reported as a failure: %v", err)
	}
	if server.count() != 1 {
		t.Errorf("the server was asked %d time(s), want once", server.count())
	}
	if renewal.Renewed || !renewal.ExpiresAt.Equal(serverSays) {
		t.Errorf("renewal = %+v, want *not yet* with the server's expiry %s", renewal, serverSays)
	}
	creds, err := LoadCredentials(path)
	if err != nil {
		t.Fatal(err)
	}
	if !creds.TokenExpiresAt.Equal(serverSays) {
		t.Errorf("the file says the token expires %s, want the server's %s", creds.TokenExpiresAt, serverSays)
	}
	after := withoutExpiry(t, path)
	if len(after) != len(before) {
		t.Fatalf("the config file's fields changed: %d before, %d after", len(before), len(after))
	}
	for key, value := range before {
		if after[key] != value {
			t.Errorf("%q changed under a *not yet*", key)
		}
	}
	onlyDaemonJSON(t, path)

	// Told the same expiry again, the file is not even rewritten.
	written, _ := os.ReadFile(path)
	if _, err := AskToRenewToken(context.Background(), renewOptions(path)); err != nil {
		t.Fatal(err)
	}
	if again, _ := os.ReadFile(path); !bytes.Equal(written, again) {
		t.Error("an answer that changed nothing rewrote the config file")
	}
}

// The cached expiry is never a reason not to ask: the server may have moved it. Asked at once
// even with two months left by this machine's account.
func TestTheServerIsAskedEvenWhenTheCachedExpiryIsFarAway(t *testing.T) {
	server := &renewCounter{answer: map[string]any{"renewed": false, "expires_at": "2027-02-01T00:00:00+00:00"}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 60*24*time.Hour)

	for range 2 {
		if _, err := AskToRenewToken(context.Background(), renewOptions(path)); err != nil {
			t.Fatal(err)
		}
	}
	if server.count() != 2 {
		t.Errorf("the server was asked %d time(s) in two asks; this machine must not decide for it", server.count())
	}
}

func TestARenewedTokenIsRecordedAtomically(t *testing.T) {
	renewedTo := "2027-03-06T12:00:00.123456+00:00"
	server := &renewCounter{answer: map[string]any{"renewed": true, "expires_at": renewedTo}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 10*24*time.Hour)

	renewal, err := AskToRenewToken(context.Background(), renewOptions(path))
	if err != nil {
		t.Fatalf("renewing failed: %v", err)
	}
	if server.count() != 1 {
		t.Fatalf("the server was asked %d time(s), want exactly one", server.count())
	}
	if server.auth != "Bearer armd_old" {
		t.Errorf("the renewal did not carry the machine token")
	}
	want, _ := time.Parse(time.RFC3339Nano, renewedTo)
	if !renewal.Renewed || !renewal.ExpiresAt.Equal(want) {
		t.Errorf("renewal = %+v, want renewed to %s", renewal, want)
	}

	// Read back the way `start` reads it: the renewed token, with its new expiry.
	creds, err := LoadCredentials(path)
	if err != nil {
		t.Fatalf("the renewed file no longer loads: %v", err)
	}
	if creds.Token != "armd_old" || creds.MachineID != "m-1" || creds.Server != url {
		t.Errorf("the link changed under a renewal: machine %q server %q", creds.MachineID, creds.Server)
	}
	if !creds.TokenExpiresAt.Equal(want) {
		t.Errorf("the file says the token expires %s, want %s", creds.TokenExpiresAt, want)
	}
	if readConfigMap(t, path)["poll_interval"] != "30s" {
		t.Error("the renewal wiped a setting the operator tuned")
	}
	if runtime.GOOS != "windows" {
		if info, _ := os.Stat(path); info.Mode().Perm() != 0o600 {
			t.Errorf("the renewed file is at mode %o, want 600", info.Mode().Perm())
		}
	}
	onlyDaemonJSON(t, path)
}

func TestAFailedRenewalKeepsTheOldTokenAndTheStateSaysWhy(t *testing.T) {
	server := &renewCounter{status: http.StatusInternalServerError, answer: map[string]any{}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 10*24*time.Hour)
	before, _ := os.ReadFile(path)

	renewal, err := AskToRenewToken(context.Background(), renewOptions(path))
	if err == nil {
		t.Fatal("a server error was reported as a renewal")
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Error("a failed renewal touched the file that holds the only working token")
	}

	state := RunState{}
	state.RecordRenewal(renewal, err)
	if state.TokenRenewError == "" {
		t.Error("the state does not say the renewal failed")
	}
	if state.TokenRejected {
		t.Error("a server error is not the server refusing this machine's token")
	}
	if state.TokenExpiresAt == nil || !state.TokenExpiresAt.Equal(renewNow.Add(10*24*time.Hour)) {
		t.Errorf("the state lost the expiry it already knew: %v", state.TokenExpiresAt)
	}

	// And the next good renewal clears the error.
	state.RecordRenewal(Renewal{Renewed: true, ExpiresAt: renewNow.Add(90 * 24 * time.Hour)}, nil)
	if state.TokenRenewError != "" {
		t.Errorf("a renewal that worked left the old error behind: %q", state.TokenRenewError)
	}
}

func TestARenewalTheServerRefusesMarksTheTokenRejected(t *testing.T) {
	server := &renewCounter{status: http.StatusUnauthorized, answer: map[string]any{"code": "unauthorized"}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 10*24*time.Hour)

	before, _ := os.ReadFile(path)
	renewal, err := AskToRenewToken(context.Background(), renewOptions(path))
	if !errors.Is(err, ErrTokenRejected) {
		t.Fatalf("a 401 on renewal came back as %v, want ErrTokenRejected", err)
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Error("a refused renewal touched the config file")
	}
	state := RunState{}
	state.RecordRenewal(renewal, err)
	if !state.TokenRejected || state.TokenRenewError == "" {
		t.Errorf("state = %+v, want the token marked rejected with a reason", state)
	}
}

// `login` writes no expiry: it does not know one. The server's answer is how this machine
// learns it.
func TestATokenWhoseExpiryIsUnknownLearnsItFromTheServer(t *testing.T) {
	server := &renewCounter{answer: map[string]any{"renewed": false, "expires_at": "2027-02-01T00:00:00+00:00"}}
	url := server.serve(t).URL
	path := aTokenExpiringIn(t, url, 0)

	renewal, err := AskToRenewToken(context.Background(), renewOptions(path))
	if err != nil {
		t.Fatal(err)
	}
	if server.count() != 1 || renewal.Renewed {
		t.Errorf("calls = %d, renewal = %+v; want one call answered *not yet*", server.count(), renewal)
	}
	creds, err := LoadCredentials(path)
	if err != nil {
		t.Fatal(err)
	}
	if creds.TokenExpiresAt.UTC().Format(time.RFC3339) != "2027-02-01T00:00:00Z" {
		t.Errorf("the expiry the server gave was not remembered: %s", creds.TokenExpiresAt)
	}
}

// A fresh `login` hands this machine a new token, so the expiry remembered for the old one
// must not survive it, and neither may the workspace an older daemon used to write.
func TestLoggingInForgetsTheOldTokensExpiryAndWorkspace(t *testing.T) {
	path := filepath.Join(t.TempDir(), "daemon.json")
	old := `{"server":"https://s","token":"armd_old","machine_id":"m","workspace_id":"ws-old",` +
		`"token_expires_at":"2027-01-01T00:00:00Z","poll_interval":"30s"}`
	if err := os.WriteFile(path, []byte(old), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := SaveCredentials(path, Credentials{Server: "https://s", Token: "armd_new", MachineID: "m2"}); err != nil {
		t.Fatal(err)
	}
	got := readConfigMap(t, path)
	if _, kept := got["token_expires_at"]; kept {
		t.Error("the new token inherited the old token's expiry")
	}
	if _, kept := got["workspace_id"]; kept {
		t.Error("the config file still names a workspace; a machine no longer belongs to one")
	}
	if got["token"] != "armd_new" || got["machine_id"] != "m2" || got["server"] != "https://s" {
		t.Error("the three fields were not written")
	}
	if got["poll_interval"] != "30s" {
		t.Error("logging in wiped a setting the operator tuned")
	}
}
