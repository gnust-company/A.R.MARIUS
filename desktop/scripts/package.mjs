// Package the app for this OS (or `--linux` / `--win`), versioned from the release tag
// (research R13): `npm run package -- --linux --x64`.
//
// Steps: put the daemon for the target in resources/bin, build main, preload and pages, then let
// electron-builder make the installers with the version from `git describe`.
import { execFileSync } from 'node:child_process'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { releaseVersion } from './version.mjs'

const desktop = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const repo = resolve(desktop, '..')
const args = process.argv.slice(2)
const has = (flag) => args.includes(flag)

const os = has('--win') ? 'windows' : has('--linux') ? 'linux' : process.platform === 'win32' ? 'windows' : 'linux'
const archs = ['x64', 'arm64'].filter((arch) => has(`--${arch}`))
if (archs.length === 0) archs.push(process.arch)
const version = releaseVersion(repo)

/** rpm needs `rpmbuild` on the machine; without it, say so and build the other Linux packages. */
function hasRpmbuild() {
  try {
    execFileSync('rpmbuild', ['--version'], { stdio: 'ignore' })
    return true
  } catch {
    return false
  }
}
const linuxTargets = hasRpmbuild() ? [] : ['AppImage', 'deb']
if (os === 'linux' && linuxTargets.length) {
  if (has('--require-rpm')) throw new Error('rpmbuild is not installed; the rpm cannot be built here')
  console.warn('rpmbuild is not installed: building AppImage and deb only (install the rpm package for the rpm)')
}
const run = (command, commandArgs) =>
  execFileSync(command, commandArgs, { cwd: desktop, stdio: 'inherit', shell: process.platform === 'win32' })

run('npm', ['run', 'build'])
for (const arch of archs) {
  run('node', ['scripts/bundle-daemon.mjs', '--os', os, '--arch', arch, ...(has('--from-dist') ? ['--from-dist'] : [])])
  run('npx', [
    'electron-builder',
    ...(os === 'windows' ? ['--win'] : ['--linux', ...linuxTargets]),
    `--${arch}`,
    '--publish',
    'never',
    `-c.extraMetadata.version=${version}`,
  ])
}
