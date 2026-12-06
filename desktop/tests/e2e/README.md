# End-to-end checks of the packaged app

These drive the real app (AppImage or `dist/linux-unpacked`) with Playwright against a running
Armarius stack. They are **not** part of `npm test`.

```bash
npm run package -- --linux --x64
E2E_SERVER=http://localhost:3000 \
E2E_SHELL=/path/to/login-shell \
E2E_OUT=/tmp/armarius-e2e \
npx playwright test tests/e2e/us1.spec.ts
```

- `E2E_SERVER`: the stack under test (quickstart *Chuẩn bị*).
- `E2E_APP`: the executable to drive; defaults to the AppImage in `dist/`.
- `E2E_SHELL`: the `SHELL` the app (and so its daemon) gets. The app is started with
  `PATH=/usr/bin:/bin` and nothing else from your environment, so agent CLIs are found only
  through this login shell — quickstart D3. On a machine where some agent CLI must not run
  (research R15), point this at a wrapper that runs your login shell and takes those
  directories off `PATH` before the daemon's lookup.
- `E2E_OUT`: where screenshots, the throwaway `ARMARIUS_DESKTOP_HOME` and the throwaway
  account (mode 0600) go.
