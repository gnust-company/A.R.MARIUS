//go:build !windows

package main

import (
	"os"
	"runtime"
	"strconv"
	"syscall"
)

// keepInheritedFilesToItself marks every descriptor this process was handed, beyond stdin,
// stdout and stderr, close-on-exec, so nothing it starts after this — the background daemon
// `start` leaves behind, the agent CLIs a run starts — receives them.
//
// Measured with the desktop app (spec 004, 2026-12-06): Electron hands the processes it spawns
// dozens of descriptors it never marked close-on-exec — its GPU cache files, its event loop,
// the pipe its own stderr goes to. `start` passed every one of them on to the daemon it
// detached, which then held the app's profile files and its stderr for as long as it ran, long
// after the app had quit. Go marks the files it opens itself; the ones it inherited are left as
// they came, so they are marked here, before anything else runs.
func keepInheritedFilesToItself() {
	dir := "/dev/fd"
	if runtime.GOOS == "linux" {
		dir = "/proc/self/fd"
	}
	entries, err := os.ReadDir(dir)
	if err != nil {
		return
	}
	for _, entry := range entries {
		fd, err := strconv.Atoi(entry.Name())
		if err != nil || fd <= 2 {
			continue
		}
		syscall.CloseOnExec(fd)
	}
}
