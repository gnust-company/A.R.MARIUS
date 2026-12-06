package main

import (
	"bytes"
	"context"
	"encoding/json"
	"flag"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/agentcli"
	"github.com/gnust-company/armarius-daemon/internal/client"
	"github.com/gnust-company/armarius-daemon/internal/config"
	"github.com/gnust-company/armarius-daemon/internal/discovery"
	"github.com/gnust-company/armarius-daemon/internal/execenv"
	"github.com/gnust-company/armarius-daemon/internal/supervisor"
)

// dispatch runs the command line and hands back what a person would have seen on each stream.
func dispatch(t *testing.T, args ...string) (stdout, stderr string, err error) {
	t.Helper()
	var out, errOut bytes.Buffer
	err = run(context.Background(), args, &out, &errOut)
	return out.String(), errOut.String(), err
}

func TestHelpListsEverySubcommand(t *testing.T) {
	stdout, _, err := dispatch(t, "help")
	if err != nil {
		t.Fatalf("help returned an error: %v", err)
	}
	// The help text is generated from the command table, so this also proves no command can be
	// added to the table and left undocumented.
	for _, c := range commands {
		if !strings.Contains(stdout, c.name) {
			t.Errorf("help does not mention the %q command", c.name)
		}
		if !strings.Contains(stdout, c.summary) {
			t.Errorf("help does not describe the %q command", c.name)
		}
	}
}

func TestVersionPrintsTheBuildStamp(t *testing.T) {
	stdout, _, err := dispatch(t, "version")
	if err != nil {
		t.Fatalf("version returned an error: %v", err)
	}
	if !strings.Contains(stdout, version) {
		t.Errorf("version output %q does not contain the version %q", stdout, version)
	}
}

func TestNoSubcommandIsRefusedAndExplained(t *testing.T) {
	stdout, stderr, err := dispatch(t)
	if err == nil {
		t.Fatal("an empty command line was accepted")
	}
	if stdout != "" {
		t.Errorf("usage went to stdout on failure: %q", stdout)
	}
	if !strings.Contains(stderr, "Usage:") {
		t.Errorf("the operator was not shown how to use the program: %q", stderr)
	}
}

func TestUnknownSubcommandNamesWhatWasNotUnderstood(t *testing.T) {
	_, _, err := dispatch(t, "shutdown")
	if err == nil {
		t.Fatal("an unknown subcommand was accepted")
	}
	if !strings.Contains(err.Error(), "shutdown") {
		t.Errorf("the error does not say which word was not understood: %v", err)
	}
}

// Every declared subcommand must be reachable. A command sitting in the table that dispatch
// cannot reach would show up in help and then do nothing at all.
func TestEverySubcommandIsReachable(t *testing.T) {
	for _, c := range commands {
		t.Run(c.name, func(t *testing.T) {
			_, _, err := dispatch(t, c.name, "-h")
			if err != nil {
				t.Fatalf("-h on %q returned an error: %v", c.name, err)
			}
		})
	}
}

// Asking a subcommand for help is a request, not a mistake: it must succeed and describe the
// flags, so an operator can find out what to pass before passing anything.
func TestSubcommandHelpDescribesItsFlags(t *testing.T) {
	stdout, _, err := dispatch(t, "login", "-h")
	if err != nil {
		t.Fatalf("login -h returned an error: %v", err)
	}
	if !strings.Contains(stdout, "-server") {
		t.Errorf("login -h does not mention the -server flag: %q", stdout)
	}
	// The way out for a machine with no desktop, and for anything running unattended. A flag
	// nobody can find is a flag that does not exist.
	if !strings.Contains(stdout, "-no-browser") {
		t.Errorf("login -h does not mention the -no-browser flag: %q", stdout)
	}
}

func TestLoginRefusesToRunWithoutAServer(t *testing.T) {
	_, _, err := dispatch(t, "login")
	if err == nil {
		t.Fatal("login ran without being told which server to link to")
	}
	if !strings.Contains(err.Error(), "-server") {
		t.Errorf("the error does not name the missing flag: %v", err)
	}
}

// Every subcommand this program declares is now built, so none of them may still answer with
// the not-built-yet notice. The check is over the declared list rather than a written-out one,
// so a fourth subcommand added later without its behaviour is caught here.
func TestNoSubcommandStillReportsItselfUnbuilt(t *testing.T) {
	for _, c := range commands {
		if strings.Contains(c.summary, "not built") {
			t.Errorf("%s still describes itself as unbuilt", c.name)
		}
	}
}

