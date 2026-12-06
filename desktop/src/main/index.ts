import { join } from 'node:path'
import { app, BrowserWindow } from 'electron'
import { resolveLocale, setLocale, t } from './i18n'

function createMainWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    title: t('app.name'),
    webPreferences: {
      preload: join(__dirname, '../preload/bridge.js'),
      // Research R3: the window will run code served by a remote server.
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      webSecurity: true,
    },
  })
  return win
}

app.whenReady().then(() => {
  // The saved language from desktop.json is wired in once the app has its config file;
  // until then the system locale decides.
  setLocale(resolveLocale(undefined, app.getLocale()))
  createMainWindow()

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createMainWindow()
  })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})
