// Package client holds the calls this machine makes up to the Armarius server.
//
// Every one of them is outbound. The server never opens a connection to this machine, which is
// what lets a laptop behind a closed lid or a workstation behind a company firewall run agents
// with no inbound port at all.
package client

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// Credentials are what `login` leaves behind for `start` to pick up.
//
// They share a file with the operator's tuning knobs (internal/config), which is why they are
// written by merging into whatever that file already holds rather than by overwriting it. Both
// halves ignore fields they do not recognise, so neither has to know about the other.
//
// There is no workspace among them. A machine belongs to the person who linked it and serves
// every workspace they bring it into (spec 004, data-model §2), so a `workspace_id` an older
// version wrote into the file is ignored on read and dropped on the next write.
type Credentials struct {
	Server    string `json:"server"`
	Token     string `json:"token"`
	MachineID string `json:"machine_id"`
	// TokenExpiresAt is when the server said the token runs out, as it last said it. Zero
	// means this machine has not been told yet — `login` is not — which is itself a reason to
	// ask (RenewTokenIfDue).
	TokenExpiresAt time.Time `json:"token_expires_at"`
}

// LoginOptions is everything Login needs from the outside world.
//
// The clock, the sleep and the HTTP client are handed in rather than reached for so that a test
// can run the whole wait-for-approval loop in microseconds. The loop is the part worth testing —
// it is the only place in the daemon that gives up on its own.
type LoginOptions struct {
	// Server is the base URL of the Armarius API, as the operator typed it.
	Server string
	// ConfigPath is the file the token is written to, at mode 0600.
	ConfigPath string
	// Platform, Version and Hostname are what this machine claims about itself. They are shown
	// on the approval screen so a person can recognise the machine they are admitting; the
	// server treats them as claims, never as identity.
	Platform string
	Version  string
	Hostname string

	HTTPClient *http.Client
	// Out receives the address, the code, and the progress a person watches while approving.
	Out io.Writer
	// OpenBrowser shows the approval page. Left nil, nothing is opened and the address is
	// printed instead — which is why this is not defaulted to the real opener the way the
	// clock and the HTTP client are: a package that reaches for the desktop unless told not
	// to reaches for it from every test that forgets to say so. Measured, not guessed: the
	// first run after this was wired launched `xdg-open` once per test that logs in. The one
	// caller that wants a browser is the `login` command, and it asks by name.
	//
	// Returning an error is not a failure of `login`: the address and the code are printed
	// either way, and a machine with no desktop is a normal place to link from.
	OpenBrowser func(ctx context.Context, url string) error
	// NoBrowser skips opening one even where there is one to open — for a person who wants
	// to approve from their phone, or from the desktop they are actually sitting at.
	NoBrowser bool
	// Sleep waits between polls. It must return the context's error if the wait is cut short,
	// so that Ctrl-C during a login is not mistaken for the code expiring.
	Sleep func(ctx context.Context, d time.Duration) error

	// Confirm asks the person running `login` a yes-or-no question and reports their answer. It
	// is asked only on a machine that is already linked, after being told what logging in again
	// replaces (FR-001e). Left nil, there is nobody to ask — a script, a pipe — and a login that
	// would replace a link is refused rather than carried out in silence.
	Confirm func(question string) (bool, error)
	// Yes is the person having agreed in advance (`-yes`): the link is replaced without asking.
	// They are still told what it replaces.
	Yes bool
	// Alive reports whether a process id is still running here, to tell a person that a daemon
	// is running on the link they are about to replace. Defaults to the real check.
	Alive func(pid int) bool
}

// ErrLoginDeclined is the person answering *no* to replacing this machine's link. Nothing was
// changed, and nothing went wrong: it is an answer, so the command exits cleanly on it.
var ErrLoginDeclined = errors.New("login declined; the current link was kept")

// linkStartResponse mirrors the answer to POST /daemon/link/start.
type linkStartResponse struct {
	Code      string `json:"code"`
	VerifyURL string `json:"verify_url"`
	ExpiresIn int    `json:"expires_in"`
	Interval  int    `json:"interval"`
}

// linkPollResponse mirrors the answer to POST /daemon/link/poll. The status field, not the HTTP
// code, is what the loop below branches on: they agree, and one of them is easier to read.
type linkPollResponse struct {
	Status    string `json:"status"`
	MachineID string `json:"machine_id"`
	Token     string `json:"token"`
	// The parts of a refusal, when the answer is one. A 429 carries how long this machine
	// should wait before asking again; the server words the reason for whoever reads it and
	// puts the number here separately, so this side reads the number rather than the sentence.
	Params struct {
		Seconds string `json:"seconds"`
	} `json:"params"`
}

