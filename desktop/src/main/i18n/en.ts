// English strings for the app's local pages (research R10). `vi.ts` must carry the same keys;
// tests/i18n-parity.test.ts enforces it. Placeholders use `{{name}}`, as in the web UI.
export const en = {
  app: {
    name: 'Armarius',
  },
  setup: {
    title: 'Connect to your Armarius server',
    lead: 'Enter the address you open Armarius at in your browser.',
    serverLabel: 'Server address',
    placeholder: 'https://armarius.example.com',
    connect: 'Connect',
    checking: 'Checking {{url}}…',
    invalid: 'That is not a web address. Type it the way you would in a browser, for example https://armarius.example.com.',
    unreachable: 'Nothing answered at {{url}}. Check the address and that the server is running.',
    notArmarius: '{{url}} answered, but it is not an Armarius server. Check the address.',
  },
  unreachable: {
    title: 'Cannot reach the server',
    lead: 'The app could not reach {{url}}.',
    hint: 'Check your network, or that the server is running, then try again.',
    notArmarius: '{{url}} answered, but it is not an Armarius server.',
    retry: 'Try again',
    changeServer: 'Change server address',
  },
  settings: {
    title: 'Desktop app settings',
    serverHeading: 'Armarius server',
    changeServer: 'Change server address',
    machineHeading: 'This machine',
    appVersion: 'App version {{version}}',
    machineId: 'Machine id {{id}}',
    runningRuns: 'Runs in progress: {{count}}',
    lastBeat: 'Last heard by the server: {{time}}',
    never: 'not yet',
  },
  phase: {
    not_linked: 'Not linked yet. Sign in in the main window and the app links this machine.',
    starting: 'Starting the daemon…',
    running: 'Running. This machine takes work from your workspaces.',
    stopped: 'The daemon is not running.',
    recovering: 'The daemon stopped; the app is starting it again.',
    recovery_paused: 'The daemon keeps stopping, so the app stopped restarting it.',
    signed_out: 'The server no longer accepts this machine. Sign in again in the main window.',
    needs_developer_mode: 'Windows needs Developer Mode turned on before this machine can take work.',
    binary_missing: 'The daemon that comes with the app is missing. Reinstall the app.',
  },
}

/** Shape every language file must have: the same tree, every leaf a string. */
export type Messages = typeof en
