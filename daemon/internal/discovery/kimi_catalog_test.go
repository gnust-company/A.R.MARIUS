package discovery

import (
	"context"
	"reflect"
	"testing"
)

func TestKimiCatalogAndRefresh(t *testing.T) {
	opts, _, _ := kimiSaying(kimiIntroduction)
	answer := `{"models":{"z":{"displayName":"Fast"},"a":{"displayName":"Standard","supportEfforts":["low","high"]}}}`
	opts.Answer = func(_ context.Context, _ string, args ...string) ([]byte, error) {
		if !reflect.DeepEqual(args, []string{"provider", "list", "--json"}) {
			t.Fatalf("unexpected args: %v", args)
		}
		return []byte(answer), nil
	}
	ctx := context.Background()
	caps := Probe(ctx, kimi, opts)
	if len(caps.Choices) != 2 {
		t.Fatalf("no model/effort choices: %+v", caps)
	}
	models, levels := caps.Choices[0], caps.Choices[1]
	if !reflect.DeepEqual(models.Values, []string{"a", "z"}) || models.Labels["z"] != "Fast" || !reflect.DeepEqual(levels.Values, []string{"low", "high"}) || !reflect.DeepEqual(models.Narrows["z"][ChoiceThinkingLevel], []string{}) {
		t.Fatal(caps)
	}
	if _, changed := RefreshCatalog(ctx, kimi, caps, opts); changed {
		t.Fatal("unchanged catalog reported as new")
	}
	answer = "not json"
	if _, changed := RefreshCatalog(ctx, kimi, caps, opts); changed {
		t.Fatal("lost catalog on failure")
	}
	answer = `{"models":{"z":{"displayName":"Fast"}}}`
	next, changed := RefreshCatalog(ctx, kimi, caps, opts)
	if !changed || len(next.Choices) != 1 || len(caps.Choices) != 2 {
		t.Fatal("stale effort choices")
	}
}