// ErrLinkExpired reports that the code ran out, or was already used, before anyone approved it.
//
// It is a distinct error because the answer is different from every other failure here: nothing
// is wrong, the person simply took too long, and the fix is to run `login` again.
var ErrLinkExpired = errors.New("the link code expired before it was approved")

// Login links this machine to a workspace and writes the resulting token to disk.
//
// The usual path is one command: this program asks the server for a code, opens the approval
// page with the code already on its address, and the poll below picks the token up once a
// person says yes. The path that works on a machine with no browser at all (research §1) is
// the same one with the opening left out — the address and the code are printed either way, so
// a page can be opened on any other device.
//
// Nothing secret is ever typed by hand: the code is worthless without a signed-in person who
// approves a machine they recognise, and the token never leaves this function except into a
// file only its owner can read.
func Login(ctx context.Context, opts LoginOptions) (Credentials, error) {
	opts = opts.withDefaults()
	if strings.TrimSpace(opts.Server) == "" {
		return Credentials{}, errors.New("no server given")
	}
	if strings.TrimSpace(opts.ConfigPath) == "" {
		return Credentials{}, errors.New("no config path given")
	}

	// Read before anything is asked of the server. A machine that is already linked has to be
	// told what logging in again replaces and say yes to it (FR-001e); and a config file that
	// cannot be read would only fail at the very end otherwise — after a person had approved and
	// the server had made a machine for a token with nowhere to go.
	prior, linked, err := currentLink(opts.ConfigPath)
	if err != nil {
		return Credentials{}, err
	}
	running, isRunning := runningDaemon(opts)
	if linked {
		if err := confirmRelink(opts, prior, running, isRunning); err != nil {
			return Credentials{}, err
		}
	}

	started, err := startLink(ctx, opts)
	if err != nil {
		return Credentials{}, err
	}
	// The approval address is the server's answer, so it is input. Refused here, before it is
	// either opened or printed: an address that is not an http(s) page cannot be where a person
	// approves this machine, so there is nothing to carry on with. Printing it instead would be
	// this program telling somebody to go somewhere it just decided was not safe to go.
	if err := SafeToOpen(started.VerifyURL); err != nil {
		return Credentials{}, fmt.Errorf("the server gave an approval address that cannot be used: %w", err)
	}

	announce(opts, started)

	interval := time.Duration(started.Interval) * time.Second
	if interval <= 0 {
		// The server is meant to set the pace. If its answer is missing or nonsensical, fall
		// back to something slow rather than spinning: an unattended login that polls in a
		// tight loop is a denial of service aimed at the person who ran it.
		interval = 5 * time.Second
	}

	creds, err := awaitApproval(ctx, opts, started.Code, interval)
	if err != nil {
		return Credentials{}, err
	}
	if err := SaveCredentials(opts.ConfigPath, creds); err != nil {
		return Credentials{}, err
	}
	say(opts.Out, "\nLinked. This machine's token is in %s.\n", opts.ConfigPath)
	// The last thing this command does is name the next one. `login` trades a code for
	// credentials and exits; nothing on this machine is running yet, and every agent placed on
	// it reads as offline until `start` is up. A person who stops here has done everything the
	// screen asked and still has a machine that takes no work, with nothing anywhere saying
	// why — which is exactly what was reported on 2026-09-07.
	//
	// With a daemon already running, `start` alone is refused (FR-034a) and the running one
	// keeps the link that was just replaced — reported on 2026-10-12 as a machine that never
	// showed up. So the instruction is the restart.
	if isRunning {
		say(opts.Out, "The daemon running here (process %d) is still on the previous link. "+
			"Restart it so it uses this one: `armarius-daemon stop`, then `armarius-daemon start`.\n", running.PID)
	} else {
		say(opts.Out, "Now run `armarius-daemon start` and leave it running — that is what takes work.\n")
	}
	return creds, nil
}

