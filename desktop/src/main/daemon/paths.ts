// Where the app's daemon keeps everything (data-model §2, *Thư mục riêng của daemon trong app*).
// Its own directory under `<userData>`, so it never reads, changes or stops a daemon the person
// installed by hand in `~/.armarius` (FR-010).
import { join } from 'node:path'

export const DAEMON_BINARY = process.platform === 'win32' ? 'armarius-daemon.exe' : 'armarius-daemon'
export const COMPANION_BINARY = process.platform === 'win32' ? 'armarius.exe' : 'armarius'

export interface DaemonPaths {
  dir: string
  binDir: string
  daemonBinary: string
  companionBinary: string
  config: string
  state: string
  log: string
  owner: string
  work: string
  stores: string
}

export function daemonPaths(userData: string): DaemonPaths {
  const dir = join(userData, 'daemon')
  const binDir = join(dir, 'bin')
  return {
    dir,
    binDir,
    daemonBinary: join(binDir, DAEMON_BINARY),
    companionBinary: join(binDir, COMPANION_BINARY),
    config: join(dir, 'daemon.json'),
    state: join(dir, 'state.json'),
    log: join(dir, 'daemon.log'),
    owner: join(dir, 'owner'),
    work: join(dir, 'work'),
    stores: join(dir, 'stores'),
  }
}
