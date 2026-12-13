package supervisor

import (
	"context"
	"errors"
	"sync"
	"testing"
	"time"
)

// catalogs is a machine whose model catalog changes when the test says so, and whose report to
// the server fails as many times as the test asks.
type catalogs struct {
	mu       sync.Mutex
	changes  []bool // what each refresh answers, in order; exhausted means "no change"
	failures int    // how many reports fail before one gets through
	told     int    // reports that got through
	tried    int    // reports attempted
	done     chan struct{}
}

func (c *catalogs) refresh(context.Context) bool {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(c.changes) == 0 {
		return false
	}
	changed := c.changes[0]
	c.changes = c.changes[1:]
	return changed
}

func (c *catalogs) tell(context.Context) error {
	c.mu.Lock()
	defer c.mu.Unlock()
	defer func() { c.done <- struct{}{} }()
	c.tried++
	if c.failures > 0 {
		c.failures--
		return errors.New("server unreachable")
	}
	c.told++
	return nil
}

func (c *catalogs) counts() (tried, told int) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.tried, c.told
}

// catalogBeats drives the loop one tick at a time.
func catalogBeats() (chan time.Time, func(time.Duration) <-chan time.Time) {
	ticks := make(chan time.Time)
	return ticks, func(time.Duration) <-chan time.Time { return ticks }
}

func TestACatalogChangeThatFailedToReachTheServerIsSentAgainNextBeat(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	machine := &catalogs{changes: []bool{true}, failures: 1, done: make(chan struct{}, 8)}
	ticks, tick := catalogBeats()
	go func() {
		_ = RunCatalogLoop(ctx, CatalogOptions{Refresh: machine.refresh, Tell: machine.tell, Tick: tick})
	}()

	// First beat: the catalog changed, the report fails.
	ticks <- time.Now()
	<-machine.done
	if tried, told := machine.counts(); tried != 1 || told != 0 {
		t.Fatalf("first beat: tried %d, told %d", tried, told)
	}
	// Second beat: nothing new is heard, but what was not delivered is sent again.
	ticks <- time.Now()
	select {
	case <-machine.done:
	case <-time.After(2 * time.Second):
		t.Fatal("a change the server never received was not sent again")
	}
	if tried, told := machine.counts(); tried != 2 || told != 1 {
		t.Fatalf("second beat: tried %d, told %d", tried, told)
	}
}

func TestNothingIsSentWhileTheCatalogStaysTheSame(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	machine := &catalogs{changes: []bool{true}, done: make(chan struct{}, 8)}
	ticks, tick := catalogBeats()
	ended := make(chan struct{})
	go func() {
		_ = RunCatalogLoop(ctx, CatalogOptions{Refresh: machine.refresh, Tell: machine.tell, Tick: tick})
		close(ended)
	}()
	ticks <- time.Now()
	<-machine.done
	// Three quiet beats after a delivered change: nothing more goes out.
	for range 3 {
		ticks <- time.Now()
	}
	cancel()
	<-ended
	if tried, told := machine.counts(); tried != 1 || told != 1 {
		t.Fatalf("an unchanged, already delivered catalog was sent again: tried %d, told %d", tried, told)
	}
}
