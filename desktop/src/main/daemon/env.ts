// The environment the app hands its daemon (FR-015, research R9).
//
// The daemon finds an agent CLI that is not on its own search path by asking the person's login
// shell (`daemon/internal/discovery/loginshell.go`), which needs `SHELL`. An app opened from the
// desktop menu may not have it, so it is filled in from the account's shell. No `fix-path`: the
// same rule then holds for the daemon the OS service manager starts without the app.
//
// What the app itself was started with is taken out: an AppImage points `APPDIR` and library
// paths into its own mount, which is gone once the app quits while the daemon keeps running, and
// Electron's own variables mean nothing to the daemon or to the agents it starts.
const DROPPED = ['APPDIR', 'APPIMAGE', 'ARGV0', 'OWD', 'CHROME_DESKTOP']
const DROPPED_PREFIXES = ['ELECTRON_', 'CHROME_CRASHPAD_']

function withoutMount(list: string | undefined, mount: string | undefined): string | undefined {
  if (list === undefined || !mount) return list
  const kept = list.split(':').filter((entry) => entry && !entry.startsWith(mount))
  return kept.length ? kept.join(':') : undefined
}

export function daemonEnv(
  appEnv: NodeJS.ProcessEnv,
  accountShell: string | null,
): NodeJS.ProcessEnv {
  const mount = appEnv.APPDIR
  const env: NodeJS.ProcessEnv = {}
  for (const [key, value] of Object.entries(appEnv)) {
    if (value === undefined) continue
    if (DROPPED.includes(key) || DROPPED_PREFIXES.some((prefix) => key.startsWith(prefix))) continue
    env[key] = value
  }
  // Any variable that points into the mount, whatever its name (`LD_LIBRARY_PATH`,
  // `GDK_PIXBUF_MODULE_FILE`, `FONTCONFIG_PATH`, …): a list loses the entries inside the mount,
  // a single path is dropped.
  if (mount) {
    for (const [key, value] of Object.entries(env)) {
      if (value === undefined || !value.includes(mount)) continue
      const cleaned = value.includes(':') ? withoutMount(value, mount) : undefined
      if (cleaned === undefined) delete env[key]
      else env[key] = cleaned
    }
  }
  if (!env.SHELL?.trim() && accountShell?.trim()) env.SHELL = accountShell.trim()
  return env
}
