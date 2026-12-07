package discovery

import (
	"path/filepath"
	"strings"
)

// Finding a CLI in a search path the daemon did not inherit (FR-015, research R9).
//
// On Windows the login-shell question of loginshell.go has nobody to ask. What a person's
// terminal sees there is the `Path` kept in the registry — the user's and the machine's — and a
// CLI installed after the daemon started is in it at once, while the daemon's own environment
// is frozen at the moment it was started. So on every sweep the daemon reads that `Path` again
// (path_windows.go) and looks for each name in it, the way the command prompt would.
//
// This file is the looking, kept apart from the reading so it runs and is tested everywhere.

// splitSearchPath splits a `;`-separated Windows search path, dropping empty entries and the
// quotes people put around directories with spaces in them.
func splitSearchPath(list string) []string {
	var dirs []string
	for _, entry := range strings.Split(list, ";") {
		entry = strings.TrimSpace(strings.Trim(strings.TrimSpace(entry), `"`))
		if entry != "" {
			dirs = append(dirs, entry)
		}
	}
	return dirs
}

// extensions is PATHEXT as a list, lowercase, with the command prompt's own default when the
// variable is missing.
func extensions(pathext string) []string {
	if strings.TrimSpace(pathext) == "" {
		pathext = ".COM;.EXE;.BAT;.CMD"
	}
	var exts []string
	for _, ext := range strings.Split(pathext, ";") {
		ext = strings.ToLower(strings.TrimSpace(ext))
		if ext != "" {
			if !strings.HasPrefix(ext, ".") {
				ext = "." + ext
			}
			exts = append(exts, ext)
		}
	}
	return exts
}

// findInSearchPath places each binary in the first directory that has it, trying the name as
// given when it already carries one of the extensions, then the name with each extension in
// order. A name it cannot place is left out of the answer, as Elsewhere's contract asks.
func findInSearchPath(binaries, dirs, exts []string, exists func(string) bool) map[string]string {
	found := map[string]string{}
	for _, binary := range binaries {
		if !bareName(binary) {
			continue
		}
		candidates := []string{}
		if ext := strings.ToLower(filepath.Ext(binary)); ext != "" {
			for _, known := range exts {
				if ext == known {
					candidates = append(candidates, binary)
				}
			}
		}
		for _, ext := range exts {
			candidates = append(candidates, binary+ext)
		}
	search:
		for _, dir := range dirs {
			for _, name := range candidates {
				path := filepath.Join(dir, name)
				if exists(path) {
					found[binary] = path
					break search
				}
			}
		}
	}
	return found
}
