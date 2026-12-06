package client

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"text/tabwriter"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/discovery"
)

// The `status` command answers, on the machine itself, what state that machine is in (FR-005a).
//
// It asks the server nothing, and that is the whole point. The Machines screen on the web can
// only ever say a machine has gone *quiet*, and four different things look identical from
// there: the machine is off, the daemon died, the token expired, or the agent CLI was
// uninstalled. Three of those four are only distinguishable from inside the machine, and the
// fourth — the machine being off — is the one case where nobody can run this command at all.
//
// So every answer here comes from three local sources, and none of them is the network:
//
//   - the config file `login` wrote — which server this machine is linked to, and as what;
//   - a state file `start` writes and keeps fresh — the process holding this machine open, and
//     what the server last said about its workplaces;
//   - a live sweep of this machine's PATH — which agent CLIs are here *now*, which is what
//     turns "gemini is registered" plus "gemini is gone" into a visible contradiction.

// stateFile is the name `start` leaves beside the config file. It holds no secret — the token
// stays in the config file — but it is written 0600 anyway, because it names the server and
// machine this box belongs to and there is no reason for other accounts to read that.
const stateFile = "state.json"

// The two other files a running daemon keeps beside its config (FR-008m).
const (
	logFile         = "daemon.log"
	stopRequestFile = "stop.request"
)

// RunState is what a running daemon leaves on disk for `status` to read.
type RunState struct {
	PID       int       `json:"pid"`
	StartedAt time.Time `json:"started_at"`
	// Server and MachineID are the link this daemon runs on, as it read them at start (FR-001e).
	// `login` can replace the config file under a running daemon, which carries on with the link
	// it started on; without these, `status` paired the new link from the file with the old
	// daemon's beats and reported a machine that had never once beaten as healthy. Neither is a
	// secret — the token stays in the config file only.
	//
	// There is no workspace here any more: a machine serves every workspace its owner brought it
	// into, and each workplace below says which one it is in (spec 004, data-model §2). A file
	// an older daemon wrote with `workspace_id` at its root still reads; the field is ignored.
	Server    string `json:"server,omitempty"`
	MachineID string `json:"machine_id,omitempty"`
	// Version is the release of the daemon that wrote this file.
	Version string `json:"version,omitempty"`
	// Workplaces is the server's own last answer, kept verbatim. `status` must be able to say
	// what the server thinks while the server is unreachable, which is exactly the case where
	// asking it would fail.
	Workplaces []RegisteredWorkplace `json:"workplaces"`
	// RunningRuns is how many runs this daemon holds right now, refreshed every beat. The
	// desktop app asks before quitting while it is not zero (FR-012 of spec 004).
	RunningRuns int `json:"running_runs"`
	// SymlinkCapable is what the link probe at start established. False on Windows without
	// Developer Mode, and the app says how to fix it (FR-016 of spec 004).
	SymlinkCapable bool `json:"symlink_capable"`
	// TokenExpiresAt is when this machine's token runs out as far as it knows; absent while it
	// does not (FR-021 of spec 004).
	TokenExpiresAt *time.Time `json:"token_expires_at,omitempty"`
	// TokenRenewError is why the last renewal failed, and empty once one works.
	TokenRenewError string `json:"token_renew_error"`
	// TokenRejected is true once the server answered 401 to a beat or a renewal, and false again
	// after the next beat that gets through. The desktop app reads it as *signed out* and asks
	// its person to sign in again (FR-007a of spec 004).
	TokenRejected bool `json:"token_rejected"`
	// LastBeatOKAt and LastBeatError are refreshed every beat. Without them a daemon whose
	// token expired looks identical to a healthy one: the process is up, the workplaces read
	// ready, and nothing at all is reaching the server.
	LastBeatOKAt  time.Time `json:"last_beat_ok_at"`
	LastBeatError string    `json:"last_beat_error"`
	// LeavingAt is written the moment this daemon is told to stop, and it is what turns an
	// upgrade from a race into a handover: the daemon starting up reads it to tell a process
	// that is finishing its last runs from one that intends to keep running (FR-034).
	//
	// It is a moment rather than a flag because the difference between *stopping* and *stopping
	// for the last twenty minutes* is the difference between waiting and investigating, and a
	// boolean cannot say which one an operator is looking at.
	LeavingAt time.Time `json:"leaving_at,omitempty"`
}