// noAgentCLIsHere empties PATH and the login shell for one test. `status` sweeps the machine
// for agent CLIs and asks each one found for its version; on a developer's machine that would
// start whatever real CLIs are installed, some of which must not be run at all here.
func noAgentCLIsHere(t *testing.T) {
	t.Helper()
	t.Setenv("PATH", t.TempDir())
	t.Setenv("SHELL", "")
}

// `status` answers rather than fails. A machine nobody has linked is a state to report, not an
// error: reporting it is the entire job (FR-005a).
func TestStatusAnswersOnAMachineThatWasNeverLinked(t *testing.T) {
	noAgentCLIsHere(t)
	out, _, err := dispatch(t, "status", "-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err != nil {
		t.Fatalf("status failed instead of answering: %v", err)
	}
	if !strings.Contains(out, "not linked") {
		t.Errorf("status did not say the machine is not linked:\n%s", out)
	}
	if !strings.Contains(out, "not running") {
		t.Errorf("status did not say whether a daemon is running:\n%s", out)
	}
}

// The machine-readable half of FR-005a. It has to parse, and it has to carry the same answers
// the person-readable half gives.
func TestStatusAlsoAnswersInAFormAMachineCanRead(t *testing.T) {
	noAgentCLIsHere(t)
	out, _, err := dispatch(t, "status", "-json", "-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err != nil {
		t.Fatalf("status -json failed: %v", err)
	}
	var answered map[string]any
	if err := json.Unmarshal([]byte(out), &answered); err != nil {
		t.Fatalf("status -json did not print JSON: %v\n%s", err, out)
	}
	if answered["linked"] != false || answered["daemon_running"] != false {
		t.Errorf("the JSON disagrees with the text: %v", answered)
	}
	// The name contracts/daemon-cli.md of spec 004 gives it, present and false rather than
	// missing: no daemon is an answer (T017).
	if running, there := answered["running"]; !there || running != false {
		t.Errorf(`status -json with no daemon has "running" = %v (present %v), want false`, running, there)
	}
}

// ── `login -token-stdin` (spec 004, T016) ─────────────────────────────────────

// tokenOnStdin is the desktop app piping a machine token into the command.
func tokenOnStdin(t *testing.T, typed string) {
	t.Helper()
	asPerson(t, false, typed)
}

func TestLoginTakesTheTokenFromStdinAndWritesTheThreeFields(t *testing.T) {
	tokenOnStdin(t, "armd_from_app\n")
	path := filepath.Join(t.TempDir(), "daemon", "daemon.json")
	// The desktop app writes its own settings first; they must survive.
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(`{"auto_update": false, "auto_reload": true}`), 0o600); err != nil {
		t.Fatal(err)
	}

	stdout, stderr, err := dispatch(t, "login", "-token-stdin",
		"-server", "https://armarius.example/", "-machine", "m-app", "-config", path)
	if err != nil {
		t.Fatalf("login -token-stdin failed: %v (stderr %q)", err, stderr)
	}
	if strings.Contains(stdout+stderr, "armd_from_app") {
		t.Error("the token was printed")
	}

	creds, err := client.LoadCredentials(path)
	if err != nil {
		t.Fatalf("what login wrote does not load: %v", err)
	}
	if creds.Token != "armd_from_app" || creds.MachineID != "m-app" || creds.Server != "https://armarius.example" {
		t.Errorf("wrote machine %q on %q (token right: %v)", creds.MachineID, creds.Server, creds.Token == "armd_from_app")
	}
	raw, _ := os.ReadFile(path)
	var written map[string]any
	if err := json.Unmarshal(raw, &written); err != nil {
		t.Fatal(err)
	}
	if written["auto_update"] != false || written["auto_reload"] != true {
		t.Errorf("the app's own settings were lost: %v", written)
	}
	if _, named := written["workspace_id"]; named {
		t.Error("login still writes a workspace; a machine no longer belongs to one")
	}
	if runtime.GOOS != "windows" {
		info, err := os.Stat(path)
		if err != nil {
			t.Fatal(err)
		}
		if mode := info.Mode().Perm(); mode != 0o600 {
			t.Errorf("the token file is at mode %o, want 600", mode)
		}
	}
}

