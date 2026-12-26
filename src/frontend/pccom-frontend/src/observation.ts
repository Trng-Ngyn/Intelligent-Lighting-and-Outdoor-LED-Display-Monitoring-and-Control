import type { Asset, Sample } from './api'

export const stateLabels = {
  online: 'Online',
  degraded: 'Degraded · Có lỗi',
  offline: 'Offline · Mất kết nối',
  never: 'Chưa có bản tin',
  unknown: 'Chưa rõ',
}

export function displayState(asset: Asset) {
  // The API also uses offline for registered devices without any telemetry.
  return asset.status === 'offline' && !asset.last_seen ? 'never' : asset.status
}

export function isDemo(asset: Asset) {
  // The current assets endpoint doesn't include is_demo. Match the explicit W5 fixture markers only.
  return asset.is_demo ?? (asset.model === 'W5-TEST' && !!asset.location_name?.startsWith('DEMO · '))
}

const clock = new Intl.DateTimeFormat('vi-VN', {
  day: '2-digit',
  month: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  timeZone: 'Asia/Ho_Chi_Minh',
})
export function localTime(value: number | string | null) {
  const ms = typeof value === 'string' ? Date.parse(value) : value
  return ms != null && Number.isFinite(ms) ? clock.format(ms) : '—'
}

export type Hours = 1 | 6 | 24
export const stepSeconds = (hours: Hours) => (hours === 1 ? 60 : 300)

/** Use the request window, not the min/max of the received timestamps.
 * BETWEEN includes both partial edge buckets. A missing interval is not zero. */
export function timeline(samples: Sample[], hours: Hours, end: number) {
  const step = stepSeconds(hours) * 1000
  const first = Math.floor((end - hours * 3600000) / step) * step
  const byTime = new Map(samples.map((s) => [Date.parse(s.bucket), s]))
  const points = Array.from({ length: (hours * 3600000) / step + 1 }, (_, index) => {
    const t = first + index * step
    return (
      byTime.get(t) ?? {
        bucket: new Date(t).toISOString(),
        power_kw: null,
        energy_kwh: null,
        power_assets: 0,
        energy_assets: 0,
      }
    )
  })
  const power = points.filter((p) => p.power_kw != null)
  const energy = points.filter((p) => p.energy_kwh != null)
  return {
    points,
    latest: points.at(-1)!,
    powerCount: power.length,
    energyCount: energy.length,
    total: energy.length ? energy.reduce((sum, s) => sum + s.energy_kwh!, 0) : null,
    hasData: !!(power.length || energy.length),
  }
}