// Leaving reports whether the daemon that wrote this state is on its way out.
func (s RunState) Leaving() bool { return !s.LeavingAt.IsZero() }

// RecordRenewal writes what one renewal check came to (FR-021 of spec 004).
//
// A failure is kept as its reason and leaves the expiry already known in place: the old token
// is still the one in use, and still good until then. A 401 also marks the token rejected; only
// a beat that gets through clears that, because only the beat is made often enough to say so
// promptly.
func (s *RunState) RecordRenewal(renewal Renewal, err error) {
	if !renewal.ExpiresAt.IsZero() {
		expires := renewal.ExpiresAt
		s.TokenExpiresAt = &expires
	}
	if err != nil {
		s.TokenRenewError = err.Error()
		if errors.Is(err, ErrTokenRejected) {
			s.TokenRejected = true
		}
		return
	}
	s.TokenRenewError = ""
}

// ProcessAlive reports whether a process id is still running on this machine.
//
// Exported because the daemon that is starting up has to ask it about the daemon that is
// stopping, and that question is asked from the supervisor rather than from here.
func ProcessAlive(pid int) bool { return processAlive(pid) }

// LogPath is where a daemon started in the background writes everything it says (FR-008m) —
// beside the config file, like the state file, so one directory holds a machine's whole account
// of itself.
func LogPath(configPath string) string {
	return filepath.Join(filepath.Dir(configPath), logFile)
}

// StopRequestPath is the file `armarius-daemon stop` leaves for the running daemon (FR-008m). A
// file rather than a port: the daemon opens no port on this machine, and a file works the same
// on every platform it runs on.
func StopRequestPath(configPath string) string {
	return filepath.Join(filepath.Dir(configPath), stopRequestFile)
}

// StatePath is where the state file sits for a given config file — beside it, never inside it.
// The config file is shared with the operator's own settings and is theirs to edit; this one
// is machine-written and churns every beat.
func StatePath(configPath string) string {
	return filepath.Join(filepath.Dir(configPath), stateFile)
}

// SaveState writes the state file, replacing whatever was there.
//
// Replaced by rename rather than written in place: the desktop app watches this file and reads
// it every time it changes (research R7 of spec 004), and a reader landing between a truncate
// and a write would see half a file.
func SaveState(path string, state RunState) error {
	encoded, err := json.MarshalIndent(state, "", "  ")
	if err != nil {
		return fmt.Errorf("encoding %s: %w", path, err)
	}
	return writeFileAtomic(path, encoded)
}

// RemoveState clears the state file on the way out.
//
// A file still present with a process that is gone therefore means something specific: the
// daemon did not shut down in an orderly way. `status` says so rather than only reporting the
// process as absent, because the two have different causes and different fixes.
func RemoveState(path string) { _ = os.Remove(path) }

// LoadState reads the state file. A missing one is not an error: it means no daemon has run on
// this machine since the last clean stop.
func LoadState(path string) (RunState, bool, error) {
	raw, err := os.ReadFile(path) //nolint:gosec // written by this program, beside the operator's own config
	if errors.Is(err, os.ErrNotExist) {
		return RunState{}, false, nil
	}
	if err != nil {
		return RunState{}, false, fmt.Errorf("reading %s: %w", path, err)
	}
	var state RunState
	if err := json.Unmarshal(raw, &state); err != nil {
		return RunState{}, false, fmt.Errorf("%s is not readable as JSON: %w", path, err)
	}
	return state, true, nil
}

// FoundCLI is one agent CLI as this machine sees it right now.
type FoundCLI struct {
	Kind    string `json:"kind"`
	Version string `json:"version"`
	Path    string `json:"path"`
	// Unusable is a code when the binary is here and will not run, and empty otherwise.
	Unusable string `json:"unusable,omitempty"`
	Detail   string `json:"detail,omitempty"`
	// Problem is the same code under the name contracts/daemon-cli.md of spec 004 gives it,
	// and always present: empty is a CLI that runs.
	Problem string `json:"problem"`
}