// No browser, no question, and no *already linked* check: the app is replacing its own link on
// purpose, and there is nobody at a terminal to ask (contracts/daemon-cli.md).
func TestLoginFromStdinAsksNothingAndOpensNothing(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("the fake desktop is an xdg-open, which is the Linux and BSD branch")
	}
	log := fakeDesktop(t)
	// A terminal that would answer *no* if it were asked: being asked at all is the failure.
	asPerson(t, true, "armd_second\n")
	path := filepath.Join(t.TempDir(), "daemon.json")
	if err := client.SaveCredentials(path, client.Credentials{
		Server: "https://armarius.example", Token: "armd_first", MachineID: "m-app",
	}); err != nil {
		t.Fatal(err)
	}

	stdout, _, err := dispatch(t, "login", "-token-stdin",
		"-server", "https://armarius.example", "-machine", "m-app", "-config", path)
	if err != nil {
		t.Fatalf("login -token-stdin on a linked machine failed: %v", err)
	}
	if strings.Contains(stdout, "[y/N]") {
		t.Errorf("login -token-stdin asked a question:\n%s", stdout)
	}
	if opened := openedURLs(t, log); len(opened) != 0 {
		t.Errorf("login -token-stdin opened %v", opened)
	}
	creds, err := client.LoadCredentials(path)
	if err != nil || creds.Token != "armd_second" {
		t.Error("the token from stdin did not replace the old one")
	}
}

func TestAnEmptyTokenOnStdinIsRefusedAndWritesNothing(t *testing.T) {
	for name, typed := range map[string]string{"nothing": "", "only blanks": "  \n\t\n"} {
		t.Run(name, func(t *testing.T) {
			tokenOnStdin(t, typed)
			path := filepath.Join(t.TempDir(), "daemon.json")

			_, _, err := dispatch(t, "login", "-token-stdin",
				"-server", "https://armarius.example", "-machine", "m-app", "-config", path)
			if err == nil {
				t.Fatal("an empty token was accepted")
			}
			if !strings.Contains(err.Error(), "stdin") {
				t.Errorf("the reason does not say where the token was missing from: %v", err)
			}
			if _, statErr := os.Stat(path); !os.IsNotExist(statErr) {
				t.Error("a refused login still wrote a config file")
			}
		})
	}
}

func TestLoginFromStdinNeedsTheServerAndTheMachine(t *testing.T) {
	for name, args := range map[string][]string{
		"no server":  {"login", "-token-stdin", "-machine", "m-app"},
		"no machine": {"login", "-token-stdin", "-server", "https://armarius.example"},
	} {
		t.Run(name, func(t *testing.T) {
			tokenOnStdin(t, "armd_from_app")
			path := filepath.Join(t.TempDir(), "daemon.json")
			_, _, err := dispatch(t, append([]string{"login", "-config", path}, args[1:]...)...)
			if err == nil {
				t.Fatal("login -token-stdin went ahead without saying which link it is")
			}
			if _, statErr := os.Stat(path); !os.IsNotExist(statErr) {
				t.Error("a refused login still wrote a config file")
			}
		})
	}
}

// The token reaches this program on stdin and nowhere else, so it never sits in a process list
// (`ps`, /proc/<pid>/cmdline, Task Manager) where every account on the machine can read it.
func TestTheTokenCanNeverBeGivenAsAnArgument(t *testing.T) {
	// No flag of `login` that takes a value is about the token. The one token flag is a switch.
	fs, _ := newLoginFlags(io.Discard)
	fs.VisitAll(func(f *flag.Flag) {
		if !strings.Contains(strings.ToLower(f.Name), "token") {
			return
		}
		switchFlag, isSwitch := f.Value.(interface{ IsBoolFlag() bool })
		if !isSwitch || !switchFlag.IsBoolFlag() {
			t.Errorf("login has a -%s flag that takes a value", f.Name)
		}
	})

	for name, args := range map[string][]string{
		"-token":           {"login", "-token", "armd_in_argv", "-server", "https://armarius.example", "-machine", "m"},
		"-token-stdin=…":   {"login", "-token-stdin=armd_in_argv", "-server", "https://armarius.example", "-machine", "m"},
		"positional token": {"login", "-token-stdin", "-server", "https://armarius.example", "-machine", "m", "armd_in_argv"},
	} {
		t.Run(name, func(t *testing.T) {
			tokenOnStdin(t, "")
			path := filepath.Join(t.TempDir(), "daemon.json")
			// -config first: flags after a positional word are not parsed, and this test must
			// never fall back to the real ~/.armarius.
			stdout, stderr, err := dispatch(t, append([]string{"login", "-config", path}, args[1:]...)...)
			if err == nil {
				t.Fatal("a token given on the command line was accepted")
			}
			if raw, readErr := os.ReadFile(path); readErr == nil && strings.Contains(string(raw), "armd_in_argv") {
				t.Error("a token from the command line was written")
			}
			if strings.Contains(stdout+stderr+err.Error(), "armd_in_argv") {
				t.Error("the refusal repeated the token back")
			}
		})
	}
}

