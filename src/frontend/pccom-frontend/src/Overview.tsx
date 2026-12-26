import { Link } from 'react-router-dom'
import {
  Activity,
  ArrowRight,
  Lightbulb,
  Monitor,
  Radio,
  RadioTower,
  TriangleAlert,
  Unplug,
  WifiOff,
} from 'lucide-react'
import type { AlertItem } from './alertModel'
import { assetKey } from './api'
import type { Asset } from './api'
import Energy from './Energy'
import MapView, { Status } from './MapView'
import { displayState, isDemo, localTime } from './observation'

type Props = {
  assets: Asset[]
  screens: Asset[]
  updatedAt: number
  alertCount: number | null
  alertsByAsset?: Map<string, AlertItem[]>
}

export default function Overview({ assets, screens, updatedAt, alertCount, alertsByAsset }: Props) {
  const devices = [...assets, ...screens]
  const demo = devices.filter(isDemo).length
  const counts = { online: 0, degraded: 0, offline: 0, never: 0, unknown: 0 }
  devices.forEach((a) => counts[displayState(a)]++)
  const cards = [
    ['Trực tuyến', counts.online, Radio, 'good'],
    ['Có lỗi', counts.degraded, Unplug, 'bad'],
    ['Mất kết nối', counts.offline, WifiOff, ''],
    ['Chưa có bản tin', counts.never, RadioTower, 'amber'],
    ['Cảnh báo AI', alertCount, TriangleAlert, alertCount ? 'bad' : ''],
  ] as const

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">TRUNG TÂM ĐIỀU HÀNH</p>
          <h2>Tổng quan sa bàn</h2>
          {updatedAt > 0 && (
            <p className="muted">
              {assets.length} đèn đường · {screens.length} màn hình LED
              {counts.unknown > 0 && <> · {counts.unknown} chưa rõ trạng thái</>}
              {demo > 0 && (
                <>
                  {' '}
                  · <strong className="amber">{demo} thiết bị DEMO</strong>
                </>
              )}
            </p>
          )}
        </div>
        <span className="sync">
          <Activity size={16} /> Lần đọc API {localTime(updatedAt || null)} (UTC+7)
        </span>
      </div>
      <div className="metrics">
        {cards.map(([label, count, Icon, color]) => (
          <div className="panel metric" key={label}>
            <span>{label}</span>
            <Icon size={18} className={color} />
            <strong className={'big ' + color}>{updatedAt ? (count ?? '—') : '—'}</strong>
          </div>
        ))}
      </div>
      <div className="pilot-grid">
        <section className="panel">
          <div className="panel-title">
            <h3>Trạng thái thiết bị</h3>
            <span className="muted">{updatedAt ? devices.length : '—'}</span>
          </div>
          <ul className="pilot-list" tabIndex={0} aria-label="Đèn và màn hình LED">
            {devices.map((a) => {
              const led = a.kind === 'led'
              const Icon = led ? Monitor : Lightbulb
              return (
                <li key={assetKey(a)}>
                  <div className="device-line">
                    <Icon aria-hidden size={18} />
                    <strong>
                      <span className="sr-only">{led ? 'Màn hình LED' : 'Đèn đường'} </span>
                      {a.asset_code}
                    </strong>
                    {isDemo(a) && <span className="badge warning">DEMO</span>}
                    <Status asset={a} />
                  </div>
                  <p className="device-line muted">
                    <span>Độ sáng {a.brightness == null ? '—' : a.brightness + '%'}</span>
                    <span>{a.power_w == null ? '—' : a.power_w.toFixed(1)} W</span>
                    {a.fault_code && <strong className="bad">{a.fault_code}</strong>}
                    <span className="received">Nhận lúc {localTime(a.last_seen)}</span>
                  </p>
                </li>
              )
            })}
          </ul>
          {!!updatedAt && !devices.length && (
            <p className="muted">Chưa có đèn hoặc màn hình LED trong phạm vi được cấp.</p>
          )}
          <p className="muted mt-3">Thời gian nhận theo UTC+7. Dấu — biểu thị thiếu dữ liệu.</p>
        </section>
        <section className="panel pilot-map">
          <div className="panel-title">
            <h3>Vị trí cột đèn</h3>
            <Link className="text-link" to="/gis">
              Mở bản đồ GIS <ArrowRight size={15} />
            </Link>
          </div>
          <MapView assets={assets} alertsByAsset={alertsByAsset} />
        </section>
      </div>
      <Energy assets={assets} />
    </section>
  )
}
