import { expect } from '@playwright/test'
import { broadcast, login, navigate, tabTo, test } from './fixtures.mjs'

test('Observation · W5 DEMO before the first message and no 0 kWh substitution', async ({ page, state }) => {
  state.devices = state.devices.map((a) => ({
    ...a,
    model: 'W5-TEST',
    location_name: 'DEMO · ' + a.asset_code,
    last_seen: null,
    status: 'offline',
    brightness: null,
    power_w: null,
  }))
  state.series = false
  await login(page)
  await expect(page.getByText('3 thiết bị DEMO')).toBeVisible()
  await expect(page.locator('.pilot-list .never')).toHaveCount(3)
  await expect(page.locator('.metric').filter({ hasText: 'Mất kết nối' }).locator('strong')).toHaveText('0')
  await expect(page.getByText(/Chưa có số đo/)).toBeVisible()
  await expect(page.locator('.plot-grid .big')).toHaveText(['—', '—'])
  await expect(page.locator('.recharts-wrapper')).toHaveCount(0)
  await navigate(page, '/gis')
  await tabTo(page, page.getByRole('combobox', { name: 'Trạng thái' }))
  await page.keyboard.press('End')
  await page.keyboard.press('ArrowUp')
  await expect(page.locator('tbody .never')).toHaveCount(2)
})

test('Energy · keyboard filters, actual zero, empty buckets and 24 h detail', async ({ page, state }) => {
  await login(page, '/energy')
  await expect(page.locator('.plot-grid .good')).toHaveText('0.030 kWh')
  const device = page.getByRole('combobox', { name: 'Thiết bị' })
  await tabTo(page, device)
  await page.keyboard.press('ArrowDown')
  await expect.poll(() => state.samples.at(-1)?.asset_id).toBe('light-1')
  await page.keyboard.press('Tab')
  await page.keyboard.press('End')
  await expect.poll(() => state.samples.at(-1)?.bucket_s).toBe('300')
  const params = state.samples.at(-1)
  expect(Date.parse(params.end_time) - Date.parse(params.start_time)).toBe(86400000)
  await tabTo(page, page.locator('.readings summary'))
  await page.keyboard.press('Enter')
  await expect(page.locator('tbody tr')).toHaveCount(289)
  await expect(page.locator('tbody tr').last().locator('td').nth(2)).toHaveText('0')
  await expect(page.locator('tbody tr').nth(285)).toContainText('Thiếu số đo')
  await tabTo(page, page.getByRole('region', { name: 'Số đo theo thời gian' }))
  await page.keyboard.press('End')
  await expect.poll(() => page.locator('.readings .table-wrap').evaluate((el) => el.scrollTop)).toBeGreaterThan(0)
})

test('Emergency · focus trap, error focus, Escape and restoration without a broadcast', async ({ page }) => {
  await login(page, '/emergency')
  const trigger = page.getByRole('button', { name: /Kích hoạt/ })
  await expect(trigger).toBeEnabled()
  await tabTo(page, trigger)
  await page.keyboard.press('Space')
  const dialog = page.getByRole('dialog', { name: 'Phát khẩn cấp lên màn hình LED' })
  const first = dialog.locator('input').first()
  const send = dialog.getByRole('button', { name: 'PHÁT KHẨN CẤP NGAY' })
  await expect(first).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(send).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(first).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await page.keyboard.press('Enter')
  await expect(first).toBeFocused()
  await expect(first).toHaveAttribute('aria-invalid', 'true')
  await expect(first).toHaveAccessibleDescription(/Nhập tiêu đề/)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await expect(trigger).toBeFocused()
})

test('Emergency · site-specific link, expiry waits for server, no timer in announcement', async ({
  page,
  state,
}) => {
  state.devices.push({ ...state.devices.at(-1), site_id: 'site-b', asset_code: 'LED-02', asset_id: 'screen-2' })
  state.emergency = [
    {
      ...broadcast,
      siteId: 'site-b',
      remainingTtlSeconds: 0,
      targets: [{ assetId: 'screen-2', state: 'queued' }],
    },
  ]
  await login(page)
  await expect(page.locator('.emergency-banner')).toContainText('Chờ máy chủ xác nhận')
  await expect(page.locator('[role=alert] [role=timer]')).toHaveCount(0)
  const details = page.getByRole('link', { name: /Chi tiết Diễn tập/ })
  await tabTo(page, details)
  await page.keyboard.press('Enter')
  await expect(page.locator('.emergency-active tbody')).toContainText('LED-02')
  const cancel = page.getByRole('button', { name: 'Hủy phát khẩn cấp', exact: true })
  await tabTo(page, cancel)
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Lý do hủy')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(cancel).toBeFocused()
  state.emergency = [{ ...state.emergency[0], status: 'expired' }]
  await expect(page.locator('.emergency-banner')).toHaveCount(0)
  await expect(page.locator('.emergency-active')).toHaveCount(0)
})