func TestLoginSaysItLinksThisMachineToYourAccount(t *testing.T) {
	for _, c := range commands {
		if c.name == "login" && c.summary != "link this machine to your account" {
			t.Errorf("login is described as %q", c.summary)
		}
	}
}

// `start` is built as far as registering this machine and beating (T033–T038). Pointed at a
// config file that holds no token, it must refuse on the missing token rather than at the door.
func TestStartRefusesAMachineThatWasNeverLinked(t *testing.T) {
	_, _, err := dispatch(t, "start", "-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err == nil {
		t.Fatal("start reported success on a machine with no token")
	}
	if !strings.Contains(err.Error(), "login") {
		t.Errorf("the error does not tell the operator to link the machine first: %v", err)
	}
}

// `login` is built (T030), so it must no longer answer with the not-built-yet notice. Given a
// server that does not resolve it has to fail on the call itself — proof that it got as far as
// trying, rather than stopping at the door.
func TestLoginActuallyGoesAndTalksToTheServer(t *testing.T) {
	_, _, err := dispatch(t, "login", "-server", "https://armarius.invalid", "-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err == nil {
		t.Fatal("login reported success against a server that does not exist")
	}
	if !strings.Contains(err.Error(), "/daemon/link/start") {
		t.Errorf("login failed somewhere other than the call it exists to make: %v", err)
	}
}

func TestDefaultConfigPathIsUnderTheArmariusDirectory(t *testing.T) {
	got := defaultConfigPath()
	if !strings.Contains(got, ".armarius") || !strings.HasSuffix(got, "daemon.json") {
		t.Errorf("default config path %q is not ~/.armarius/daemon.json", got)
	}
}

func TestTheSweepAsksTheSameRegisterTheRunnerWritesTo(t *testing.T) {
	// FR-022 holds only while these two are the same object. A fresh `&supervisor.Runs{}` here
	// compiles, runs, reports nothing, and deletes the working directory of a live agent — so
	// the identity is asserted rather than left to whoever edits `start` next.
	held := &supervisor.Runs{}
	work := supervisor.RunOptions{
		WorkRoot:  "/var/armarius/work",
		StateRoot: "/var/armarius/stores",
		Runs:      held,
	}

	sweeper := housekeeping(config.Defaults(), work, client.Session{})

	if sweeper.Runs != execenv.RunHolder(held) {
		t.Fatal("vòng quét hỏi một sổ khác cái sổ lượt chạy ghi vào")
	}
	if sweeper.WorkRoot != work.WorkRoot || sweeper.StateRoot != work.StateRoot {
		t.Fatalf("vòng quét nhìn vào chỗ khác: %s, %s", sweeper.WorkRoot, sweeper.StateRoot)
	}
}

func TestTheSweepTakesTheRetentionsTheOperatorSet(t *testing.T) {
	// FR-021 and FR-027 both say the retention is settable. A collector built from the
	// defaults instead of from the file would leave every one of those settings inert.
	settings := config.Defaults()
	settings.WorkDirRetention = config.Duration(90 * time.Minute)
	settings.SessionRetention = config.Duration(48 * time.Hour)
	settings.OrphanRetention = config.Duration(30 * 24 * time.Hour)

	sweeper := housekeeping(settings, supervisor.RunOptions{Runs: &supervisor.Runs{}}, client.Session{})

	if sweeper.WorkDirRetention != 90*time.Minute {
		t.Errorf("work_dir_retention = %s", sweeper.WorkDirRetention)
	}
	if sweeper.SessionRetention != 48*time.Hour {
		t.Errorf("session_retention = %s", sweeper.SessionRetention)
	}
	if sweeper.OrphanRetention != 30*24*time.Hour {
		t.Errorf("orphan_retention = %s", sweeper.OrphanRetention)
	}
}

