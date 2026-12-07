package discovery

import (
	"path/filepath"
	"reflect"
	"testing"
)

func TestSplittingAWindowsSearchPath(t *testing.T) {
	got := splitSearchPath(`C:\Windows\system32;;"C:\Program Files\nodejs" ; C:\Users\u\.local\bin;`)
	want := []string{`C:\Windows\system32`, `C:\Program Files\nodejs`, `C:\Users\u\.local\bin`}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestPathextDefaultsToWhatTheCommandPromptUses(t *testing.T) {
	if got := extensions(""); !reflect.DeepEqual(got, []string{".com", ".exe", ".bat", ".cmd"}) {
		t.Fatalf("got %q", got)
	}
	if got := extensions(".EXE; CMD ;.Ps1"); !reflect.DeepEqual(got, []string{".exe", ".cmd", ".ps1"}) {
		t.Fatalf("got %q", got)
	}
}

func TestTheFirstDirectoryThatHasTheProgramWins(t *testing.T) {
	present := map[string]bool{
		filepath.Join("B", "claude.cmd"): true,
		filepath.Join("C", "claude.exe"): true,
		filepath.Join("C", "kimi.exe"):   true,
	}
	exists := func(p string) bool { return present[p] }
	got := findInSearchPath([]string{"claude", "kimi", "codex"}, []string{"A", "B", "C"}, []string{".exe", ".cmd"}, exists)
	want := map[string]string{"claude": filepath.Join("B", "claude.cmd"), "kimi": filepath.Join("C", "kimi.exe")}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestExtensionsAreTriedInPathextOrderWithinADirectory(t *testing.T) {
	present := map[string]bool{filepath.Join("A", "claude.cmd"): true, filepath.Join("A", "claude.exe"): true}
	got := findInSearchPath([]string{"claude"}, []string{"A"}, []string{".exe", ".cmd"}, func(p string) bool { return present[p] })
	if got["claude"] != filepath.Join("A", "claude.exe") {
		t.Fatalf("got %v", got)
	}
}

func TestANameThatIsNotSafeIsNeverLookedFor(t *testing.T) {
	asked := 0
	findInSearchPath([]string{`..\evil`, "a b"}, []string{"A"}, []string{".exe"}, func(string) bool { asked++; return true })
	if asked != 0 {
		t.Fatalf("looked %d times for a name that is not safe", asked)
	}
}
