// The release version, from the same tag as the server and the daemon (research R13):
// `v0.3.0` → `0.3.0`; between tags, `0.2.0-85-g3daa347`.
import { execFileSync } from 'node:child_process'

export function releaseVersion(cwd) {
  try {
    const tag = execFileSync('git', ['describe', '--tags', '--match', 'v[0-9]*'], {
      cwd,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'ignore'],
    }).trim()
    return tag.replace(/^v/, '')
  } catch {
    return '0.0.0-dev'
  }
}

export function gitCommit(cwd) {
  try {
    return execFileSync('git', ['rev-parse', 'HEAD'], { cwd, encoding: 'utf8' }).trim()
  } catch {
    return 'none'
  }
}