test('LED · on-demand preview, retry, accessible caption and source reset', async ({ page, state }) => {
  state.badImage = true
  await login(page, '/led')
  await tabTo(page, page.locator('.playlist-item'))
  await page.keyboard.press('Enter')
  await expect(page.locator('#led-details')).toBeFocused()
  const open = page.getByRole('button', { name: 'Tải bản xem trước' })
  await tabTo(page, open)
  expect(state.mediaRequests).toBe(0)
  await page.keyboard.press('Enter')
  const retry = page.getByRole('button', { name: 'Thử tải lại' })
  await expect(retry).toBeFocused()
  state.badImage = false
  await page.keyboard.press('Space')
  await expect(page.getByRole('img', { name: 'Ảnh LED · Sơ đồ lối ra' })).toBeVisible()
  await tabTo(page, page.getByRole('combobox', { name: 'Danh sách phát' }), 'Shift+Tab')
  await page.keyboard.press('ArrowDown')
  await expect(page.locator('figure img,figure video')).toHaveCount(0)
  await expect(open).toBeVisible()
  expect(state.mediaRequests).toBe(2)
})

test('Dimming · an API failure locks the slider and retains the last known state', async ({ page, state }) => {
  await login(page, '/dimming?asset=tenant%2Fsite-a%2Flight-1')
  const slider = page.getByRole('slider')
  await expect(slider).toBeEnabled()
  state.error = 'assets'
  await page.getByRole('button', { name: 'Làm mới thiết bị' }).click()
  await expect(slider).toBeDisabled()
  await expect(page.getByText(/khóa điều khiển/)).toBeVisible()
  await expect(page.locator('tbody')).toContainText('ĐÈN-01')
  state.error = ''
  await page.getByRole('button', { name: 'Thử lại' }).click()
  await expect(slider).toBeEnabled()
})

test('Reflow · 320, 390, 1024 and 1440px with a long emergency message and reduced motion', async ({
  page,
  state,
}) => {
  state.emergency = [{ ...broadcast, message: 'A'.repeat(200) }]
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await login(page)
  for (const width of [320, 390, 1024, 1440]) {
    await page.setViewportSize({ width, height: 800 })
    for (const path of ['/', '/gis', '/energy', '/led', '/emergency']) {
      await page.locator('nav a[href="' + path + '"]').click()
      if (path === '/led') await page.locator('.playlist-item').click()
      if (path === '/energy') await page.locator('.readings summary').click()
      if (path === '/emergency') await expect(page.locator('.emergency-active')).toBeVisible()
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(true)))),
      )
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
        path + ' @ ' + width,
      ).toBeLessThanOrEqual(width + 1)
      expect(
        await page
          .locator('.emergency-text')
          .evaluateAll((nodes) =>
            nodes.every(
              (n) =>
                n.scrollHeight <= n.clientHeight + 1 ||
                n.parentElement.scrollHeight <= n.parentElement.clientHeight + 1,
            ),
          ),
      ).toBe(true)
    }
  }
})

test('LED · local WebM preview loads on demand, stays paused and can be closed from the keyboard', async ({
  page,
  state,
}) => {
  await login(page, '/led')
  // One second of solid blue, silent VP8. Recreate with ffmpeg using
  // -f lavfi -i "color=c=0x183553:s=160x90:d=1:r=2" -an -c:v libvpx -b:v 10k sample.webm
  state.video = Buffer.from(
    `
GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAHzEU2bdLpNu4tTq4QVSalmU6yBoU27i1Or
hBZUrmtTrIHGTbuMU6uEElTDZ1OsggETTbuMU6uEHFO7a1OsggHd7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmoCrX
sYMPQkBNgIRMYXZmV0GETGF2ZkSJiECPQAAAAAAAFlSua8iuAQAAAAAAAD/XgQFzxYgAAAAAAAAAAZyBACK1nIN1bmSIgQCG
hVZfVlA4g4EBI+ODhB3NZQDgkLCBoLqBWpqBAlWwhFW5gQESVMNn0HNzzWPAi2PFiAAAAAAAAAABZ8iYRaOHRU5DT0RFUkSH
i0xhdmMgbGlidnB4Z8ihRaOIRFVSQVRJT05Eh5MwMDowMDowMS4wMDAwMDAwMDAAH0O2dfDngQCj0YEAAIDwBQCdASqgAFoA
AEcIhYWIhYSIAgICdaoD+AIGmhPghqqTXcQ6qk13EOqpNdxDqqTXcQ6qk13EGAD+/tzw//OJY6nd3Z//MEr8g3XIAKOYgQH0
ABECAAEQEAAYABhYL/QACICBAAAAHFO7a5G7j7OBALeK94EB8YIBaPCBAw==
  `,
    'base64',
  )
  await tabTo(page, page.locator('.playlist-item'))
  await page.keyboard.press('Enter')
  await tabTo(page, page.getByRole('combobox', { name: 'Danh sách phát' }))
  await page.keyboard.press('ArrowDown')
  await tabTo(page, page.getByRole('button', { name: 'Tải bản xem trước' }))
  expect(state.mediaRequests).toBe(0)
  await page.keyboard.press('Enter')
  const video = page.locator('video')
  await expect(video).toHaveAccessibleName(/Nội dung thứ hai/)
  await expect.poll(() => video.evaluate((el) => el.readyState)).toBeGreaterThanOrEqual(1)
  expect(await video.evaluate((el) => el.controls && el.paused && el.muted && !el.autoplay)).toBe(true)
  await page.keyboard.press('Tab')
  await expect(video).toBeFocused()
  await tabTo(page, page.getByRole('button', { name: 'Đóng xem trước' }), 'Shift+Tab')
  await page.keyboard.press('Enter')
  await expect(video).toHaveCount(0)
})

