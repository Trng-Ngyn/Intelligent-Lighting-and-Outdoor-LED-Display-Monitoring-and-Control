import { expect } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { broadcast, login, navigate, tabTo, test } from './fixtures.mjs'

const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
async function check(page, view) {
  const { violations } = await new AxeBuilder({ page }).withTags(tags).analyze()
  const failures = violations.map((v) => [v.id, v.nodes.map((n) => [n.target, n.failureSummary])])
  expect.soft(failures, view).toEqual([])
  expect.soft(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), view).toBe(true)
}

test('WCAG tagged rules · sign-in, nine routes, LED preview, alert and dialog', async ({ page, state }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Đăng nhập' })).toBeVisible()
  await check(page, 'login')
  await login(page)
  await expect(page.locator('.recharts-wrapper')).toHaveCount(2)
  await check(page, 'overview')
  for (const path of ['/gis', '/dimming', '/energy', '/alerts', '/led', '/diagnostics', '/audit', '/emergency']) {
    await page.locator('nav a[href="' + path + '"]').click()
    await expect(page.locator('main h2').first()).toBeVisible()
    if (path === '/energy') await page.locator('summary').click()
    if (path === '/led') {
      await page.locator('.playlist-item').first().click()
      await page.getByRole('button', { name: 'Tải bản xem trước' }).click()
      await expect(page.locator('figure img')).toBeVisible()
    }
    if (path === '/diagnostics') {
      await page.getByRole('button', { name: 'Chạy kiểm tra' }).click()
      await expect(page.locator('textarea.report')).toBeVisible()
    }
    await check(page, path)
  }
  await page.getByRole('button', { name: /Kích hoạt/ }).click()
  await check(page, 'trigger dialog')
  await page.keyboard.press('Escape')
  state.emergency = [broadcast]
  await page.getByRole('button', { name: 'Làm mới', exact: true }).click()
  await expect(page.locator('.emergency-banner')).toBeVisible()
  await check(page, 'active emergency')
  await page.getByRole('button', { name: 'Hủy phát khẩn cấp', exact: true }).click()
  await check(page, 'cancel dialog')
})

test('Keyboard · skip link, main landmark, stable focus during polling, GIS and dimming', async ({ page }) => {
  await login(page)
  await tabTo(page, page.locator('.skip'), 'Shift+Tab')
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toBeFocused()
  await navigate(page, '/gis')
  const input = page.getByRole('textbox', { name: 'Tìm cột đèn' })
  await tabTo(page, input)
  await page.keyboard.type('-01')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await page.waitForResponse((r) => r.url().includes('/api/v1/assets?'))
  await expect(input).toBeFocused()
  await tabTo(page, page.getByRole('link', { name: /Đi tới danh sách/ }))
  await page.keyboard.press('Enter')
  await expect(page.locator('#devices')).toBeFocused()
  await tabTo(page, page.getByRole('link', { name: /Điều khiển ĐÈN/ }))
  await page.keyboard.press('Enter')
  await expect(page.locator('main select')).toHaveValue('tenant/site-a/light-1')
  const slider = page.getByRole('slider', { name: 'Mức độ sáng yêu cầu' })
  await tabTo(page, slider)
  await page.keyboard.press('ArrowRight')
  await expect(slider).toHaveValue('61')
  await tabTo(page, page.getByRole('button', { name: 'Áp dụng độ sáng' }))
  page.once('dialog', (d) => d.dismiss())
  await page.keyboard.press('Enter')
  await expect(page.getByText('Chưa gửi lệnh.')).toBeVisible()
})
