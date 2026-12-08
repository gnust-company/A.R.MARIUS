// The release version, from the same tag as the server and the daemon (research R13):
// `v0.3.0` → `0.3.0`; between tags, `0.2.0-85-g3daa347`.
//
// No tag found is an error, not a quiet `0.0.0-dev`: a shallow checkout in CI that lost its tags
// would otherwise ship installers with a wrong version and nobody would notice. Set
// `ARMARIUS_ALLOW_UNTAGGED=1` to build anyway on a checkout that has no tags.
import { execFileSync } from 'node:child_process'

export function releaseVersion(cwd) {
  // Set by hand only to build two versions side by side and update one into the other
  // (quickstart D14); a real release always comes from its tag.
  const forced = process.env.ARMARIUS_RELEASE_VERSION?.trim()
  if (forced) return forced.replace(/^v/, '')
  try {
    const tag = execFileSync('git', ['describe', '--tags', '--match', 'v[0-9]*'], {
      cwd,
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'pipe'],
    }).trim()
    return tag.replace(/^v/, '')
  } catch (error) {
    if (process.env.ARMARIUS_ALLOW_UNTAGGED === '1') return '0.0.0-dev'
    const reason = error && typeof error === 'object' && 'stderr' in error ? String(error.stderr).trim() : String(error)
    throw new Error(
      `no release tag (v*) reachable from HEAD, so no version to put on the app: ${reason}\n` +
        'Fetch the tags (git fetch --tags, or a full clone in CI), or set ARMARIUS_ALLOW_UNTAGGED=1.',
    )
  }
}

export function gitCommit(cwd) {
  try {
    return execFileSync('git', ['rev-parse', 'HEAD'], { cwd, encoding: 'utf8' }).trim()
  } catch {
    return 'none'
  }
}
