import { resolve } from 'node:path'
import { defineConfig } from 'electron-vite'

// `main` and `preload` are bundled into exactly one file each (no chunk splitting). The window
// shows the web UI served by the user's Armarius server; the only renderer code here is the
// app's own local pages (research R10): plain HTML + TS, no framework.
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
  renderer: {
    root: resolve(__dirname, 'src/pages'),
    base: './',
    build: {
      outDir: resolve(__dirname, 'out/pages'),
      emptyOutDir: true,
      rolldownOptions: {
        input: {
          setup: resolve(__dirname, 'src/pages/setup.html'),
          unreachable: resolve(__dirname, 'src/pages/unreachable.html'),
          settings: resolve(__dirname, 'src/pages/settings.html'),
        },
      },
    },
  },
})
