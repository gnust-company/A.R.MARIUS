package client

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/discovery"
)

// aMachineWith describes a machine this test does not have: which CLIs are on its PATH, and
// which process ids on it are still alive.
func aMachineWith(configPath string, installed map[string]string, alive map[int]bool) StatusOptions {
	return StatusOptions{
		ConfigPath: configPath,
		Discovery: discovery.Options{
			LookPath: func(binary string) (string, error) {
				path, ok := installed[binary]
				if !ok {
					return "", errors.New("not found in PATH")
				}
				return path, nil
			},
			Run: func(context.Context, string, ...string) ([]byte, error) {
				return []byte("1.2.3"), nil
			},
			Timeout: time.Second,
		},
		Alive: func(pid int) bool { return alive[pid] },
		Now:   func() time.Time { return time.Date(2026, 8, 25, 12, 0, 0, 0, time.UTC) },
	}
}

func linkedConfig(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, "daemon.json")
	if err := SaveCredentials(path, Credentials{
		Server:    "https://armarius.example",
		Token:     "armd_secret",
		MachineID: "m-1",
	}); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestAMachineNobodyLinkedSaysSoRatherThanFailing(t *testing.T) {
	config := filepath.Join(t.TempDir(), "daemon.json")

	got, err := Report(context.Background(), aMachineWith(config, nil, nil))
	if err != nil {
		t.Fatalf("a machine that was never set up is an answer, not a failure: %v", err)
	}

	if got.Linked || got.DaemonRunning {
		t.Errorf("nothing is set up here, yet status said %+v", got)
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Now())
	if !strings.Contains(text.String(), "login") {
		t.Errorf("the answer does not say what to do about it:\n%s", text.String())
	}
}

func TestARunningDaemonIsReportedAsRunning(t *testing.T) {
	config := linkedConfig(t)
	started := time.Date(2026, 8, 25, 11, 0, 0, 0, time.UTC)
	beat := time.Date(2026, 8, 25, 11, 59, 55, 0, time.UTC)
	save(t, config, RunState{
		PID:          4242,
		StartedAt:    started,
		LastBeatOKAt: beat,
		Workplaces: []RegisteredWorkplace{
			{ID: "wp-1", CLIKind: "claude_code", Ready: true, MachineName: "gnust-thinkpad"},
		},
	})

	got, err := Report(context.Background(), aMachineWith(config, map[string]string{"claude": "/usr/bin/claude"}, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	if !got.Linked || got.MachineID != "m-1" {
		t.Errorf("the link this machine runs on did not come through: %+v", got)
	}
	if !got.DaemonRunning || got.DaemonPID != 4242 {
		t.Errorf("a live process was reported as %+v", got)
	}
	if got.StoppedUncleanly {
		t.Error("a running daemon was reported as one that crashed")
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Date(2026, 8, 25, 12, 0, 0, 0, time.UTC))
	if !strings.Contains(text.String(), "5s ago") {
		t.Errorf("the answer does not say how long since the server last heard from here:\n%s", text.String())
	}
}

// A state file with no process behind it means one specific thing, because the file is removed
// on a clean stop: the daemon was killed rather than stopped.
func TestAStateFileWithNoProcessBehindItReadsAsAnUncleanStop(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{PID: 4242, StartedAt: time.Now().Add(-time.Hour)})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: false}))
	if err != nil {
		t.Fatal(err)
	}

	if got.DaemonRunning {
		t.Fatal("a dead process was reported as running")
	}
	if !got.StoppedUncleanly {
		t.Error("a leftover state file is how an unclean stop is visible at all")
	}
}

// The case this whole command exists for. From the web, a machine whose token expired looks
// exactly like a machine that was switched off: both simply stop saying anything. Here the
// process is plainly up and the reason nothing arrives is plainly stated.
func TestADaemonThatIsUpButNotGettingThroughSaysWhy(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID:           4242,
		StartedAt:     time.Now().Add(-time.Hour),
		LastBeatError: "https://armarius.example/daemon/heartbeat answered 401 Unauthorized",
	})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	if !got.DaemonRunning {
		t.Fatal("the process is up; status must not call it dead")
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Now())
	if !strings.Contains(text.String(), "401") {
		t.Errorf("the answer does not say why nothing is reaching the server:\n%s", text.String())
	}
}

