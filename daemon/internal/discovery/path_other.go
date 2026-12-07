//go:build !windows

package discovery

// elsewhere outside Windows asks the operator's login shell (loginshell.go, FR-002a).
var elsewhere = askLoginShell
