//go:build windows

package discovery

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"golang.org/x/sys/windows/registry"
)

// A directory that is only in the user's `Path` in the registry — not in this process's PATH,
// as for a CLI installed after the daemon started — is searched (FR-015, research R9).
func TestACLIOnlyInTheRegistryPathIsFound(t *testing.T) {
	dir := t.TempDir()
	program := filepath.Join(dir, "armarius-registry-probe.cmd")
	if err := os.WriteFile(program, []byte("@echo 1.0.0\r\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	if strings.Contains(strings.ToLower(os.Getenv("PATH")), strings.ToLower(dir)) {
		t.Fatal("the test directory is already on this process's PATH; it proves nothing")
	}

	key, err := registry.OpenKey(registry.CURRENT_USER, `Environment`, registry.QUERY_VALUE|registry.SET_VALUE)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = key.Close() }()
	before, kind, err := key.GetStringValue("Path")
	missing := errors.Is(err, registry.ErrNotExist)
	if err != nil && !missing {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if missing {
			_ = key.DeleteValue("Path")
		} else if kind == registry.EXPAND_SZ {
			_ = key.SetExpandStringValue("Path", before)
		} else {
			_ = key.SetStringValue("Path", before)
		}
	})
	if err := key.SetExpandStringValue("Path", before+";"+dir); err != nil {
		t.Fatal(err)
	}

	got := lookInRegistryPath(context.Background(), []string{"armarius-registry-probe", "not-installed-anywhere"})
	if !strings.EqualFold(got["armarius-registry-probe"], program) {
		t.Fatalf("got %v, want %s", got, program)
	}
	if _, found := got["not-installed-anywhere"]; found {
		t.Fatalf("found a program that is nowhere: %v", got)
	}
}