// Status is the whole answer, in the shape `-json` prints it.
//
// It carries the fields of contracts/daemon-cli.md of spec 004 (`running`, `pid`, `version`,
// `running_runs`, `symlink_capable`, `token_*`) as well as the older names (`daemon_running`,
// `daemon_pid`) that scripts/install.sh already reads, so neither reader breaks.
type Status struct {
	ConfigPath string `json:"config_path"`
	Linked     bool   `json:"linked"`
	Server     string `json:"server,omitempty"`
	MachineID  string `json:"machine_id,omitempty"`

	// Running and PID are DaemonRunning and DaemonPID under the contract's names.
	Running bool `json:"running"`
	PID     int  `json:"pid,omitempty"`
	// Version is the release of the running daemon, as it wrote it into the state file.
	Version string `json:"version,omitempty"`

	DaemonRunning bool `json:"daemon_running"`
	// LogPath is where the daemon's log is, when there is one to read (FR-008m).
	LogPath   string `json:"log_path,omitempty"`
	DaemonPID int    `json:"daemon_pid,omitempty"`

	RunningRuns    int  `json:"running_runs"`
	SymlinkCapable bool `json:"symlink_capable"`
	// TokenExpiresAt is from the state file when a daemon wrote one, and from the config file
	// otherwise: the expiry outlives the daemon.
	TokenExpiresAt  *time.Time `json:"token_expires_at,omitempty"`
	TokenRenewError string     `json:"token_renew_error"`
	TokenRejected   bool       `json:"token_rejected"`
	// The two timestamps are pointers so that "never" is an absent field rather than the year
	// one. `omitzero` would say the same thing in fewer characters, but it arrived in Go 1.24
	// and this module builds from 1.23 — a tag the toolchain does not know is ignored in
	// silence, which is the worst of both.
	StartedAt *time.Time `json:"started_at,omitempty"`
	// StoppedUncleanly is true when a state file was left behind by a process that is gone.
	StoppedUncleanly bool `json:"stopped_uncleanly"`
	// DaemonLeaving is true while the daemon is winding down: it has stopped asking for work
	// and is finishing what it already holds (FR-034). Worth its own answer because a daemon
	// that has been *stopping* for twenty minutes and one that is running normally look the
	// same from every other line of this report.
	DaemonLeaving bool       `json:"daemon_leaving"`
	LeavingAt     *time.Time `json:"leaving_at,omitempty"`
	LastBeatOKAt  *time.Time `json:"last_beat_ok_at,omitempty"`
	LastBeatError string     `json:"last_beat_error,omitempty"`
	// Relinked is a running daemon on a different link from the one the config file now holds:
	// `login` replaced it after the daemon started (FR-001e). The beat lines above are about the
	// link it runs on, which is the Running* one, not the one printed at the top.
	Relinked         bool   `json:"relinked"`
	RunningServer    string `json:"running_server,omitempty"`
	RunningMachineID string `json:"running_machine_id,omitempty"`

	CLIs       []FoundCLI            `json:"clis"`
	Workplaces []RegisteredWorkplace `json:"workplaces"`
}

// StatusOptions hands in the edges, so a test can describe a machine it does not have.
type StatusOptions struct {
	ConfigPath string
	// Discovery is passed straight to the sweep; the zero value asks this machine's real PATH.
	Discovery discovery.Options
	// Alive reports whether a process id is still running here. Defaults to the real check.
	Alive func(pid int) bool
	// Now defaults to time.Now.
	Now func() time.Time
}

