// The daemon's own commands, run by the app exactly as a person would run them by hand
// (contracts/daemon-cli.md). Every one takes `-config` so it touches the app's daemon only.
import { spawn } from 'node:child_process'
import type { DaemonPaths } from './paths'

export interface CommandResult {
  code: number | null
  stdout: string
  stderr: string
}

export interface CommandOptions {
  env: NodeJS.ProcessEnv
  /** Written to the command's stdin, then closed. Used for the token only. */
  stdin?: string
  timeoutMs?: number
}

export function runDaemonCommand(
  binary: string,
  args: string[],
  options: CommandOptions,
): Promise<CommandResult> {
  return new Promise((resolve) => {
    const child = spawn(binary, args, {
      env: options.env,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    })
    let stdout = ''
    let stderr = ''
    child.stdout.on('data', (chunk: Buffer) => {
      stdout += chunk.toString()
    })
    child.stderr.on('data', (chunk: Buffer) => {
      stderr += chunk.toString()
    })
    const timer = options.timeoutMs
      ? setTimeout(() => child.kill('SIGTERM'), options.timeoutMs)
      : null
    child.on('error', (error) => {
      if (timer) clearTimeout(timer)
      resolve({ code: null, stdout, stderr: `${stderr}${error.message}` })
    })
    child.on('close', (code) => {
      if (timer) clearTimeout(timer)
      resolve({ code, stdout, stderr })
    })
    child.stdin.end(options.stdin ?? '')
  })
}

/** What the app asks of the daemon binary. An interface so link.ts can be tested with a fake. */
export interface DaemonCommands {
  /** `login -token-stdin`: the token goes through stdin, never on the command line. */
  login(server: string, machineId: string, token: string): Promise<CommandResult>
  /** `start`: detaches and returns once the daemon is up (FR-008m). */
  start(): Promise<CommandResult>
  /** `stop`: asks the daemon to stop and waits for it, runs first. */
  stop(): Promise<CommandResult>
}

export function daemonCommands(paths: DaemonPaths, env: () => NodeJS.ProcessEnv): DaemonCommands {
  const config = ['-config', paths.config]
  return {
    login: (server, machineId, token) =>
      runDaemonCommand(
        paths.daemonBinary,
        ['login', '-token-stdin', '-server', server, '-machine', machineId, ...config],
        { env: env(), stdin: token, timeoutMs: 30_000 },
      ),
    start: () => runDaemonCommand(paths.daemonBinary, ['start', ...config], { env: env(), timeoutMs: 60_000 }),
    stop: () => runDaemonCommand(paths.daemonBinary, ['stop', ...config], { env: env() }),
  }
}