func TestTheWatchdogIsBuiltFromTheRegistryRatherThanLeftOnItsDefault(t *testing.T) {
	// The supervisor has always been able to take a threshold of each CLI's own, and until this
	// was wired nothing ever handed it one: `RunOptions` filled in a watchdog with no overrides
	// and every CLI on every machine ran on the base. That compiles, runs, and is
	// indistinguishable from the wiring working — so what the watchdog was built from is
	// asserted here (FR-031, FR-031a).
	watchdog, err := silenceWatchdog(agentcli.Silences())
	if err != nil {
		t.Fatalf("máy không dựng nổi bộ canh im lặng của chính nó: %v", err)
	}
	for _, row := range agentcli.All() {
		want := supervisor.DefaultSilenceThreshold
		if row.Silence > 0 {
			want = row.Silence
		}
		if got := watchdog.Threshold(string(row.Kind)); got != want {
			t.Errorf("%s bị cắt ở %s, mong %s", row.Kind, got, want)
		}
	}
	if pulled := watchdog.Loosened(); len(pulled) != 0 {
		t.Errorf("bảng đặc tính có mục bị siết lại mà máy vẫn chạy im: %v", pulled)
	}
}

func TestALooseThresholdIsPulledBackOnTheVeryPathTheMachineUses(t *testing.T) {
	// FR-031a, driven down the path `start` takes rather than against the watchdog alone. The
	// registry declares no thresholds today — agentcli says so out loud — so this hands the
	// same function a table that tries to switch the safety net off, and proves the machine
	// would clamp it and say so rather than run under it.
	watchdog, err := silenceWatchdog(map[string]time.Duration{
		"claude_code": supervisor.DefaultSilenceThreshold + time.Hour,
		"codex":       time.Minute,
	})
	if err != nil {
		t.Fatalf("silenceWatchdog trả về lỗi: %v", err)
	}
	if got := watchdog.Threshold("claude_code"); got != supervisor.DefaultSilenceThreshold {
		t.Errorf("một mục nới rộng được nhận: cắt ở %s, mong %s", got, supervisor.DefaultSilenceThreshold)
	}
	if got := watchdog.Threshold("codex"); got != time.Minute {
		t.Errorf("một mục siết chặt bị bỏ qua: cắt ở %s, mong %s", got, time.Minute)
	}
	if pulled := watchdog.Loosened(); len(pulled) != 1 || pulled[0].CLI != "claude_code" {
		t.Errorf("mục bị siết lại không được nói ra: %v", pulled)
	}
}

func TestAWorkplaceCarriesTheAnswerItsOwnBinaryGave(t *testing.T) {
	// FR-017 forbids deciding what a CLI can do from its name, so the answer has to travel from
	// the probe to the run. It used to stop at the server: capabilities were reported and never
	// read again, and every workplace on this machine was driven as though it had said yes to
	// everything.
	registered := []client.RegisteredWorkplace{
		{ID: "wp-1", CLIKind: "claude_code", Ready: true},
		{ID: "wp-2", CLIKind: "codex", Ready: true},
	}
	found := []discovery.Found{
		{Kind: agentcli.ClaudeCode, Family: agentcli.FamilyOneShot, Path: "/usr/bin/claude"},
		{Kind: agentcli.Codex, Family: agentcli.FamilyOneShot, Path: "/usr/local/bin/codex"},
	}
	answers := map[string]discovery.Capabilities{
		"claude_code": {Resumable: true},
		// The same kind of CLI, on a machine whose copy answered otherwise. This is the case the
		// name-based lookup would get wrong.
		"codex": {Resumable: false},
	}

	places := workplacesOnThisMachine(registered, found, answers)
	if len(places) != 2 {
		t.Fatalf("có %d chỗ làm, mong 2: %+v", len(places), places)
	}
	if !places["wp-1"].Resumable {
		t.Error("chỗ làm khai nối lại được mà lại mang câu trả lời ngược")
	}
	if places["wp-2"].Resumable {
		t.Error("chỗ làm khai không nối lại được vẫn được ghi là nối lại được")
	}
}

func TestAWorkplaceThisBuildCannotDriveIsLeftOut(t *testing.T) {
	// The server knows of more kinds than any one build carries. Leaving one in the map would
	// mean asking for work there, winning a run that fails during setup, and being offered the
	// same run again — forever, a slot at a time.
	places := workplacesOnThisMachine(
		[]client.RegisteredWorkplace{{ID: "wp-1", CLIKind: "opencode", Ready: true}},
		[]discovery.Found{{Kind: "opencode", Family: agentcli.FamilyOneShot, Path: "/usr/local/bin/opencode"}},
		map[string]discovery.Capabilities{"opencode": {}},
	)
	if len(places) != 0 {
		t.Errorf("máy nhận việc ở chỗ làm nó chưa lái được: %+v", places)
	}
}