// The other case only this command can settle: the machine is up and beating, and an agent CLI
// was uninstalled underneath it. The live sweep and the server's last answer disagree, and
// both are shown, which is what makes the disagreement visible at all.
func TestACLIRemovedUnderneathAWorkingDaemonIsVisible(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID:          4242,
		StartedAt:    time.Now().Add(-time.Hour),
		LastBeatOKAt: time.Now(),
		Workplaces: []RegisteredWorkplace{
			{ID: "wp-1", CLIKind: "claude_code", Ready: true, MachineName: "box"},
			{ID: "wp-2", CLIKind: "gemini", Ready: true, MachineName: "box"},
		},
	})

	// Only claude is on this machine now. gemini went away since the daemon started.
	got, err := Report(context.Background(), aMachineWith(config, map[string]string{"claude": "/usr/bin/claude"}, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	here := map[string]bool{}
	for _, cli := range got.CLIs {
		here[cli.Kind] = true
	}
	if here["gemini"] {
		t.Fatal("gemini is not on this machine; the sweep must not report it")
	}
	if len(got.Workplaces) != 2 {
		t.Fatalf("the server's last answer must be shown as it was, got %+v", got.Workplaces)
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Now())
	printed := text.String()
	if strings.Count(printed, "gemini") != 1 {
		t.Errorf("gemini should appear once — registered, and not here now:\n%s", printed)
	}
	if !strings.Contains(printed, "claude_code") {
		t.Errorf("the CLI that is still here is missing from the answer:\n%s", printed)
	}
}

// A binary on PATH that will not run is the third way a machine quietly offers less than it
// looks like it does, so it has to be named here too.
func TestABrokenCLIIsNamedWithItsReason(t *testing.T) {
	config := linkedConfig(t)
	opts := aMachineWith(config, map[string]string{"codex": "/usr/local/bin/codex"}, nil)
	opts.Discovery.Run = func(context.Context, string, ...string) ([]byte, error) {
		return nil, errors.New("exit status 1: Missing optional dependency")
	}

	got, err := Report(context.Background(), opts)
	if err != nil {
		t.Fatal(err)
	}

	if len(got.CLIs) != 1 || got.CLIs[0].Unusable == "" {
		t.Fatalf("a broken CLI must be reported as broken, got %+v", got.CLIs)
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Now())
	if !strings.Contains(text.String(), "cli_not_runnable") {
		t.Errorf("the answer does not say why codex offers no workplace:\n%s", text.String())
	}
}

// The state file sits beside a config file holding a token that speaks for the whole machine.
// It must never become a second copy of that token.
func TestTheStateFileNeverHoldsTheToken(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{PID: 1, StartedAt: time.Now()})

	raw, err := os.ReadFile(StatePath(config))
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(raw), "armd_") {
		t.Fatalf("the state file carries a machine token:\n%s", raw)
	}
	info, err := os.Stat(StatePath(config))
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm() != 0o600 {
		t.Errorf("state file mode = %v, want 0600", info.Mode().Perm())
	}
}

func TestAStoppedDaemonLeavesNoStateFile(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{PID: 1, StartedAt: time.Now()})

	RemoveState(StatePath(config))

	got, err := Report(context.Background(), aMachineWith(config, nil, nil))
	if err != nil {
		t.Fatal(err)
	}
	if got.StoppedUncleanly {
		t.Error("a daemon that removed its own state file stopped cleanly")
	}
	if got.DaemonRunning {
		t.Error("nothing is running here")
	}
}

