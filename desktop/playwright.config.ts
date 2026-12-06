import { defineConfig } from '@playwright/test'

// Drives the packaged app against a real Armarius stack (quickstart D1–D4, D20). Not part of
// `npm test`: it needs the stack, a display, and the environment described in tests/e2e/README.md.
export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 15 * 60_000,
  workers: 1,
  reporter: [['list']],
})
