// Same base as frontend/eslint.config.js (js + typescript-eslint recommended, ignore build output).
// The React plugins are left out: desktop/ has no React. Written as CommonJS because this
// package is CommonJS (the sandboxed preload must be emitted as CJS `bridge.js`).
const js = require('@eslint/js')
const globals = require('globals')
const tseslint = require('typescript-eslint')
const { defineConfig, globalIgnores } = require('eslint/config')

// Research R3: links leave the app only through the window's own handlers in window.ts,
// which check the scheme first. A stray `shell.openExternal` elsewhere would bypass that.
const openExternalMessage =
  'Call shell.openExternal only from src/main/window.ts, which checks the URL first (research R3).'

const noOpenExternal = [
  'error',
  { selector: "MemberExpression[property.name='openExternal']", message: openExternalMessage },
  { selector: "MemberExpression[property.value='openExternal']", message: openExternalMessage },
  { selector: "ObjectPattern > Property[key.name='openExternal']", message: openExternalMessage },
]

module.exports = defineConfig([
  globalIgnores(['out', 'dist']),
  {
    files: ['**/*.ts'],
    extends: [js.configs.recommended, tseslint.configs.recommended],
    languageOptions: {
      ecmaVersion: 2022,
      globals: globals.node,
    },
    rules: {
      'no-restricted-syntax': noOpenExternal,
    },
  },
  {
    // The local pages and the preload run in a renderer: browser globals, no Node ones.
    files: ['src/pages/**/*.ts', 'src/preload/**/*.ts'],
    languageOptions: {
      globals: globals.browser,
    },
  },
  {
    // window.ts is the one place that opens links; the end-to-end check stubs it out so it
    // does not open a browser on the machine running it.
    files: ['src/main/window.ts', 'tests/e2e/**/*.ts'],
    rules: {
      'no-restricted-syntax': 'off',
    },
  },
  {
    files: ['**/*.js'],
    extends: [js.configs.recommended],
    languageOptions: {
      sourceType: 'commonjs',
      globals: globals.node,
    },
  },
])