// FR-005a wants both halves, and they have to agree.
func TestTheJSONAnswerCarriesTheSameFactsAsTheText(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID:          4242,
		StartedAt:    time.Date(2026, 8, 25, 11, 0, 0, 0, time.UTC),
		LastBeatOKAt: time.Date(2026, 8, 25, 11, 59, 55, 0, time.UTC),
		Workplaces:   []RegisteredWorkplace{{ID: "wp-1", CLIKind: "gemini", Ready: false, NotReadyReason: "cli_removed"}},
	})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	var encoded bytes.Buffer
	if err := got.WriteJSON(&encoded); err != nil {
		t.Fatal(err)
	}
	var answered map[string]any
	if err := json.Unmarshal(encoded.Bytes(), &answered); err != nil {
		t.Fatalf("the machine-readable half is not JSON: %v", err)
	}
	if answered["linked"] != true || answered["daemon_running"] != true {
		t.Errorf("the JSON disagrees with the text: %v", answered)
	}
	// A machine serves every workspace its owner brought it into, so the answer no longer
	// names one at the top (spec 004, data-model §2).
	if _, named := answered["workspace_id"]; named {
		t.Errorf("the answer still names one workspace for the whole machine: %v", answered["workspace_id"])
	}
	places, _ := answered["workplaces"].([]any)
	if len(places) != 1 {
		t.Fatalf("the workplaces did not survive the encoding: %v", answered["workplaces"])
	}
}

// ── spec 004: the fields the desktop app and `status -json` read (T017) ─────────────────────

// A state file written by a daemon from before spec 004 names one workspace at its root. It
// must still read, and that field is simply not carried any more.
func TestAStateFileFromAnOlderDaemonStillReads(t *testing.T) {
	config := linkedConfig(t)
	old := `{
  "pid": 4242,
  "started_at": "2026-08-25T11:00:00Z",
  "server": "https://armarius.example",
  "machine_id": "m-1",
  "workspace_id": "ws-1",
  "workplaces": [{"id": "wp-1", "cli_kind": "claude_code", "ready": true, "not_ready_reason": "", "machine_name": "box"}],
  "last_beat_ok_at": "2026-08-25T11:59:55Z",
  "last_beat_error": ""
}`
	if err := os.WriteFile(StatePath(config), []byte(old), 0o600); err != nil {
		t.Fatal(err)
	}

	state, present, err := LoadState(StatePath(config))
	if err != nil || !present {
		t.Fatalf("an older daemon's state file did not read: present=%v err=%v", present, err)
	}
	if state.PID != 4242 || state.MachineID != "m-1" || len(state.Workplaces) != 1 {
		t.Errorf("the older file read as %+v", state)
	}

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatalf("status failed on an older daemon's state file: %v", err)
	}
	if !got.Running || got.Relinked {
		t.Errorf("an older daemon on the same link read as %+v", got)
	}

	// Written again by this build, the root workspace is gone.
	save(t, config, state)
	var written map[string]any
	if err := json.Unmarshal(readFile(t, StatePath(config)), &written); err != nil {
		t.Fatal(err)
	}
	if _, kept := written["workspace_id"]; kept {
		t.Error("this build still writes a workspace at the root of state.json")
	}
}

