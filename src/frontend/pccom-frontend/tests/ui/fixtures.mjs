import { expect, test as base } from '@playwright/test'

const lighting = {
  tenant_id: 'tenant',
  site_id: 'site-a',
  kind: 'lighting',
  status: 'online',
  asset_code: 'ĐÈN-01',
  asset_id: 'light-1',
  location_name: 'Đường nội bộ',
  latitude: 16.0678,
  longitude: 108.224,
  brightness: 60,
  power_w: 24,
  heartbeat_s: 5,
  circuit_code: 'Mạch 01',
  circuit_id: 'C1',
  last_seen: new Date().toISOString(),
}
const led = {
  ...lighting,
  kind: 'led',
  asset_id: 'screen-1',
  asset_code: 'LED-01',
  location_name: 'Cổng chính',
  brightness: 75,
  power_w: 165,
}
export const broadcast = {
  broadcastId: 'b1',
  tenantId: 'tenant',
  siteId: 'site-a',
  status: 'active',
  severity: 'CRITICAL',
  title: 'Diễn tập nội bộ',
  message: 'Di chuyển theo hướng dẫn của nhân viên.',
  remainingTtlSeconds: 500,
  ttlSeconds: 900,
  targets: [{ assetId: 'screen-1', state: 'queued' }],
}

function initialState(baseURL) {
  return {
    devices: [
      lighting,
      {
        ...lighting,
        asset_id: 'light-2',
        asset_code: 'W5_LIGHT_002',
        location_name: 'DEMO · W5_LIGHT_002',
        model: 'W5-TEST',
        status: 'offline',
        latitude: 16.0684,
        longitude: 108.2251,
        last_seen: null,
        brightness: null,
        power_w: null,
      },
      led,
    ],
    roles: ['ADMIN'],
    emergency: [],
    series: true,
    mediaRequests: 0,
    writes: [],
    samples: [],
    error: '',
    badImage: false,
    requests: [],
    errors: [],
    content: {
      contentId: 'p1',
      title: 'Hướng dẫn giao thông',
      version: 1,
      status: 'draft',
      authorId: 'self',
      targetIds: ['screen-1'],
      startAt: '2026-12-26T01:00:00Z',
      endAt: '2027-01-02T01:00:00Z',
      playlistItems: [
        { title: 'Sơ đồ lối ra', mediaType: 'image/png', mediaUri: baseURL + '/local.png' },
        { title: 'Nội dung thứ hai', mediaType: 'video/webm', mediaUri: baseURL + '/local.webm' },
      ],
    },
  }
}

export const test = base.extend({
  state: [
    async ({ page, baseURL }, use) => {
      const state = initialState(baseURL)
      page.on('pageerror', (error) => state.errors.push(error.message))
      await page.route('**/*', async (route) => {
        const req = route.request()
        const url = new URL(req.url())
        if (url.hostname === 'tile.openstreetmap.org') {
          return route.fulfill({
            contentType: 'image/svg+xml',
            body: '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#243955"/></svg>',
          })
        }
        if (url.origin !== baseURL) {
          state.errors.push('Unexpected external request: ' + url.origin)
          return route.abort()
        }
        if (url.pathname === '/local.png') {
          state.mediaRequests++
          if (state.badImage) return route.fulfill({ contentType: 'image/png', body: 'invalid' })
          return route.fulfill({
            contentType: 'image/png',
            body: Buffer.from(
              'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=',
              'base64',
            ),
          })
        }
        if (url.pathname === '/local.webm') {
          state.mediaRequests++
          return route.fulfill({ contentType: 'video/webm', body: state.video ?? 'invalid' })
        }
        if (!url.pathname.startsWith('/api/')) return route.continue()
        const path = url.pathname.slice('/api/v1/'.length)
        const respond = (json) => route.fulfill({ json })
        state.requests.push(path)
        if (path === 'auth/login') return respond({ access_token: 'local', refresh_token: 'local' })
        if (path === 'auth/me')
          return respond({
            roles: state.roles,
            user_id: 'self',
            username: 'local',
            mfa_enabled: true,
            permissions: ['audit:read'],
            scopes: ['site-a', 'site-b'].map((site_id) => ({ site_id, tenant_id: 'tenant', roles: state.roles })),
          })
        if (path === 'auth/logout') return respond({})
        if (req.method() !== 'GET') {
          state.writes.push(path)
          return route.fulfill({ status: 403, json: { detail: 'Unexpected action' } })
        }
        if (state.error === path) return route.fulfill({ status: 503, json: { detail: 'Tạm mất kết nối' } })
        if (path === 'assets') return respond({ items: state.devices, total: state.devices.length })
        if (path === 'alerts') return respond({ items: [] })
        if (path === 'emergency/broadcast')
          return respond({ items: state.emergency.filter((e) => e.siteId === req.headers()['x-site-id']) })
        if (path === 'content') return respond({ items: [state.content], total: 1 })
        if (path === 'content/p1') return respond(state.content)
        if (path === 'audit-events') return respond([])
        if (path === 'analytics/telemetry/operations-series') {
          const step = Number(url.searchParams.get('bucket_s')) * 1000
          const end = Math.floor(Date.parse(url.searchParams.get('end_time')) / step) * step
          state.samples.push(Object.fromEntries(url.searchParams))
          const items = Array.from({ length: 32 }, (_, i) => ({
            bucket: new Date(end - (31 - i) * step).toISOString(),
            power_kw: (20 + (i % 8)) / 1000,
            energy_kwh: i === 31 ? 0 : 0.001,
            power_assets: 1,
            energy_assets: 1,
          })).filter((_, i) => i !== 28)
          return respond({ items: state.series ? items : [] })
        }
        state.errors.push('Unhandled route: ' + path)
        return route.fulfill({ status: 404, json: {} })
      })
      await use(state)
      expect(state.writes).toEqual([])
      expect(state.errors).toEqual([])
    },
    { auto: true },
  ],
})

// Tab through the actual document. Never use locator.focus() to skip a keyboard barrier.
export async function tabTo(page, element, direction = 'Tab') {
  await expect(element).toBeVisible()
  for (let i = 0; i < 65; i++) {
    if (await element.evaluate((el) => el === document.activeElement)) {
      await expect(element).toBeInViewport()
      const outline = await element.evaluate((el) => getComputedStyle(el).outlineStyle)
      expect(outline).not.toBe('none')
      return
    }
    await page.keyboard.press(direction)
  }
  throw new Error('Cannot reach ' + element + ' with ' + direction)
}

export async function login(page, path = '/') {
  await page.goto(path)
  await tabTo(page, page.getByLabel('Tài khoản'))
  await page.keyboard.type('local')
  await page.keyboard.press('Tab')
  await page.keyboard.type('only-for-tests')
  await page.keyboard.press('Enter')
  await expect(page.locator('.top .good')).toBeVisible()
}

export async function navigate(page, path) {
  const link = page.locator('nav a[href="' + path + '"]')
  await tabTo(page, link, 'Shift+Tab')
  await page.keyboard.press('Enter')
  await expect(link).toHaveAttribute('aria-current', 'page')
  await expect(page.locator('main')).toBeFocused()
}