// currentLink reads the link this machine already has, if it has one. A file that holds only the
// operator's settings, with no token yet, is not a link: there is nothing in it to replace.
func currentLink(path string) (Credentials, bool, error) {
	raw, err := os.ReadFile(path) //nolint:gosec // the operator's own config file
	if errors.Is(err, os.ErrNotExist) {
		return Credentials{}, false, nil
	}
	if err != nil {
		return Credentials{}, false, fmt.Errorf("reading %s: %w", path, err)
	}
	var creds Credentials
	if err := json.Unmarshal(raw, &creds); err != nil {
		return Credentials{}, false, fmt.Errorf("%s is not readable as JSON; move it aside and log in again: %w", path, err)
	}
	return creds, creds.Server != "" && creds.Token != "", nil
}

// runningDaemon is the daemon running beside this config file, if there is one. A state file
// that cannot be read is no reason to stop a login, so it reads as no daemon at all.
func runningDaemon(opts LoginOptions) (RunState, bool) {
	state, present, err := LoadState(StatePath(opts.ConfigPath))
	if err != nil || !present {
		return RunState{}, false
	}
	return state, opts.Alive(state.PID)
}

// confirmRelink tells the person what logging in again replaces, then asks (FR-001e).
//
// Told first, asked second: a question put before its consequences is a question about nothing
// in particular. They are told even when they agreed in advance with `-yes`, because agreeing
// to replace a link is not the same as knowing which one went.
func confirmRelink(opts LoginOptions, prior Credentials, running RunState, isRunning bool) error {
	machine := prior.MachineID
	for _, workplace := range running.Workplaces {
		if workplace.MachineName != "" {
			machine += " (" + workplace.MachineName + ")"
			break
		}
	}
	say(opts.Out, "This machine is already linked:\n")
	say(opts.Out, "  Server:     %s\n", prior.Server)
	say(opts.Out, "  Machine:    %s\n", machine)
	say(opts.Out, "Logging in again replaces that link in %s. The machine stays in its workspaces until "+
		"someone removes it on the Machines screen, and the agents placed on it go offline once a "+
		"daemon runs on the new link.\n", opts.ConfigPath)
	if isRunning {
		say(opts.Out, "A daemon is running here (process %d). It keeps using the current link until it is restarted.\n",
			running.PID)
	}

	if opts.Yes {
		return nil
	}
	if opts.Confirm == nil {
		return fmt.Errorf("this machine is already linked as machine %s on %s and there is nobody here to "+
			"confirm replacing that link, so nothing was changed; run login in a terminal to be asked, or "+
			"pass -yes to replace it without asking", prior.MachineID, prior.Server)
	}
	agreed, err := opts.Confirm("Replace the current link?")
	if err != nil {
		return fmt.Errorf("asking whether to replace the current link: %w", err)
	}
	if !agreed {
		say(opts.Out, "Nothing was changed.\n")
		return ErrLoginDeclined
	}
	return nil
}

// announce tells the person what is happening, and opens the page for them if it can.
//
// The address is printed whether or not a browser opened. Three reasons, all of them ordinary:
// the page may have opened on a desktop they are not looking at, they may want to approve from
// a phone, and the opener may have reported success while doing nothing useful. The code is
// printed alongside it for the same reason — it is what makes an address typed on another
// device work.
func announce(opts LoginOptions, started linkStartResponse) {
	opened := false
	if !opts.NoBrowser && opts.OpenBrowser != nil {
		// The context is deliberately not the login context: opening a page is done the
		// moment it is handed over, and tying the browser's lifetime to this command would
		// close it the instant login returns.
		if err := opts.OpenBrowser(context.Background(), started.VerifyURL); err == nil {
			opened = true
		}
	}
	if opened {
		say(opts.Out, "Opening %s\n", started.VerifyURL)
		say(opts.Out, "Approve this machine there. If the page did not open, the code is:\n\n\t%s\n\n", started.Code)
	} else {
		say(opts.Out, "Open %s\n", started.VerifyURL)
		say(opts.Out, "It carries the code already. If you have to type it in by hand:\n\n\t%s\n\n", started.Code)
	}
	say(opts.Out, "Waiting for approval (the code is good for %s)...\n", time.Duration(started.ExpiresIn)*time.Second)
}

// maxPollFailures is how many polls in a row may fail before login gives up.
//
// A failure is not the same as a refusal: a server being restarted, or a laptop lid closing
// on a wifi connection, is a normal thing to live through during the minute or two a person
// takes to walk to a browser. What must not happen is looping forever against a server that
// is simply gone — the code's own ten-minute expiry cannot end that loop, because a server
// that answers nothing never answers 410 either.
const maxPollFailures = 5

