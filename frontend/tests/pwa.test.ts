// FORK: the app can be installed from the iPhone home screen.
import { describe, expect, it } from 'vitest'
import manifest from '@/app/manifest'
import { config } from '@/middleware'

const matches = (path: string) =>
  config.matcher.some((m) => typeof m === 'string' && new RegExp(`^${m.replace('/:path*', '/.*')}$`).test(path))

describe('the web app manifest', () => {
  it('opens the dashboard full screen', () => {
    const m = manifest()
    expect(m.display).toBe('standalone')
    expect(m.start_url).toBe('/dashboard')
    expect(m.icons?.map((i) => i.sizes)).toEqual(['192x192', '512x512'])
  })

  it('and its icons are there without a login', () => {
    for (const path of ['/manifest.webmanifest', '/icon-192.png', '/apple-touch-icon.png']) {
      expect(matches(path)).toBe(false)
    }
    expect(matches('/dashboard')).toBe(true)
  })
})