test('Emergency · server unavailable, last warning persists until a successful read', async ({ page, state }) => {
  state.emergency = [broadcast]
  await login(page, '/emergency')
  await expect(page.locator('.emergency-banner')).toContainText(broadcast.message)
  state.error = 'emergency/broadcast'
  await page.getByRole('button', { name: 'Làm mới', exact: true }).click()
  await expect(page.locator('.emergency-banner')).toContainText('dữ liệu cũ')
  await expect(page.locator('.emergency-banner')).toContainText(broadcast.message)
  await expect(page.getByRole('button', { name: /Kích hoạt/ })).toHaveCount(0)
  state.error = ''
  state.emergency = []
  await page.getByRole('button', { name: 'Làm mới', exact: true }).click()
  await expect(page.locator('.emergency-banner')).toHaveCount(0)
  await expect(page.getByRole('button', { name: /Kích hoạt/ })).toBeEnabled()
})

test('Keyboard · new playlist, validation focus, return to trigger and preview blocked for unsupported URL', async ({
  page,
  state,
}) => {
  state.content.playlistItems[0].mediaUri = 's3://local/test.png'
  await login(page, '/led')
  const trigger = page.getByRole('button', { name: /Tạo nội dung/ })
  await expect(trigger).toBeEnabled()
  await tabTo(page, trigger)
  await page.keyboard.press('Enter')
  const title = page.getByRole('textbox', { name: /^Tiêu đề/ })
  await expect(title).toBeFocused()
  await tabTo(page, page.getByRole('button', { name: 'Tạo bản nháp' }))
  await page.keyboard.press('Enter')
  await expect(title).toBeFocused()
  await expect(title).toHaveAccessibleDescription('Bắt buộc nhập tiêu đề')
  await tabTo(page, page.getByRole('button', { name: 'Hủy', exact: true }))
  await page.keyboard.press('Enter')
  await expect(trigger).toBeFocused()
  await tabTo(page, page.locator('.playlist-item'))
  await page.keyboard.press('Space')
  await expect(page.locator('figure')).toContainText('Cần đường dẫn HTTP hoặc HTTPS')
  await expect(page.locator('figure button')).toHaveCount(0)
  expect(state.mediaRequests).toBe(0)
})

test('Pilot · 50 lights + 2 screens update in place without replacing the map or interrupting input', async ({
  page,
  state,
}) => {
  const first = state.devices[0]
  const screen = state.devices.at(-1)
  state.devices = [
    ...Array.from({ length: 50 }, (_, i) => ({
      ...first,
      asset_id: 'light-' + i,
      asset_code: 'LGT-' + (100 + i),
      latitude: first.latitude + (i % 5) * 0.0005,
      longitude: first.longitude + Math.floor(i / 5) * 0.0005,
    })),
    screen,
    { ...screen, asset_id: 'screen-2', asset_code: 'LED-02' },
  ]
  await login(page)
  const map = page.locator('.leaflet-container')
  await expect(page.locator('.pilot-list li')).toHaveCount(52)
  await expect(page.locator('.leaflet-overlay-pane svg path')).toHaveCount(50)
  const node = await map.elementHandle()
  await page.locator('.pilot-list').evaluate((el) => {
    el.scrollTop = 100
  })
  const refresh = page.getByRole('button', { name: 'Làm mới thiết bị' })
  await tabTo(page, refresh)
  for (let i = 1; i <= 3; i++) {
    const status = i % 2 ? 'degraded' : 'online'
    state.devices[0] = { ...state.devices[0], status }
    await page.keyboard.press('Enter')
    await expect(
      page
        .locator('.pilot-list li')
        .first()
        .locator('.' + status),
    ).toBeVisible()
    await expect(refresh).toBeFocused()
    expect(await map.evaluate((el, original) => el === original, node)).toBe(true)
    expect(await page.locator('.pilot-list').evaluate((el) => el.scrollTop)).toBe(100)
  }
})
