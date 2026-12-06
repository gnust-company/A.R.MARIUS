//go:build windows

package main

// keepInheritedFilesToItself has nothing to do on Windows: a child process there receives only
// the handles its creator marks inheritable and passes explicitly.
func keepInheritedFilesToItself() {}