// Report assembles the answer. It never fails on a machine that is simply not set up: "no
// token here" and "no daemon running" are answers to the question, not errors.
func Report(ctx context.Context, opts StatusOptions) (Status, error) {
	if opts.Alive == nil {
		opts.Alive = processAlive
	}
	if opts.Now == nil {
		opts.Now = time.Now
	}

	status := Status{ConfigPath: opts.ConfigPath}
	if creds, err := LoadCredentials(opts.ConfigPath); err == nil {
		status.Linked = true
		status.Server = creds.Server
		status.MachineID = creds.MachineID
		status.TokenExpiresAt = whenSet(creds.TokenExpiresAt)
	}

	state, present, err := LoadState(StatePath(opts.ConfigPath))
	if err != nil {
		// A state file that cannot be read is a real fault, unlike one that is not there.
		return Status{}, err
	}
	if present {
		status.DaemonPID = state.PID
		status.StartedAt = whenSet(state.StartedAt)
		status.LastBeatOKAt = whenSet(state.LastBeatOKAt)
		status.LastBeatError = state.LastBeatError
		status.Workplaces = state.Workplaces
		status.DaemonRunning = opts.Alive(state.PID)
		status.StoppedUncleanly = !status.DaemonRunning
		status.DaemonLeaving = state.Leaving()
		status.LeavingAt = whenSet(state.LeavingAt)
		status.Running = status.DaemonRunning
		status.PID = state.PID
		status.Version = state.Version
		status.RunningRuns = state.RunningRuns
		status.SymlinkCapable = state.SymlinkCapable
		status.TokenRenewError = state.TokenRenewError
		status.TokenRejected = state.TokenRejected
		if state.TokenExpiresAt != nil {
			status.TokenExpiresAt = whenSet(*state.TokenExpiresAt)
		}
		// Only a daemon that said which link it runs on can be told apart from the file. One that
		// did not — `v0.2.0` and earlier — is taken at its word rather than guessed about.
		if status.DaemonRunning && status.Linked && state.MachineID != "" &&
			(state.MachineID != status.MachineID || state.Server != status.Server) {
			status.Relinked = true
			status.RunningServer = state.Server
			status.RunningMachineID = state.MachineID
		}
	}
	if status.Workplaces == nil {
		status.Workplaces = []RegisteredWorkplace{}
	}

	swept := discovery.Discover(ctx, opts.Discovery)
	status.CLIs = make([]FoundCLI, 0, len(swept.Found)+len(swept.Skipped))
	for _, found := range swept.Found {
		status.CLIs = append(status.CLIs, FoundCLI{
			Kind:    string(found.Kind),
			Version: found.Version,
			Path:    found.Path,
		})
	}
	for _, broken := range swept.Skipped {
		detail := ""
		if broken.Err != nil {
			detail = broken.Err.Error()
		}
		status.CLIs = append(status.CLIs, FoundCLI{
			Kind:     string(broken.Kind),
			Path:     broken.Path,
			Unusable: broken.Reason,
			Detail:   detail,
			Problem:  broken.Reason,
		})
	}
	if _, err := os.Stat(LogPath(opts.ConfigPath)); err == nil {
		status.LogPath = LogPath(opts.ConfigPath)
	}
	return status, nil
}

// WriteJSON prints the machine-readable half of FR-005a.
func (s Status) WriteJSON(w io.Writer) error {
	encoder := json.NewEncoder(w)
	encoder.SetIndent("", "  ")
	return encoder.Encode(s)
}

