// Render the hicolor icon set from the web UI's mark (frontend/public/favicon.svg) into
// build/icons/<size>x<size>.png (research R13: icons built ahead of time, not at package time).
// Run with Electron itself so no image tool is needed: `npx electron scripts/render-icons.cjs`.
const { app, BrowserWindow } = require('electron')
const { mkdirSync, mkdtempSync, readFileSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { join } = require('node:path')

const SIZES = [16, 24, 32, 48, 64, 128, 256, 512]
const svg = readFileSync(join(__dirname, '..', '..', 'frontend', 'public', 'favicon.svg'), 'utf8')
const out = join(__dirname, '..', 'build', 'icons')

// A throwaway profile, so rendering icons leaves nothing in ~/.config/Electron.
app.setPath('userData', mkdtempSync(join(tmpdir(), 'armarius-icons-profile-')))
app.disableHardwareAcceleration()
// One window per size, made and closed in turn: closing the last one must not end the run.
app.on('window-all-closed', () => {})
app.whenReady().then(async () => {
  mkdirSync(out, { recursive: true })
  for (const size of SIZES) {
    const win = new BrowserWindow({
      width: size,
      height: size,
      show: false,
      frame: false,
      transparent: true,
      useContentSize: true,
      webPreferences: { offscreen: true },
    })
    win.webContents.setZoomFactor(1)
    const html = `<html><body style="margin:0;background:transparent;overflow:hidden">${svg.replace(
      '<svg ',
      `<svg style="display:block;width:${size}px;height:${size}px" `,
    )}</body></html>`
    const page = join(mkdtempSync(join(tmpdir(), 'armarius-icon-')), 'icon.html')
    writeFileSync(page, html)
    await win.loadFile(page)
    await new Promise((r) => setTimeout(r, 200))
    const image = await win.webContents.capturePage({ x: 0, y: 0, width: size, height: size })
    writeFileSync(join(out, `${size}x${size}.png`), image.resize({ width: size, height: size }).toPNG())
    win.destroy()
  }
  app.quit()
})