func TestTheNewStateFieldsSurviveTheRoundTripAndReachStatus(t *testing.T) {
	config := linkedConfig(t)
	expires := time.Date(2027, 2, 24, 0, 0, 0, 0, time.UTC)
	save(t, config, RunState{
		PID:             4242,
		StartedAt:       time.Date(2026, 8, 25, 11, 0, 0, 0, time.UTC),
		Version:         "0.3.0",
		RunningRuns:     2,
		SymlinkCapable:  true,
		TokenExpiresAt:  &expires,
		TokenRenewError: "renew answered 500",
		TokenRejected:   true,
		Workplaces: []RegisteredWorkplace{
			{ID: "wp-1", WorkspaceID: "ws-a", CLIKind: "claude_code", Ready: true, MachineName: "box"},
		},
	})

	var written map[string]any
	if err := json.Unmarshal(readFile(t, StatePath(config)), &written); err != nil {
		t.Fatal(err)
	}
	for _, field := range []string{"running_runs", "symlink_capable", "token_expires_at", "token_renew_error", "token_rejected"} {
		if _, there := written[field]; !there {
			t.Errorf("state.json has no %q", field)
		}
	}
	places, _ := written["workplaces"].([]any)
	if len(places) != 1 || places[0].(map[string]any)["workspace_id"] != "ws-a" {
		t.Errorf("a workplace in state.json does not say which workspace it is in: %v", written["workplaces"])
	}

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}
	var encoded bytes.Buffer
	if err := got.WriteJSON(&encoded); err != nil {
		t.Fatal(err)
	}
	var answered map[string]any
	if err := json.Unmarshal(encoded.Bytes(), &answered); err != nil {
		t.Fatal(err)
	}
	want := map[string]any{
		"running": true, "pid": float64(4242), "version": "0.3.0", "running_runs": float64(2),
		"symlink_capable": true, "token_expires_at": "2027-02-24T00:00:00Z",
		"token_renew_error": "renew answered 500", "token_rejected": true,
		"server": "https://armarius.example", "machine_id": "m-1",
	}
	for field, value := range want {
		if answered[field] != value {
			t.Errorf("status -json %q = %v, want %v", field, answered[field], value)
		}
	}
}

// `-json` on a machine with no daemon is still an answer, and `running` is in it as false
// rather than missing — the app tells *stopped* from *unknown* by it.
func TestStatusOfAMachineWithNoDaemonSaysRunningFalse(t *testing.T) {
	config := linkedConfig(t)
	got, err := Report(context.Background(), aMachineWith(config, nil, nil))
	if err != nil {
		t.Fatal(err)
	}
	var encoded bytes.Buffer
	if err := got.WriteJSON(&encoded); err != nil {
		t.Fatal(err)
	}
	var answered map[string]any
	if err := json.Unmarshal(encoded.Bytes(), &answered); err != nil {
		t.Fatal(err)
	}
	if running, there := answered["running"]; !there || running != false {
		t.Errorf("running = %v (present %v), want false", running, there)
	}
}

// The expiry outlives the daemon: it is in the config file, so a machine whose daemon is not
// running still says when its token runs out.
func TestTheTokenExpiryIsKnownWithoutARunningDaemon(t *testing.T) {
	config := linkedConfig(t)
	raw := readConfigMap(t, config)
	raw["token_expires_at"] = "2027-02-24T00:00:00Z"
	encoded, _ := json.Marshal(raw)
	if err := os.WriteFile(config, encoded, 0o600); err != nil {
		t.Fatal(err)
	}

	got, err := Report(context.Background(), aMachineWith(config, nil, nil))
	if err != nil {
		t.Fatal(err)
	}
	if got.TokenExpiresAt == nil || got.TokenExpiresAt.Format(time.RFC3339) != "2027-02-24T00:00:00Z" {
		t.Errorf("token_expires_at = %v", got.TokenExpiresAt)
	}
}

// A machine is no longer in one workspace, so the text stops saying which one and lists the
// workplaces under the workspace each is in.
func TestTheTextGroupsWorkplacesByWorkspace(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID: 4242, StartedAt: time.Now(), Server: "https://armarius.example", MachineID: "m-1",
		Workplaces: []RegisteredWorkplace{
			{ID: "wp-1", WorkspaceID: "ws-a", CLIKind: "claude_code", Ready: true, MachineName: "box"},
			{ID: "wp-2", WorkspaceID: "ws-b", CLIKind: "claude_code", Ready: true, MachineName: "box"},
			{ID: "wp-3", WorkspaceID: "ws-a", CLIKind: "kimi", Ready: false, NotReadyReason: "cli_signed_out", MachineName: "box"},
		},
	})
	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Now())
	said := text.String()

	if strings.Contains(said, "Workspace:") {
		t.Errorf("the text still names one workspace for the whole machine:\n%s", said)
	}
	a, b := strings.Index(said, "ws-a"), strings.Index(said, "ws-b")
	kimi := strings.Index(said, "kimi")
	if a < 0 || b < 0 || kimi < 0 {
		t.Fatalf("a workspace or a workplace is missing:\n%s", said)
	}
	// kimi is in ws-a, so it is listed under ws-a, before ws-b's heading.
	if kimi < a || kimi > b {
		t.Errorf("the workplaces are not listed under their workspace:\n%s", said)
	}
	if strings.Count(said, "ws-a") != 1 {
		t.Errorf("ws-a is named more than once; each workspace is one heading:\n%s", said)
	}
}