// WriteText prints the half a person reads.
func (s Status) WriteText(w io.Writer, now time.Time) {
	if !s.Linked {
		say(w, "Machine:    not linked — run `armarius-daemon login -server <url>` first\n")
		say(w, "Config:     %s\n", s.ConfigPath)
	} else {
		// No workspace line: a machine serves every workspace its owner brought it into, and the
		// workplaces below are listed under each one (spec 004).
		say(w, "Machine:    %s\n", s.MachineID)
		say(w, "Server:     %s\n", s.Server)
	}

	switch {
	case s.DaemonRunning && s.DaemonLeaving:
		// Not a fault, and said plainly so nobody restarts it on top of itself. This machine
		// is not taking new work and is waiting on the runs it already took (FR-034).
		say(w, "Daemon:     stopping (pid %d, finishing its runs since %s)\n",
			s.DaemonPID, stamp(s.LeavingAt))
	case s.DaemonRunning:
		say(w, "Daemon:     running (pid %d, up since %s)\n", s.DaemonPID, stamp(s.StartedAt))
	case s.StoppedUncleanly && s.DaemonLeaving:
		// It was doing the right thing and was destroyed anyway, which on a service-managed
		// machine usually means the stop timeout is shorter than the runs on this box.
		say(w, "Daemon:     not running — a daemon was killed at %s while it was still stopping\n",
			stamp(s.LeavingAt))
	case s.StoppedUncleanly:
		say(w, "Daemon:     not running — a daemon started %s did not shut down cleanly\n", stamp(s.StartedAt))
	default:
		say(w, "Daemon:     not running\n")
	}
	if s.Relinked {
		say(w, "            on another link: machine %s (%s).\n", s.RunningMachineID, s.RunningServer)
		say(w, "            The link above takes effect once it restarts: `armarius-daemon stop`, then `armarius-daemon start`.\n")
	}
	if s.LogPath != "" {
		say(w, "Log:        %s\n", s.LogPath)
	}
	beatOf := ""
	if s.Relinked {
		beatOf = " (on the link it runs on)"
	}
	switch {
	case s.LastBeatError != "":
		// The case the whole command exists for: the process is up and nothing it says is
		// reaching the server.
		say(w, "Last beat:  failing%s — %s\n", beatOf, s.LastBeatError)
	case s.LastBeatOKAt != nil:
		say(w, "Last beat:  %s ago%s\n", now.Sub(*s.LastBeatOKAt).Round(time.Second), beatOf)
	}
	switch {
	case s.TokenRejected:
		say(w, "Token:      refused by the server — link this machine again with `armarius-daemon login`\n")
	case s.TokenRenewError != "":
		say(w, "Token:      renewal failing — %s (the current token is kept; expires %s)\n",
			s.TokenRenewError, stamp(s.TokenExpiresAt))
	case s.TokenExpiresAt != nil:
		say(w, "Token:      expires %s\n", stamp(s.TokenExpiresAt))
	}

	say(w, "\nAgent CLIs on this machine now:\n")
	if len(s.CLIs) == 0 {
		say(w, "  (none found on PATH)\n")
	}
	table := tabwriter.NewWriter(w, 2, 4, 2, ' ', 0)
	for _, cli := range s.CLIs {
		if cli.Unusable != "" {
			say(table, "  %s\t\t%s\t%s: %s\n", cli.Kind, cli.Path, cli.Unusable, cli.Detail)
			continue
		}
		say(table, "  %s\t%s\t%s\t\n", cli.Kind, cli.Version, cli.Path)
	}
	_ = table.Flush()

	say(w, "\nWorkplaces, as the server last answered:\n")
	if len(s.Workplaces) == 0 {
		say(w, "  (none registered — no daemon has run here yet)\n")
		return
	}
	// One heading per workspace, in the order the server listed them, each workplace under the
	// workspace it is in.
	var order []string
	byWorkspace := map[string][]RegisteredWorkplace{}
	for _, workplace := range s.Workplaces {
		if _, seen := byWorkspace[workplace.WorkspaceID]; !seen {
			order = append(order, workplace.WorkspaceID)
		}
		byWorkspace[workplace.WorkspaceID] = append(byWorkspace[workplace.WorkspaceID], workplace)
	}
	for _, workspace := range order {
		if workspace == "" {
			// A server older than spec 004 does not say.
			say(w, "  Workspace not given by the server:\n")
		} else {
			say(w, "  Workspace %s:\n", workspace)
		}
		registered := tabwriter.NewWriter(w, 2, 4, 2, ' ', 0)
		for _, workplace := range byWorkspace[workspace] {
			state := "ready"
			if !workplace.Ready {
				state = "not ready (" + workplace.NotReadyReason + ")"
			}
			say(registered, "    %s\t%s\t%s\n", workplace.CLIKind, state, workplace.MachineName)
		}
		_ = registered.Flush()
	}
}

// whenSet turns a timestamp nobody has written yet into an absent one.
func whenSet(at time.Time) *time.Time {
	if at.IsZero() {
		return nil
	}
	return &at
}

// stamp renders a timestamp for a person, saying so plainly when there is none.
func stamp(at *time.Time) string {
	if at == nil {
		return "at an unknown time"
	}
	return at.Format(time.RFC3339)
}
