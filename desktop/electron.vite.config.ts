import { resolve } from 'node:path'
import { defineConfig } from 'electron-vite'

// Only `main` and `preload`: the window shows the web UI served by the user's Armarius server,
// and the app's own local pages are plain HTML + TS, so there is no renderer bundle here.
// Each process is bundled into exactly one file (no chunk splitting).
export default defineConfig({
  main: {
    build: {
      outDir: 'out/main',
      rolldownOptions: {
        input: { index: resolve(__dirname, 'src/main/index.ts') },
        output: {
          format: 'cjs',
          entryFileNames: '[name].js',
          codeSplitting: false,
        },
      },
    },
  },
  preload: {
    build: {
      outDir: 'out/preload',
      // The preload runs with `sandbox: true`, where Electron loads it as a classic script:
      // it must be CommonJS and must not require anything but the sandbox's own modules.
      externalizeDeps: false,
      rolldownOptions: {
        input: { bridge: resolve(__dirname, 'src/preload/bridge.ts') },
        output: {
          format: 'cjs',
          entryFileNames: '[name].js',
          codeSplitting: false,
        },
      },
    },
  },
})