// Two packages hold the same number and neither may import the other: the operator's config
// needs a default to run without a file, and the supervisor needs one to run without a config.
// This is the only place in the program that can see both, so it is the only place the two can
// be held together — and the day they drift, a machine on its defaults would drain for one
// length while the daemon replacing it waits for another.
func TestTheDefaultsAnOperatorGetsAreTheOnesTheSupervisorEnforces(t *testing.T) {
	defaults := config.Defaults()
	if got := defaults.DrainPatience.Duration(); got != supervisor.DefaultDrainPatience {
		t.Errorf(
			"config default drain_patience = %s, supervisor default = %s",
			got, supervisor.DefaultDrainPatience,
		)
	}
	if got := defaults.HeartbeatInterval.Duration(); got != supervisor.DefaultHeartbeatInterval {
		t.Errorf(
			"config default heartbeat_interval = %s, supervisor default = %s",
			got, supervisor.DefaultHeartbeatInterval,
		)
	}
}

// The drain is bounded by what the machine's service manager allows a stop to take. Longer than
// systemd's default TimeoutStopSec and the process is destroyed mid-drain, which cuts the run
// anyway *and* leaves the state file behind, making an orderly stop look like a crash.
func TestTheDefaultDrainFitsInsideAnOrdinaryServiceStopTimeout(t *testing.T) {
	const systemdDefaultStopTimeout = 90 * time.Second
	if supervisor.DefaultDrainPatience >= systemdDefaultStopTimeout {
		t.Errorf(
			"the default drain is %s, which a service manager stopping at %s would destroy",
			supervisor.DefaultDrainPatience, systemdDefaultStopTimeout,
		)
	}
}

// linkStub is the two endpoints `login` talks to, answering *approved* on the first poll so the
// command finishes in about a second.
func linkStub(t *testing.T) *httptest.Server {
	t.Helper()
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/daemon/link/start":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"code":       "KQ7F-M2XD",
				"verify_url": "http://localhost:3000/link?code=KQ7F-M2XD",
				"expires_in": 600, "interval": 1,
			})
		case "/daemon/link/poll":
			_ = json.NewEncoder(w).Encode(map[string]any{
				"status": "approved", "machine_id": "m-1", "workspace_id": "w-1",
				"token": "armd_secret",
			})
		default:
			t.Errorf("login called an endpoint nobody built: %s", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
		}
	}))
}

// fakeDesktop puts an `xdg-open` on PATH that records what it was asked to open and opens
// nothing, and returns the file it records into.
//
// The point of going through a real program rather than a stub function: the opener path is the
// one review found a hole in, and until this existed **nothing in CI ever ran it** — the tests
// in internal/client all replace `OpenBrowser` with a function of their own, so `exec.LookPath`,
// the argument list, and the wiring in `runLogin` were covered by nothing at all.
func fakeDesktop(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	log := filepath.Join(dir, "opened.txt")
	script := "#!/bin/sh\nprintf '%s\\n' \"$1\" >> " + log + "\n"
	if err := os.WriteFile(filepath.Join(dir, "xdg-open"), []byte(script), 0o755); err != nil { //nolint:gosec // a test's own fake program
		t.Fatalf("could not write the fake opener: %v", err)
	}
	t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
	t.Setenv("DISPLAY", ":0")
	t.Setenv("WAYLAND_DISPLAY", "")
	return log
}

func openedURLs(t *testing.T, log string) []string {
	t.Helper()
	// The opener is started and not waited on, so give the child a moment to have run.
	for range 20 {
		if raw, err := os.ReadFile(log); err == nil { //nolint:gosec // the test's own file
			if lines := strings.Fields(string(raw)); len(lines) > 0 {
				return lines
			}
		}
		time.Sleep(50 * time.Millisecond)
	}
	return nil
}

func TestLoginOpensThePageThroughTheRealOpener(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("the fake desktop is an xdg-open, which is the Linux and BSD branch")
	}
	server := linkStub(t)
	defer server.Close()
	log := fakeDesktop(t)

	_, _, err := dispatch(t, "login", "-server", server.URL,
		"-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err != nil {
		t.Fatalf("login failed: %v", err)
	}
	opened := openedURLs(t, log)
	if len(opened) != 1 || opened[0] != "http://localhost:3000/link?code=KQ7F-M2XD" {
		t.Errorf("the desktop was asked to open %v, not the address the server gave", opened)
	}
}

