//go:build windows

package discovery

import (
	"context"
	"os"

	"golang.org/x/sys/windows/registry"
)

// elsewhere on Windows reads the `Path` the person's terminal would have right now — the user's
// in HKCU\Environment, then the machine's — and looks for the missing names in it (research R9).
// Read on every sweep, so a CLI installed after the daemon started is found without a restart.
var elsewhere = lookInRegistryPath

// The registry places a Windows search path is kept, user first (as a new terminal joins them).
var searchPathKeys = []struct {
	root registry.Key
	path string
}{
	{registry.CURRENT_USER, `Environment`},
	{registry.LOCAL_MACHINE, `SYSTEM\CurrentControlSet\Control\Session Manager\Environment`},
}

// registrySearchPath is the `Path` value of one key with its %VARIABLES% expanded, or "".
func registrySearchPath(root registry.Key, path string) string {
	key, err := registry.OpenKey(root, path, registry.QUERY_VALUE)
	if err != nil {
		return ""
	}
	defer func() { _ = key.Close() }()
	value, kind, err := key.GetStringValue("Path")
	if err != nil {
		return ""
	}
	if kind == registry.EXPAND_SZ {
		if expanded, err := registry.ExpandString(value); err == nil {
			value = expanded
		}
	}
	return value
}

// isRegularFile is the existence check the search uses; a directory named `claude.exe` is not
// a program.
func isRegularFile(path string) bool {
	info, err := os.Stat(path)
	return err == nil && info.Mode().IsRegular()
}

func lookInRegistryPath(_ context.Context, binaries []string) map[string]string {
	var dirs []string
	for _, k := range searchPathKeys {
		dirs = append(dirs, splitSearchPath(registrySearchPath(k.root, k.path))...)
	}
	return findInSearchPath(binaries, dirs, extensions(os.Getenv("PATHEXT")), isRegularFile)
}
