import { defineConfig } from 'vitest/config'

// Main-process logic is tested under plain Node; nothing here starts Electron.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['tests/**/*.test.ts'],
  },
})
