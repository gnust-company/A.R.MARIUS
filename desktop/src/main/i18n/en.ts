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
    connect: 'Connect',
    checking: 'Checking {{url}}…',
  },
  unreachable: {
    title: 'Cannot reach the server',
    lead: 'The app could not reach {{url}}.',
    notArmarius: '{{url}} answered, but it is not an Armarius server.',
    retry: 'Try again',
    changeServer: 'Change server address',
  },
  settings: {
    title: 'Desktop app settings',
  },
}

/** Shape every language file must have: the same tree, every leaf a string. */
export type Messages = typeof en
