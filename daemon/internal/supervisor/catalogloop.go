package supervisor

import (
	"context"
	"time"
)

// Keeping the server's copy of each CLI's model catalog true while the daemon runs (FR-007u).
//
// The catalog belongs to the signed-in account, not to the binary: asked at a moment the CLI's
// token had lapsed, Claude Code lists bare aliases without a version. Asked only at start-up, that
// list stayed on the model picker for as long as the daemon ran. So it is asked again on the
// sign-in rhythm, and a change is reported.
//
// **A change counts as delivered only when the server took it.** The daemon's own copy moves the
// moment the CLI answers differently; if the report that carries it then fails, the next beat
// hears the same catalog again and would see no change — and the server would keep the old one
// for as long as the daemon ran. So an undelivered change is held as owed, and every beat sends it
// until a report gets through (review of PR #327; the sign-in loop does the same by moving its
// baseline only after `Tell` succeeded).

// CatalogOptions is everything the catalog loop needs from the rest of the daemon.
type CatalogOptions struct {
	// Interval defaults to DefaultSignInInterval: the same rhythm, the same cost argument.
	Interval time.Duration
	// Refresh asks every CLI with a catalog again and folds what changed into what the next
	// report carries. True means something changed.
	Refresh func(ctx context.Context) bool
	// Tell reports this machine's workplaces again.
	Tell func(ctx context.Context) error
	// Report is told about a report that could not be sent. Optional.
	Report func(error)
	// Tick answers when the next beat is due. A field so a test can drive the rhythm; defaults
	// to `time.After`.
	Tick func(d time.Duration) <-chan time.Time
}

// RunCatalogLoop asks again on every beat until ctx ends, and sends whatever is owed.
func RunCatalogLoop(ctx context.Context, opts CatalogOptions) error {
	opts = opts.withDefaults()
	owed := false
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-opts.Tick(opts.Interval):
		}
		if ctx.Err() != nil {
			return nil
		}
		if opts.Refresh(ctx) {
			owed = true
		}
		if !owed {
			continue
		}
		if err := opts.Tell(ctx); err != nil {
			if ctx.Err() == nil {
				opts.Report(err)
			}
			continue
		}
		owed = false
	}
}

func (o CatalogOptions) withDefaults() CatalogOptions {
	if o.Interval <= 0 {
		o.Interval = DefaultSignInInterval
	}
	if o.Refresh == nil {
		o.Refresh = func(context.Context) bool { return false }
	}
	if o.Tell == nil {
		o.Tell = func(context.Context) error { return nil }
	}
	if o.Report == nil {
		o.Report = func(error) {}
	}
	if o.Tick == nil {
		o.Tick = time.After
	}
	return o
}