// awaitApproval polls until a person approves, the code dies, or the context is cancelled.
//
// There is no *attempt* limit here on purpose. The server already put one on the code — ten
// minutes, expressed as an expiry it enforces — and a second limit living on this side could
// only ever disagree with it. The limit that does live here counts consecutive failures,
// which is a different thing and is the one the server cannot bound.
func awaitApproval(
	ctx context.Context, opts LoginOptions, code string, interval time.Duration,
) (Credentials, error) {
	failures := 0
	for {
		// The wait comes first. Nobody has approved a code in the moment between printing it
		// and asking about it, so an immediate poll can only ever answer *pending*.
		if err := opts.Sleep(ctx, interval); err != nil {
			return Credentials{}, err
		}
		polled, status, err := pollLink(ctx, opts, code)
		if err != nil {
			failures++
			if failures >= maxPollFailures {
				return Credentials{}, fmt.Errorf("gave up after %d failed attempts to ask: %w", failures, err)
			}
			say(opts.Out, "?")
			continue
		}
		failures = 0
		switch {
		case status == http.StatusTooManyRequests:
			// A refusal, not a failure, and the distinction is the whole of this branch. The
			// server is saying *ask less often*, which is an answer; counting it as a failed
			// attempt would abandon a link that is still perfectly alive after five of them.
			// The wait is the server's to set, and never shorter than the pace it already
			// handed over.
			if err := opts.Sleep(ctx, waitAsked(polled, interval)); err != nil {
				return Credentials{}, err
			}
			say(opts.Out, ",")
			continue
		case status == http.StatusGone || polled.Status == "expired":
			return Credentials{}, ErrLinkExpired
		case polled.Status == "approved" && polled.Token != "":
			return Credentials{
				Server:    strings.TrimRight(opts.Server, "/"),
				Token:     polled.Token,
				MachineID: polled.MachineID,
			}, nil
		}
		say(opts.Out, ".")
	}
}

func startLink(ctx context.Context, opts LoginOptions) (linkStartResponse, error) {
	body := map[string]string{
		"platform":       opts.Platform,
		"daemon_version": opts.Version,
		"hostname":       opts.Hostname,
	}
	var out linkStartResponse
	if _, err := opts.post(ctx, "/daemon/link/start", body, &out); err != nil {
		return linkStartResponse{}, err
	}
	if out.Code == "" {
		return linkStartResponse{}, errors.New("the server did not return a link code")
	}
	return out, nil
}

// waitAsked reads how long the server said to wait, floored at the pace it already handed over.
//
// Floored rather than trusted outright: a number this side cannot read — absent, malformed, or
// smaller than the interval — must not turn into a tighter loop against a door that has just
// said it is being asked too often.
func waitAsked(polled linkPollResponse, interval time.Duration) time.Duration {
	seconds, err := strconv.Atoi(strings.TrimSpace(polled.Params.Seconds))
	if err != nil || seconds <= 0 {
		return interval
	}
	asked := time.Duration(seconds) * time.Second
	if asked < interval {
		return interval
	}
	return asked
}

// pollLink returns the decoded answer and its HTTP status. 410 and 429 are real answers rather
// than failures — the code is dead, or this machine is asking too often — so both travel back as
// statuses instead of being turned into errors here.
func pollLink(ctx context.Context, opts LoginOptions, code string) (linkPollResponse, int, error) {
	var out linkPollResponse
	status, err := opts.post(ctx, "/daemon/link/poll", map[string]string{"code": code}, &out)
	if err != nil && status != http.StatusGone && status != http.StatusTooManyRequests {
		return linkPollResponse{}, status, err
	}
	return out, status, nil
}

// post sends one JSON request to the server this machine is trying to link to. No token: at
// this point in the flow there is none to send.
func (o LoginOptions) post(ctx context.Context, path string, body, into any) (int, error) {
	return sendJSON(ctx, o.HTTPClient, http.MethodPost, endpoint(o.Server, path), "", body, into)
}

