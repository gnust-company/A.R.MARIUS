import { describe, expect, it } from 'vitest'
import { decideNavigation, isPermissionAllowed } from '../src/main/navigation'

const SERVER = 'https://armarius.example.com'

describe('where the main window may go', () => {
  it('follows pages on the server', () => {
    expect(decideNavigation('https://armarius.example.com/w/1/agents', SERVER)).toBe('allow')
    expect(decideNavigation('https://armarius.example.com', SERVER)).toBe('allow')
  })

  it('sends other web pages to the system browser', () => {
    expect(decideNavigation('https://github.com/x', SERVER)).toBe('external')
    expect(decideNavigation('http://armarius.example.com/', SERVER)).toBe('external')
    expect(decideNavigation('https://armarius.example.com:8443/', SERVER)).toBe('external')
    expect(decideNavigation('https://armarius.example.com.evil.test/', SERVER)).toBe('external')
  })

  it('never goes to a local file, a script or another scheme', () => {
    for (const url of [
      'file:///etc/passwd',
      'javascript:alert(1)',
      'data:text/html,<script>1</script>',
      'armarius://open',
      'chrome://settings',
      'not a url',
    ]) {
      expect(decideNavigation(url, SERVER), url).toBe('deny')
    }
  })

  it('with no server saved, nothing is followed inside the window', () => {
    expect(decideNavigation('https://armarius.example.com/', null)).toBe('external')
  })
})

describe('permissions', () => {
  it('grants notifications and writing to the clipboard to the server only', () => {
    expect(isPermissionAllowed('notifications', `${SERVER}/x`, SERVER)).toBe(true)
    expect(isPermissionAllowed('clipboard-sanitized-write', `${SERVER}/`, SERVER)).toBe(true)
    expect(isPermissionAllowed('notifications', 'https://evil.test/', SERVER)).toBe(false)
  })

  it('refuses everything else', () => {
    for (const permission of ['media', 'geolocation', 'clipboard-read', 'openExternal', 'fileSystem']) {
      expect(isPermissionAllowed(permission, `${SERVER}/`, SERVER), permission).toBe(false)
    }
  })
})
