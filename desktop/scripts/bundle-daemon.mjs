// Put the daemon this app carries into resources/bin/ (research R7, T026): `armarius-daemon` and
// its companion `armarius`, for the OS and architecture being packaged.
//
// Built here with the same flags as .goreleaser.yml (no cgo, -trimpath, the version from the same
// tag). With `--from-dist`, taken from goreleaser's dist/ instead — what the release job does,
// where dist/ is that same release. Not the default: a dist/ left over from an older local build
// would quietly put an old daemon in the app.
//
//   node scripts/bundle-daemon.mjs [--os linux|windows] [--arch x64|arm64] [--from-dist]
import { execFileSync } from 'node:child_process'
import { chmodSync, copyFileSync, existsSync, mkdirSync, readdirSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gitCommit, releaseVersion } from './version.mjs'

const here = dirname(fileURLToPath(import.meta.url))
const desktop = resolve(here, '..')
const repo = resolve(desktop, '..')
const daemonDir = join(repo, 'daemon')

function option(name, fallback) {
  const at = process.argv.indexOf(`--${name}`)
  return at > 0 && process.argv[at + 1] ? process.argv[at + 1] : fallback
}

const nodeOs = option('os', process.platform === 'win32' ? 'windows' : process.platform)
const nodeArch = option('arch', process.arch)
const goos = nodeOs === 'win32' ? 'windows' : nodeOs
const goarch = nodeArch === 'x64' ? 'amd64' : nodeArch
const exe = goos === 'windows' ? '.exe' : ''
const out = join(desktop, 'resources', 'bin')

const binaries = [
  { id: 'armarius-daemon', main: './cmd/armarius-daemon', versioned: true },
  { id: 'armarius', main: './cmd/armarius', versioned: false },
]

/** goreleaser writes `dist/<id>_<os>_<arch>[_<variant>]/<binary>`. */
function fromDist(id) {
  const dist = join(repo, 'dist')
  if (!existsSync(dist)) return null
  const prefix = `${id}_${goos}_${goarch}`
  for (const entry of readdirSync(dist)) {
    if (entry === prefix || entry.startsWith(`${prefix}_`)) {
      const binary = join(dist, entry, `${id}${exe}`)
      if (existsSync(binary)) return binary
    }
  }
  return null
}

function build(id, main, versioned) {
  const target = join(out, `${id}${exe}`)
  const ldflags = ['-s', '-w']
  if (versioned) {
    ldflags.push(
      `-X main.version=${releaseVersion(repo)}`,
      `-X main.commit=${gitCommit(repo)}`,
      `-X main.date=${new Date().toISOString()}`,
    )
  }
  execFileSync('go', ['build', '-trimpath', '-ldflags', ldflags.join(' '), '-o', target, main], {
    cwd: daemonDir,
    stdio: 'inherit',
    env: { ...process.env, CGO_ENABLED: '0', GOOS: goos, GOARCH: goarch },
  })
  return target
}

rmSync(out, { recursive: true, force: true })
mkdirSync(out, { recursive: true })
for (const { id, main, versioned } of binaries) {
  const found = process.argv.includes('--from-dist') ? fromDist(id) : null
  if (process.argv.includes('--from-dist') && !found) {
    throw new Error(`--from-dist: no ${id} for ${goos}/${goarch} in dist/`)
  }
  const target = join(out, `${id}${exe}`)
  if (found) {
    copyFileSync(found, target)
    console.log(`bundled ${id} for ${goos}/${goarch} from ${found}`)
  } else {
    build(id, main, versioned)
    console.log(`built ${id} for ${goos}/${goarch}`)
  }
  chmodSync(target, 0o755)
}