// The environment variable is the way a script, a CI job, or an image build says *do not touch
// the desktop*. Asserted at the command level because that is the only layer that reads it.
func TestTheNoBrowserEnvironmentVariableIsObeyedByTheCommand(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("the fake desktop is an xdg-open, which is the Linux and BSD branch")
	}
	server := linkStub(t)
	defer server.Close()
	log := fakeDesktop(t)
	t.Setenv("ARMARIUS_NO_BROWSER", "1")

	stdout, _, err := dispatch(t, "login", "-server", server.URL,
		"-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err != nil {
		t.Fatalf("login failed: %v", err)
	}
	if opened := openedURLs(t, log); len(opened) != 0 {
		t.Errorf("ARMARIUS_NO_BROWSER was set and the desktop was still asked to open %v", opened)
	}
	// And it still says where to go, or the variable would have taken the flow away with the
	// browser.
	if !strings.Contains(stdout, "http://localhost:3000/link?code=KQ7F-M2XD") {
		t.Errorf("nothing opened and nothing printed either; login said:\n%s", stdout)
	}
}

func TestTheNoBrowserFlagIsObeyedByTheCommand(t *testing.T) {
	if runtime.GOOS != "linux" {
		t.Skip("the fake desktop is an xdg-open, which is the Linux and BSD branch")
	}
	server := linkStub(t)
	defer server.Close()
	log := fakeDesktop(t)

	if _, _, err := dispatch(t, "login", "-no-browser", "-server", server.URL,
		"-config", filepath.Join(t.TempDir(), "daemon.json")); err != nil {
		t.Fatalf("login failed: %v", err)
	}
	if opened := openedURLs(t, log); len(opened) != 0 {
		t.Errorf("-no-browser was given and the desktop was still asked to open %v", opened)
	}
}

// An address the server made up must stop the command, not be printed as somewhere to go.
func TestAnApprovalAddressThatIsNotAWebPageStopsLogin(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{
			"code": "KQ7F-M2XD", "verify_url": "file:///etc/passwd",
			"expires_in": 600, "interval": 1,
		})
	}))
	defer server.Close()

	stdout, _, err := dispatch(t, "login", "-server", server.URL,
		"-config", filepath.Join(t.TempDir(), "daemon.json"))
	if err == nil {
		t.Fatal("login accepted an approval address that is not a web page")
	}
	if strings.Contains(stdout, "file:///etc/passwd") {
		t.Errorf("login printed the address it had just refused:\n%s", stdout)
	}
}

// ── `login` trên một máy đã được nối (FR-001e, issue #285) ───────────────────────────────────────

// asPerson makes this test the person at the terminal, answering with what they type.
func asPerson(t *testing.T, terminal bool, typed string) {
	t.Helper()
	oldIn, oldTerminal := stdin, stdinIsTerminal
	stdin = strings.NewReader(typed)
	stdinIsTerminal = func() bool { return terminal }
	t.Cleanup(func() { stdin, stdinIsTerminal = oldIn, oldTerminal })
}

func linkedConfig(t *testing.T) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "daemon.json")
	if err := client.SaveCredentials(path, client.Credentials{
		Server: "https://old.example", Token: "armd_old", MachineID: "m-old",
	}); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestAYesOrNoQuestionIsNoUnlessTheAnswerIsYes(t *testing.T) {
	for typed, want := range map[string]bool{
		"y\n": true, "yes\n": true, "Y\n": true, " YES \n": true,
		"\n": false, "n\n": false, "no\n": false, "maybe\n": false, "": false, "y": true,
	} {
		var out bytes.Buffer
		got, err := askYesNo(strings.NewReader(typed), &out)("Replace the current link?")
		if err != nil {
			t.Fatalf("%q: %v", typed, err)
		}
		if got != want {
			t.Errorf("gõ %q thì được hiểu là %v, muốn %v — mặc định phải là không", typed, got, want)
		}
		if !strings.Contains(out.String(), "[y/N]") {
			t.Errorf("câu hỏi không cho thấy mặc định là không: %q", out.String())
		}
	}
}

func TestLoginOnALinkedMachineWithNoTerminalRefusesAndChangesNothing(t *testing.T) {
	asPerson(t, false, "")
	path := linkedConfig(t)
	before, _ := os.ReadFile(path)

	_, _, err := dispatch(t, "login", "-server", "https://armarius.invalid", "-config", path)
	if err == nil || !strings.Contains(err.Error(), "-yes") {
		t.Fatalf("không có terminal để hỏi mà login không từ chối kèm cách đồng ý trước: %v", err)
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Error("bị từ chối mà file cấu hình vẫn bị đổi")
	}
}

