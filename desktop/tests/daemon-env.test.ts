import { describe, expect, it } from 'vitest'
import { daemonEnv } from '../src/main/daemon/env'

describe('the environment the daemon gets', () => {
  it('fills SHELL from the account when the app was opened without it (FR-015)', () => {
    expect(daemonEnv({ PATH: '/usr/bin:/bin' }, '/bin/zsh').SHELL).toBe('/bin/zsh')
    expect(daemonEnv({ PATH: '/usr/bin', SHELL: '' }, '/bin/zsh').SHELL).toBe('/bin/zsh')
  })

  it('keeps a SHELL that is already there', () => {
    expect(daemonEnv({ SHELL: '/bin/bash' }, '/bin/zsh').SHELL).toBe('/bin/bash')
  })

  it('takes out what points into the AppImage mount, and Electron\'s own variables', () => {
    const env = daemonEnv(
      {
        APPDIR: '/tmp/.mount_ArmXYZ',
        APPIMAGE: '/home/u/Armarius.AppImage',
        PATH: '/tmp/.mount_ArmXYZ/usr/bin:/home/u/.local/bin:/usr/bin',
        LD_LIBRARY_PATH: '/tmp/.mount_ArmXYZ/usr/lib',
        ELECTRON_RUN_AS_NODE: '1',
        HOME: '/home/u',
      },
      null,
    )
    expect(env).toEqual({ PATH: '/home/u/.local/bin:/usr/bin', HOME: '/home/u' })
  })

  it('drops any other variable pointing into the mount, whatever it is called', () => {
    const env = daemonEnv(
      {
        APPDIR: '/tmp/.mount_ArmXYZ',
        GDK_PIXBUF_MODULE_FILE: '/tmp/.mount_ArmXYZ/usr/lib/loaders.cache',
        FONTCONFIG_PATH: '/tmp/.mount_ArmXYZ/etc/fonts',
        XDG_DATA_DIRS: '/tmp/.mount_ArmXYZ/usr/share:/usr/share',
        TMPDIR: '/tmp',
      },
      null,
    )
    expect(env).toEqual({ XDG_DATA_DIRS: '/usr/share', TMPDIR: '/tmp' })
  })
})
