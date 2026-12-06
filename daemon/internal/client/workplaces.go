package client

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"time"

	"github.com/gnust-company/armarius-daemon/internal/discovery"
)

// Session is an authenticated connection to the server, held for as long as `start` runs.
//
// It carries the machine token and nothing else: the token speaks for this whole machine and
// is never handed to an agent, which gets a run token minted for one run instead (FR-014c).
type Session struct {
	// Server is the base URL of the Armarius API, as the operator typed it into `login`.
	Server string
	// Token is this machine's own credential.
	Token string
	// HTTPClient defaults to one with a timeout short enough that a stuck call cannot outlast
	// the beat that follows it.
	HTTPClient *http.Client
}

// WorkplaceReport is one agent CLI as this machine found it.
type WorkplaceReport struct {
	CLIKind        string                 `json:"cli_kind"`
	CLIVersion     string                 `json:"cli_version"`
	ProtocolFamily string                 `json:"protocol_family"`
	Capabilities   discovery.Capabilities `json:"capabilities"`
	// SignedIn is what the CLI answered when asked whether anybody is signed in to it. Left
	// out when it could not be asked: no answer is not *no* (FR-007r).
	SignedIn *bool `json:"signed_in,omitempty"`
}

// WorkplacesRequest is the machine's whole list, sent every time rather than as a difference.
//
// Sending everything is what makes a CLI that *left* visible at all: there is no message for
// "gemini is gone", only a list that stops mentioning it (FR-033).
type WorkplacesRequest struct {
	Workplaces []WorkplaceReport `json:"workplaces"`
	// SymlinkCapable is what the link probe established by making a link, not a guess from
	// which operating system this is (research §5).
	SymlinkCapable bool `json:"symlink_capable"`
	// Stopping says this is the last thing this daemon will send: the empty list beside it
	// means *these workplaces are closed*, not *these CLIs were uninstalled* (FR-005).
	//
	// Without it, handing the workplaces back on the way out would tell every operator to go
	// and reinstall a CLI that never moved — the only reason the server has for a workplace
	// that stopped being reported. Same list, same door, one word of difference in what the
	// person reading the screen is sent to do.
	Stopping bool `json:"stopping,omitempty"`
}

// Deregister hands every workplace on this machine back, because the daemon is stopping
// (FR-005).
//
// The list is empty and that is the whole message: this door takes a machine's complete
// inventory every time, so a report that mentions nothing closes everything.
func (s Session) Deregister(ctx context.Context) error {
	_, err := s.SyncWorkplaces(ctx, WorkplacesRequest{Stopping: true})
	return err
}

// RegisteredWorkplace is one workplace as the server now holds it.
//
// One machine serves every workspace its owner brought it into, and the server answers with a
// workplace per CLI per workspace (spec 004). Each carries the workspace it is in; everything
// this daemon does with them is keyed by ID, so two with the same CLI kind are no trouble.
type RegisteredWorkplace struct {
	ID string `json:"id"`
	// WorkspaceID is empty from a server older than spec 004, which does not send it.
	WorkspaceID    string `json:"workspace_id"`
	CLIKind        string `json:"cli_kind"`
	Ready          bool   `json:"ready"`
	NotReadyReason string `json:"not_ready_reason"`
	MachineName    string `json:"machine_name"`
}

// WorkplacesResponse is what came back.
type WorkplacesResponse struct {
	Workplaces []RegisteredWorkplace `json:"workplaces"`
}

// BeatRequest is what this machine says about itself on one beat.
type BeatRequest struct {
	FreeSlots int      `json:"free_slots"`
	Running   []string `json:"running"`
	// UpdateProblem is why this daemon is not keeping itself current, as a code (FR-008n,
	// revised 2026-10-28). Left out when nothing is wrong, which is also what tells the server
	// to forget one it was told before.
	UpdateProblem string `json:"update_problem,omitempty"`
	// DaemonVersion is the release this process is. Said on every beat because the daemon
	// replaces itself: the version reported when the machine was linked goes stale with the
	// first update, and a Machines screen showing it would hide that the update happened.
	DaemonVersion string `json:"daemon_version,omitempty"`
}

// BeatResponse is what the server answers.
type BeatResponse struct {
	PendingWork bool     `json:"pending_work"`
	Cancel      []string `json:"cancel"`
}

// SyncWorkplaces tells the server what this machine can run right now (FR-002).
func (s Session) SyncWorkplaces(
	ctx context.Context, req WorkplacesRequest,
) (WorkplacesResponse, error) {
	// An empty list is a real report — a machine with no agent CLI installed — so it has to
	// marshal as `[]` and not as `null`, which is not the same thing to read back.
	if req.Workplaces == nil {
		req.Workplaces = []WorkplaceReport{}
	}
	var out WorkplacesResponse
	_, err := sendJSON(
		ctx, s.client(), http.MethodPut,
		endpoint(s.Server, "/daemon/workplaces"), s.Token, req, &out,
	)
	return out, err
}

// Beat says this machine is still here, and brings back what to do next (FR-004).
//
// A 401 comes back as ErrTokenRejected: the beat is the call made most often, so it is where a
// token that stopped working is noticed first.
func (s Session) Beat(ctx context.Context, req BeatRequest) (BeatResponse, error) {
	if req.Running == nil {
		req.Running = []string{}
	}
	var out BeatResponse
	status, err := sendJSON(
		ctx, s.client(), http.MethodPost,
		endpoint(s.Server, "/daemon/heartbeat"), s.Token, req, &out,
	)
	return out, rejectedOr(status, err)
}

func (s Session) client() *http.Client {
	if s.HTTPClient != nil {
		return s.HTTPClient
	}
	// Shorter than the beat interval on purpose: a call still hanging when the next beat is
	// due would stack one connection per beat against a server that has stopped answering.
	return &http.Client{Timeout: 10 * time.Second}
}

// LoadCredentials reads back what `login` left behind.
//
// A missing server or token is reported here rather than at the first call, so a machine that
// was never linked says so when it starts instead of failing on its first beat with something
// that reads like a network problem.
func LoadCredentials(path string) (Credentials, error) {
	var creds Credentials
	raw, err := os.ReadFile(path) //nolint:gosec // the operator's own config file
	switch {
	case errors.Is(err, os.ErrNotExist):
		// No file at all and a file with no token are the same situation to the person
		// running this — the machine was never linked — so they get the same sentence.
	case err != nil:
		return Credentials{}, fmt.Errorf("reading %s: %w", path, err)
	default:
		if err := json.Unmarshal(raw, &creds); err != nil {
			return Credentials{}, fmt.Errorf("%s is not readable as JSON: %w", path, err)
		}
	}
	if creds.Server == "" || creds.Token == "" {
		return Credentials{}, fmt.Errorf("%s holds no machine token; run `armarius-daemon login` first", path)
	}
	return creds, nil
}