// SaveCredentials writes the token into the machine's config file without disturbing anything
// else in it.
//
// Mode 0600 on both the file and the directory: this file holds a secret that speaks for the
// whole machine — every workplace on it and every agent behind those — so it must not be
// readable by other accounts on a shared box (FR-014c). An existing file's permissions are
// tightened rather than trusted, because a file left world-readable by an earlier version, or
// by an operator's editor, is exactly the case this guards against.
//
// Exactly three fields are written. The expiry remembered for an older token is dropped with it
// — the new one's is not known until the server is asked — and so is a workspace an older
// version wrote, because a machine no longer belongs to one.
func SaveCredentials(path string, creds Credentials) error {
	return updateConfig(path, func(merged map[string]any) {
		merged["server"] = creds.Server
		merged["token"] = creds.Token
		merged["machine_id"] = creds.MachineID
		delete(merged, "workspace_id")
		delete(merged, "token_expires_at")
	})
}

// updateConfig rewrites the machine's config file through `change`, keeping every field it does
// not touch. The file is shared with the operator's tuning knobs (internal/config) and, in the
// desktop app, with the app's own settings, so nothing here may assume it owns the whole file.
func updateConfig(path string, change func(map[string]any)) error {
	merged := map[string]any{}
	existing, err := os.ReadFile(path) //nolint:gosec // the operator's own config file
	switch {
	case err == nil:
		if unmarshalErr := json.Unmarshal(existing, &merged); unmarshalErr != nil {
			return fmt.Errorf("%s is not readable as JSON; move it aside and log in again: %w", path, unmarshalErr)
		}
	case errors.Is(err, os.ErrNotExist):
		// First login on this machine. Nothing to preserve.
	default:
		return fmt.Errorf("reading %s: %w", path, err)
	}

	change(merged)

	encoded, err := json.MarshalIndent(merged, "", "  ")
	if err != nil {
		return fmt.Errorf("encoding %s: %w", path, err)
	}
	return writeFileAtomic(path, encoded)
}

// writeFileAtomic replaces a file this program owns in one step: written beside it under a
// temporary name, then renamed over it. A reader — `start` loading its token, the desktop app
// watching state.json — sees the old file or the new one and never half of either, and a power
// cut in the middle leaves the old one whole. That matters most for the token: a renewal that
// tore the only copy of it would take the machine off the network for good.
//
// The file ends up 0600 and its directory 0700, whatever was there before (FR-014c): the
// rename brings the temporary file's mode with it.
func writeFileAtomic(path string, content []byte) error {
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return fmt.Errorf("creating %s: %w", dir, err)
	}
	temp, err := os.CreateTemp(dir, "."+filepath.Base(path)+".*.tmp")
	if err != nil {
		return fmt.Errorf("writing %s: %w", path, err)
	}
	tempPath := temp.Name()
	// Removed on every way out except the one that renamed it into place.
	defer func() { _ = os.Remove(tempPath) }()

	if err := temp.Chmod(0o600); err != nil {
		_ = temp.Close()
		return fmt.Errorf("restricting %s to its owner: %w", path, err)
	}
	if _, err := temp.Write(content); err != nil {
		_ = temp.Close()
		return fmt.Errorf("writing %s: %w", path, err)
	}
	if err := temp.Sync(); err != nil {
		_ = temp.Close()
		return fmt.Errorf("writing %s: %w", path, err)
	}
	if err := temp.Close(); err != nil {
		return fmt.Errorf("writing %s: %w", path, err)
	}
	if err := os.Rename(tempPath, path); err != nil {
		return fmt.Errorf("replacing %s: %w", path, err)
	}
	return nil
}

// ── keeping the machine token alive (FR-021 of spec 004) ──────────────────────────────────────

// RenewWithin is how close to its expiry a token has to be before this machine asks for it to
// be renewed. It is the window the server renews in: asking earlier is answered *not yet*.
const RenewWithin = 14 * 24 * time.Hour

// RenewOptions is what a renewal needs from the outside world.
type RenewOptions struct {
	// ConfigPath is the file holding the token. Read on every check rather than once, so a
	// renewal always concerns the token the next `start` would run on.
	ConfigPath string
	HTTPClient *http.Client
	// Now defaults to time.Now.
	Now func() time.Time
}

// Renewal is what one check came to.
type Renewal struct {
	// Asked is whether the server was asked at all. A token with more than RenewWithin left,
	// by what this machine last heard, is not asked about.
	Asked bool
	// Renewed is the server's answer: true when it moved the expiry. *Not yet* is false, and
	// is not an error.
	Renewed bool
	// ExpiresAt is when the token runs out as far as this machine knows after the check. Zero
	// when that is still not known.
	ExpiresAt time.Time
}

