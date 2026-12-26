import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:4189'
export default defineConfig({
  testDir: './tests/ui',
  timeout: 45_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL,
    timezoneId: 'Asia/Ho_Chi_Minh',
    locale: 'vi-VN',
    viewport: { width: 1440, height: 960 },
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
    serviceWorkers: 'block',
  },
  webServer: {
    command: 'npm run preview -- --host 127.0.0.1 --port 4189 --strictPort',
    url: baseURL,
    reuseExistingServer: false,
    env: { STAGING_PROXY_TARGET: 'http://127.0.0.1:1' },
  },
})