func TestAnsweringNoIsAnAnswerNotAFailure(t *testing.T) {
	asPerson(t, true, "n\n")
	path := linkedConfig(t)
	before, _ := os.ReadFile(path)

	stdout, _, err := dispatch(t, "login", "-server", "https://armarius.invalid", "-config", path)
	if err != nil {
		t.Fatalf("người ta trả lời không, mà lệnh báo hỏng: %v", err)
	}
	if !strings.Contains(stdout, "m-old") || !strings.Contains(stdout, "Nothing was changed") {
		t.Errorf("không báo kết nối nào được giữ:\n%s", stdout)
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Error("trả lời không mà file cấu hình vẫn bị đổi")
	}
}

func TestLoginOffersAWayToAgreeInAdvance(t *testing.T) {
	stdout, _, err := dispatch(t, "login", "-h")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(stdout, "-yes") {
		t.Errorf("login -h không có cờ đồng ý trước cho script:\n%s", stdout)
	}
}

// The bug the first live run of FR-001e caught: stdin redirected from /dev/null is a character
// device, and asking only that took a script for a person — it was asked, read nothing, and
// exited as if someone had said no, instead of refusing and naming -yes.
func TestNeitherNullNorAPipeNorAFileIsAPersonAtATerminal(t *testing.T) {
	null, err := os.Open(os.DevNull)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = null.Close() }()
	if isTerminal(null.Fd()) {
		t.Error("/dev/null được coi là một người ngồi ở terminal")
	}

	r, w, err := os.Pipe()
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = r.Close(); _ = w.Close() }()
	if isTerminal(r.Fd()) {
		t.Error("một pipe được coi là một người ngồi ở terminal")
	}

	file, err := os.CreateTemp(t.TempDir(), "stdin")
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = file.Close() }()
	if isTerminal(file.Fd()) {
		t.Error("một file thường được coi là một người ngồi ở terminal")
	}
}

// ── what this machine says about its sign-ins (FR-007r) ───────────────────────

func TestOnlyACLIThatAnsweredCarriesAnAnswer(t *testing.T) {
	reported := []client.WorkplaceReport{{CLIKind: "claude_code"}, {CLIKind: "gemini"}}

	carrying := withSignIns(reported, map[string]bool{"claude_code": false})

	if said := carrying[0].SignedIn; said == nil || *said {
		t.Errorf("claude_code carries %v, want an explicit false", said)
	}
	if carrying[1].SignedIn != nil {
		t.Errorf("gemini was never asked and carries %v", *carrying[1].SignedIn)
	}
	if reported[0].SignedIn != nil {
		t.Error("the list every later report starts from was written into")
	}
}

// An answer from the last report must not ride along on the next one once the CLI can no
// longer be asked.
func TestAnAnswerNoLongerGivenIsNoLongerCarried(t *testing.T) {
	yes := true
	reported := []client.WorkplaceReport{{CLIKind: "claude_code", SignedIn: &yes}}

	carrying := withSignIns(reported, map[string]bool{})

	if carrying[0].SignedIn != nil {
		t.Errorf("carries %v from a report nobody is standing behind", *carrying[0].SignedIn)
	}
}

func TestOnlyAWorkplaceWhoseReadinessMovedIsNews(t *testing.T) {
	before := []client.RegisteredWorkplace{
		{ID: "a", CLIKind: "claude_code", Ready: true, MachineName: "laptop"},
		{ID: "b", CLIKind: "gemini", Ready: false, NotReadyReason: "cli_removed", MachineName: "laptop"},
	}
	after := []client.RegisteredWorkplace{
		{ID: "a", CLIKind: "claude_code", Ready: false, NotReadyReason: "cli_signed_out", MachineName: "laptop"},
		{ID: "b", CLIKind: "gemini", Ready: false, NotReadyReason: "cli_removed", MachineName: "laptop"},
	}

	lines := readinessNews(before, after)

	if len(lines) != 1 || lines[0] != "claude_code on laptop: now not ready (cli_signed_out)" {
		t.Errorf("news = %q", lines)
	}
	if back := readinessNews(after, before); len(back) != 1 || back[0] != "claude_code on laptop: now ready" {
		t.Errorf("news on the way back = %q", back)
	}
}
