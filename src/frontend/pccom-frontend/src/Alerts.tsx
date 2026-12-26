import { useMemo, useState } from 'react'
import { errorText } from './api'
import type { Asset } from './api'
import { FAULTS, FAULT_CODES, countActiveByFault, isActive, sortAlerts } from './alertModel'
import type { AlertItem, AlertStatus, Severity } from './alertModel'

export type AlertsFeed = {
  alerts?: AlertItem[]
  error: unknown
  isPending: boolean
  isFetching: boolean
  updatedAt: number
  refetch: () => void
  /** Backend trả 404/405/501: endpoint chưa tồn tại. */
  notImplemented: boolean
  path: string
}

const severityLabel: Record<Severity, string> = { critical: 'Nghiêm trọng', high: 'Cao', warning: 'Cảnh báo', info: 'Thông tin' }
const statusLabel: Record<AlertStatus, string> = { open: 'Mới', acknowledged: 'Đã xác nhận', resolved: 'Đã xử lý' }

function formatTime(value: string | null) {
  const t = value ? Date.parse(value) : NaN
  return Number.isNaN(t) ? '—' : new Date(t).toLocaleString('vi-VN')
}

export default function Alerts({ assets, feed }: { assets: Asset[]; feed: AlertsFeed }) {
  const [view, setView] = useState<'active' | 'resolved' | 'all'>('active')
  const [fault, setFault] = useState('')
  const [search, setSearch] = useState('')

  const byAsset = useMemo(() => new Map(assets.map(a => [a.asset_id, a])), [assets])
  const loaded = feed.alerts !== undefined
  const alerts = useMemo(() => feed.alerts ?? [], [feed.alerts])
  const counts = useMemo(() => countActiveByFault(alerts), [alerts])

  const rows = useMemo(() => {
    const text = search.trim().toLowerCase()
    return sortAlerts(alerts.filter(a => {
      if (view === 'active' && !isActive(a)) return false
      if (view === 'resolved' && isActive(a)) return false
      if (fault && (a.fault_code ?? a.raw_fault) !== fault) return false
      if (!text) return true
      const asset = a.asset_id ? byAsset.get(a.asset_id) : undefined
      return `${asset?.asset_code ?? ''} ${asset?.location_name ?? ''} ${a.device_id ?? ''} ${a.raw_fault} ${a.message ?? ''}`.toLowerCase().includes(text)
    }))
  }, [alerts, byAsset, view, fault, search])

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">GIÁM SÁT THIẾT BỊ</p>
          <h2>Cảnh báo dị thường F01–F04</h2>
        </div>
        <div className="controls">
          <span className="muted">Cập nhật: {feed.updatedAt ? new Date(feed.updatedAt).toLocaleTimeString('vi-VN') : '—'}</span>
          <button onClick={() => !feed.isFetching && feed.refetch()} aria-disabled={feed.isFetching} aria-label="Làm mới cảnh báo" >Làm mới</button>
        </div>
      </div>

      {feed.notImplemented && (
        <div role="alert" className="notice error">
          <span>
            Backend Staging chưa có API cảnh báo AI (<code>GET {feed.path}</code> trả 404/405/501), nên chưa có cảnh báo nào để hiển thị.
          </span>
        </div>
      )}
      {!feed.notImplemented && !!feed.error && (
        <div role="alert" className="notice error"><span>Không tải được cảnh báo: {errorText(feed.error)}</span></div>
      )}
      {feed.isPending && !feed.error && <div role="status" className="notice">Đang truy vấn cảnh báo từ backend…</div>}

      <div className="fault-grid">
        {FAULT_CODES.map(code => (
          <div className="panel" key={code}>
            <p className="muted"><strong>{code}</strong> · {FAULTS[code].label}</p>
            <strong className={`big ${loaded && counts[code] > 0 ? 'bad' : ''}`}>{loaded ? counts[code] : '—'}</strong>
            <small className="muted block">{FAULTS[code].rule}</small>
          </div>
        ))}
      </div>

      <div className="panel">
        <div className="controls">
          <label className="filter">Trạng thái cảnh báo<select aria-label="Trạng thái cảnh báo" value={view} onChange={e => setView(e.target.value as typeof view)}>
            <option value="active">Đang hiệu lực</option>
            <option value="resolved">Đã xử lý</option>
            <option value="all">Tất cả</option>
          </select></label>
          <label className="filter">Loại lỗi<select aria-label="Loại lỗi" value={fault} onChange={e => setFault(e.target.value)}>
            <option value="">Tất cả loại (F01–F04)</option>
            {FAULT_CODES.map(code => <option key={code} value={code}>{code} · {FAULTS[code].label}</option>)}
          </select></label>
          <label className="filter">Tìm cảnh báo<input aria-label="Tìm cảnh báo" placeholder="Tìm mã đèn, vị trí, nội dung…" value={search} onChange={e => setSearch(e.target.value)} /></label>
          <span className="muted">{loaded ? `${rows.length}/${alerts.length} cảnh báo` : ''}</span>
        </div>
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Chi tiết cảnh báo">
          <table>
            <thead>
              <tr><th>Phát hiện lúc</th><th>Cột đèn</th><th>Loại lỗi</th><th>Mức độ</th><th>Trạng thái</th><th>Độ tin cậy</th><th>Mô hình</th><th>Chi tiết</th></tr>
            </thead>
            <tbody>
              {rows.map(a => {
                const asset = a.asset_id ? byAsset.get(a.asset_id) : undefined
                return (
                  <tr key={a.alert_id}>
                    <td>{formatTime(a.detected_at)}{a.resolved_at && <small className="block muted">Xử lý: {formatTime(a.resolved_at)}</small>}</td>
                    <td>
                      <strong>{asset?.asset_code ?? (a.device_id || a.asset_id?.slice(0, 8) || '—')}</strong>
                      <small className="block muted">{asset?.location_name ?? (asset ? '—' : 'Không có trong danh sách đèn')}</small>
                    </td>
                    <td>
                      <strong>{a.fault_code ?? (a.raw_fault || '—')}</strong>
                      <small className="block muted">{a.fault_code ? FAULTS[a.fault_code].label : 'Mã lỗi ngoài danh mục F01–F04'}</small>
                    </td>
                    <td>{a.severity ? <span className={`badge ${a.severity}`}>{severityLabel[a.severity]}</span> : '—'}</td>
                    <td><span className={`badge ${a.status === 'resolved' ? 'resolved' : ''}`}>{statusLabel[a.status]}</span></td>
                    <td>{a.confidence == null ? '—' : `${(a.confidence * 100).toFixed(0)}%`}</td>
                    <td>{a.model_version ?? '—'}</td>
                    <td>{a.message ?? '—'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          {loaded && !rows.length && <p className="muted">{alerts.length ? 'Không có cảnh báo khớp bộ lọc.' : 'AI Inference Service chưa ghi nhận cảnh báo nào.'}</p>}
          {!loaded && !feed.isPending && <p className="muted">Chưa có dữ liệu cảnh báo.</p>}
        </div>
      </div>
    </section>
  )
}
