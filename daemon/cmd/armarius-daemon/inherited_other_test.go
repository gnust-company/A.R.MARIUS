//go:build !windows

package main

import (
	"os"
	"path/filepath"
	"syscall"
	"testing"
)

func closeOnExec(t *testing.T, fd int) bool {
	t.Helper()
	flags, _, errno := syscall.Syscall(syscall.SYS_FCNTL, uintptr(fd), syscall.F_GETFD, 0)
	if errno != 0 {
		t.Fatalf("fcntl(%d, F_GETFD): %v", fd, errno)
	}
	return flags&syscall.FD_CLOEXEC != 0
}

// A descriptor inherited without close-on-exec — what Electron hands the processes it spawns —
// must not reach anything the daemon starts.
func TestAnInheritedDescriptorIsNotPassedOn(t *testing.T) {
	path := filepath.Join(t.TempDir(), "held-by-the-parent")
	if err := os.WriteFile(path, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	fd, err := syscall.Open(path, syscall.O_RDONLY, 0) // deliberately without O_CLOEXEC
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = syscall.Close(fd) }()
	if closeOnExec(t, fd) {
		t.Fatal("the test descriptor is already close-on-exec; it proves nothing")
	}

	keepInheritedFilesToItself()

	if !closeOnExec(t, fd) {
		t.Fatalf("descriptor %d is still passed on to child processes", fd)
	}
	for _, std := range []int{0, 1, 2} {
		if closeOnExec(t, std) {
			t.Fatalf("descriptor %d (standard stream) was marked close-on-exec", std)
		}
	}
}