// A machine that never beat must not claim it beat in the year one.
func TestATimestampNobodyWroteIsAbsentRatherThanTheYearOne(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{PID: 4242, StartedAt: time.Now()})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	var encoded bytes.Buffer
	if err := got.WriteJSON(&encoded); err != nil {
		t.Fatal(err)
	}
	if strings.Contains(encoded.String(), "0001-01-01") {
		t.Errorf("a timestamp nobody wrote was printed as a real one:\n%s", encoded.String())
	}
}

// The real check, on this machine's own process ids. Both answers have to be right, or every
// verdict about a daemon being alive is a coin toss.
func TestTheLivenessCheckTellsThisProcessFromOneThatIsGone(t *testing.T) {
	if !processAlive(os.Getpid()) {
		t.Error("this very process was reported as not running")
	}
	// Process id 0 is never a user process on any platform this builds for.
	if processAlive(0) {
		t.Error("a process id that cannot exist was reported as running")
	}
}

func save(t *testing.T, configPath string, state RunState) {
	t.Helper()
	if err := SaveState(StatePath(configPath), state); err != nil {
		t.Fatal(err)
	}
}

// A daemon that is stopping is doing the right thing, and it looks from every other line of this
// report exactly like one that is running normally. Told apart, so that an operator watching an
// upgrade does not restart it on top of itself (FR-034).
func TestADaemonFinishingItsRunsIsReportedAsStoppingNotAsRunning(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID:       4242,
		StartedAt: time.Date(2026, 8, 25, 11, 0, 0, 0, time.UTC),
		LeavingAt: time.Date(2026, 8, 25, 11, 58, 0, 0, time.UTC),
	})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	if !got.DaemonRunning {
		t.Fatal("a daemon that is still finishing its runs was reported as gone")
	}
	if !got.DaemonLeaving {
		t.Fatal("a daemon on its way out was reported as one that means to keep running")
	}
	var text bytes.Buffer
	got.WriteText(&text, time.Date(2026, 8, 25, 12, 0, 0, 0, time.UTC))
	if !strings.Contains(text.String(), "stopping") {
		t.Errorf("the answer does not say the daemon is stopping:\n%s", text.String())
	}
}

// Being killed during a drain is not the same fault as crashing while running, and on a
// service-managed machine it has a specific cause: the stop timeout is shorter than the runs.
func TestADaemonKilledWhileStoppingSaysThatIsWhatHappened(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{
		PID:       4242,
		StartedAt: time.Date(2026, 8, 25, 11, 0, 0, 0, time.UTC),
		LeavingAt: time.Date(2026, 8, 25, 11, 58, 0, 0, time.UTC),
	})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: false}))
	if err != nil {
		t.Fatal(err)
	}

	var text bytes.Buffer
	got.WriteText(&text, time.Date(2026, 8, 25, 12, 0, 0, 0, time.UTC))
	if !strings.Contains(text.String(), "while it was still stopping") {
		t.Errorf("a daemon killed mid-drain reads as an ordinary crash:\n%s", text.String())
	}
}

// A machine that has never been asked to stop must not read as one that is stopping.
func TestADaemonNobodyStoppedIsNotReportedAsLeaving(t *testing.T) {
	config := linkedConfig(t)
	save(t, config, RunState{PID: 4242, StartedAt: time.Now().Add(-time.Hour)})

	got, err := Report(context.Background(), aMachineWith(config, nil, map[int]bool{4242: true}))
	if err != nil {
		t.Fatal(err)
	}

	if got.DaemonLeaving || got.LeavingAt != nil {
		t.Errorf("a daemon running normally was reported as leaving: %+v", got)
	}
}
