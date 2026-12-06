import { describe, expect, it } from 'vitest'
import { isLocalSender, isWebSender } from '../src/main/bridge-guard'

const SERVER = 'https://armarius.example.com'
const PAGES = 'file:///opt/Armarius/resources/app.asar/out/pages/'

describe('a call on the web bridge', () => {
  const main = 7
  it('is taken from the main window, top frame, on the server', () => {
    expect(isWebSender({ webContentsId: main, frameUrl: `${SERVER}/w/1`, isMainFrame: true }, main, SERVER)).toBe(true)
  })

  it('is ignored from another origin, even in the main window', () => {
    expect(isWebSender({ webContentsId: main, frameUrl: 'https://example.com/', isMainFrame: true }, main, SERVER)).toBe(false)
    expect(isWebSender({ webContentsId: main, frameUrl: `${PAGES}setup.html`, isMainFrame: true }, main, SERVER)).toBe(false)
  })

  it('is ignored from an iframe inside the server page', () => {
    expect(isWebSender({ webContentsId: main, frameUrl: `${SERVER}/embed`, isMainFrame: false }, main, SERVER)).toBe(false)
  })

  it('is ignored from any other window, or with nothing saved', () => {
    expect(isWebSender({ webContentsId: 8, frameUrl: `${SERVER}/`, isMainFrame: true }, main, SERVER)).toBe(false)
    expect(isWebSender({ webContentsId: main, frameUrl: `${SERVER}/`, isMainFrame: true }, null, SERVER)).toBe(false)
    expect(isWebSender({ webContentsId: main, frameUrl: `${SERVER}/`, isMainFrame: true }, main, null)).toBe(false)
    expect(isWebSender({ webContentsId: main, frameUrl: null, isMainFrame: true }, main, SERVER)).toBe(false)
  })
})

describe('a call on a local page channel', () => {
  const ours = new Set([7, 9])
  it('is taken from one of the app windows showing one of its pages', () => {
    expect(isLocalSender({ webContentsId: 9, frameUrl: `${PAGES}settings.html`, isMainFrame: true }, ours, PAGES)).toBe(true)
    expect(isLocalSender({ webContentsId: 7, frameUrl: `${PAGES}unreachable.html?reason=x`, isMainFrame: true }, ours, PAGES)).toBe(true)
  })

  it('is ignored from the server, another file, or another window', () => {
    expect(isLocalSender({ webContentsId: 7, frameUrl: `${SERVER}/`, isMainFrame: true }, ours, PAGES)).toBe(false)
    expect(isLocalSender({ webContentsId: 7, frameUrl: 'file:///tmp/evil.html', isMainFrame: true }, ours, PAGES)).toBe(false)
    expect(isLocalSender({ webContentsId: 3, frameUrl: `${PAGES}setup.html`, isMainFrame: true }, ours, PAGES)).toBe(false)
    expect(isLocalSender({ webContentsId: 7, frameUrl: `${PAGES}setup.html`, isMainFrame: false }, ours, PAGES)).toBe(false)
  })
})

describe('a local page path that climbs out of the pages directory', () => {
  it('is ignored', () => {
    const ours = new Set([7])
    expect(
      isLocalSender({ webContentsId: 7, frameUrl: `${PAGES}../../evil.html`, isMainFrame: true }, ours, PAGES),
    ).toBe(false)
  })
})