// renewResponse mirrors the answer to POST /daemon/token/renew (spec 002, daemon-api.md;
// `RenewOut` on the server). There is no token in it: renewal keeps the same secret and only
// moves its expiry, so the token a running daemon holds stays good across a renewal and nothing
// has to be swapped under it. What is written back is the new expiry.
type renewResponse struct {
	Renewed   bool   `json:"renewed"`
	ExpiresAt string `json:"expires_at"`
}

// RenewTokenIfDue renews this machine's token when it is due (FR-021 of spec 004).
//
// Due means fewer than RenewWithin left, or no expiry known yet: a token whose expiry this
// machine has never been told is asked about, and the answer — renewed or *not yet* — is how it
// learns one. What the server answered is written back into the config file, atomically and
// beside the token, so the next check and the next `start` know it too.
//
// A failure changes nothing on disk: the old token is the only working copy, and it stays good
// until the expiry already recorded. A 401 comes back as ErrTokenRejected.
func RenewTokenIfDue(ctx context.Context, opts RenewOptions) (Renewal, error) {
	if opts.HTTPClient == nil {
		opts.HTTPClient = &http.Client{Timeout: 30 * time.Second}
	}
	if opts.Now == nil {
		opts.Now = time.Now
	}
	creds, err := LoadCredentials(opts.ConfigPath)
	if err != nil {
		return Renewal{}, err
	}
	known := Renewal{ExpiresAt: creds.TokenExpiresAt}
	if !creds.TokenExpiresAt.IsZero() && creds.TokenExpiresAt.Sub(opts.Now()) > RenewWithin {
		return known, nil
	}

	known.Asked = true
	var answer renewResponse
	status, err := sendJSON(
		ctx, opts.HTTPClient, http.MethodPost,
		endpoint(creds.Server, "/daemon/token/renew"), creds.Token, map[string]any{}, &answer,
	)
	if err != nil {
		return known, rejectedOr(status, fmt.Errorf("renewing this machine's token: %w", err))
	}
	expires, err := parseServerTime(answer.ExpiresAt)
	if err != nil {
		return known, fmt.Errorf("renewing this machine's token: the server gave an expiry this machine cannot read: %w", err)
	}

	renewal := Renewal{Asked: true, Renewed: answer.Renewed, ExpiresAt: expires}
	if renewal.ExpiresAt.IsZero() {
		renewal.ExpiresAt = creds.TokenExpiresAt
	}
	if renewal.ExpiresAt.Equal(creds.TokenExpiresAt) {
		// Nothing new to remember: the file stays exactly as it is.
		return renewal, nil
	}
	err = updateConfig(opts.ConfigPath, func(merged map[string]any) {
		merged["token_expires_at"] = renewal.ExpiresAt.UTC().Format(time.RFC3339Nano)
	})
	if err != nil {
		return known, fmt.Errorf("recording this machine's renewed token: %w", err)
	}
	return renewal, nil
}

// parseServerTime reads a timestamp as the server writes it — Python's isoformat, which carries
// an offset. An empty one is not an error: it is the server not saying.
func parseServerTime(raw string) (time.Time, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return time.Time{}, nil
	}
	return time.Parse(time.RFC3339Nano, raw)
}

// withDefaults fills in the edges a caller did not care to supply.
func (o LoginOptions) withDefaults() LoginOptions {
	if o.HTTPClient == nil {
		// A timeout well under the code's ten-minute life: a call that hangs must fail while
		// the code is still good, so the operator sees an error rather than an expiry.
		o.HTTPClient = &http.Client{Timeout: 30 * time.Second}
	}
	if o.Out == nil {
		o.Out = io.Discard
	}
	if o.Sleep == nil {
		o.Sleep = sleep
	}
	if o.Alive == nil {
		o.Alive = processAlive
	}
	if o.Hostname == "" {
		if name, err := os.Hostname(); err == nil {
			o.Hostname = name
		}
	}
	return o
}

// say writes progress a person is meant to read. A failed write to a terminal, or to a pipe that
// has already been closed, leaves nothing worth reporting — there is no second stream to report
// it on — so the error is dropped here, once and on purpose, rather than at every call site.
func say(w io.Writer, format string, args ...any) {
	_, _ = fmt.Fprintf(w, format, args...)
}

// sleep waits, and reports a cancelled context as the error it is.
func sleep(ctx context.Context, d time.Duration) error {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
	}
}
