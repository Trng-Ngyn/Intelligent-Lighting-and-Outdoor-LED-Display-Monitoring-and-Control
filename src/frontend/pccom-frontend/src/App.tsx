import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { alertsPath, assetKey, clearSession, emergencyPath, errorText, isNotImplemented, listAlerts, listAssets, listEmergencies, listLedScreens, login, scopesOf, setUnauthorizedHandler } from './api'
import type { Asset, User } from './api'
import { groupActiveByAsset, isActive as isAlertActive } from './alertModel'
import type { AlertItem } from './alertModel'
import { isActiveEmergency } from './emergencyModel'
import { diffStatuses } from './statusEvents'
import type { StatusEvent } from './statusEvents'
import MapView, { Status, labels } from './MapView'
import Energy from './Energy'
import Dimming from './Dimming'
import Alerts from './Alerts'
import type { AlertsFeed } from './Alerts'
import DiagnosticsPage from './Diagnostics'
import EmergencyBanner from './EmergencyBanner'
import EmergencyPage from './Emergency'
import type { EmergencyFeed } from './Emergency'
import LedPage from './Led'

const nav = [
  ['/', 'Tổng quan', '01'],
  ['/gis', 'Bản đồ GIS', '02'],
  ['/dimming', 'Điều khiển chiếu sáng', '03'],
  ['/energy', 'Giám sát năng lượng', '04'],
  ['/alerts', 'Cảnh báo AI', '05'],
  ['/led', 'Nội dung LED', '06'],
  ['/emergency', 'Phát khẩn cấp', '07'],
  ['/diagnostics', 'Kiểm tra đồng bộ API', '08'],
]

function Login({ onLogin, expired }: { onLogin: (u: User) => void; expired: boolean }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      onLogin(await login(username, password))
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-shell">
      <form className="panel login" onSubmit={submit}>
        <p className="eyebrow">PCCOM / SMART CITY OPERATIONS</p>
        <h1>Operations Console</h1>
        <p className="muted">Đăng nhập tài khoản Backend Staging</p>
        <label className="field">Tài khoản<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} /></label>
        <label className="field">Mật khẩu<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
        {expired && !error && <p role="alert" className="bad">Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.</p>}
        {error && <p role="alert" className="bad">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Đang đăng nhập…' : 'Đăng nhập'}</button>
        <small className="muted">Không dùng tài khoản mô phỏng. Token lưu trong bộ nhớ phiên.</small>
      </form>
    </div>
  )
}

function AssetTable({ assets }: { assets: Asset[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr><th>Mã đèn</th><th>Vị trí / mạch</th><th>Trạng thái</th><th>Độ sáng</th><th>Công suất (W)</th><th>Telemetry cuối</th></tr>
        </thead>
        <tbody>
          {assets.map(a => (
            <tr key={assetKey(a)}>
              <td><strong>{a.asset_code}</strong><small className="block muted">{a.asset_id.slice(0, 8)}</small></td>
              <td>{a.location_name || '—'}<small className="block muted">{a.circuit_code || 'Chưa gán mạch'}</small></td>
              <td><Status asset={a} />{a.fault_code && a.status === 'fault' && <small className="block bad">{a.fault_code}</small>}</td>
              <td>{a.brightness == null ? '—' : `${a.brightness}%`}</td>
              <td>{a.power_w == null ? '—' : Number(a.power_w).toFixed(1)}</td>
              <td>{a.last_seen ? new Date(a.last_seen).toLocaleString('vi-VN') : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!assets.length && <p className="muted">Không có thiết bị phù hợp.</p>}
    </div>
  )
}

/** Nhật ký đổi trạng thái, suy ra từ chênh lệch giữa các lần polling /assets thật (không có sự kiện giả). */
function StatusFeed({ events }: { events: StatusEvent[] }) {
  return (
    <div className="panel mt-4">
      <h3>Thay đổi trạng thái gần đây</h3>
      {!events.length
        ? <p className="muted">Chưa ghi nhận thay đổi kể từ khi mở trang (cập nhật theo chu kỳ polling 5 giây).</p>
        : <ul className="events">{events.map(ev => (
            <li key={`${ev.key}-${ev.at}-${ev.to}`}>
              <span className="muted">{new Date(ev.at).toLocaleTimeString('vi-VN')}</span>
              <strong>{ev.name}</strong>
              <span className={`status ${ev.from}`}><i />{labels[ev.from]}</span>
              <span className="muted">→</span>
              <span className={`status ${ev.to}`}><i />{labels[ev.to]}</span>
            </li>
          ))}</ul>}
    </div>
  )
}

type AlertMap = Map<string, AlertItem[]>

function GIS({ assets, events, alertsByAsset }: { assets: Asset[]; events: StatusEvent[]; alertsByAsset?: AlertMap }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const filtered = assets.filter(a =>
    (!status || a.status === status) &&
    `${a.asset_code} ${a.location_name || ''} ${a.circuit_code || ''}`.toLowerCase().includes(search.toLowerCase()))

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">GEOGRAPHIC INFORMATION SYSTEM</p>
          <h2>Bản đồ cột đèn Pilot</h2>
        </div>
        <div className="controls">
          <input aria-label="Tìm cột đèn" placeholder="Tìm mã đèn, vị trí…" value={search} onChange={e => setSearch(e.target.value)} />
          <select aria-label="Trạng thái" value={status} onChange={e => setStatus(e.target.value)}>
            <option value="">Tất cả trạng thái</option>
            {Object.entries(labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
      </div>
      <div className="panel"><MapView assets={filtered} alertsByAsset={alertsByAsset} /></div>
      <StatusFeed events={events} />
      <div className="panel mt-4">
        <h3>Danh sách thiết bị ({filtered.length})</h3>
        <AssetTable assets={filtered} />
      </div>
    </section>
  )
}

function Overview({ assets, loaded, alertCount, alertsByAsset }: { assets: Asset[]; loaded: boolean; alertCount: number | null; alertsByAsset?: AlertMap }) {
  const cards = [
    ['Tổng cột đèn', assets.length, ''],
    ['Online', assets.filter(a => a.status === 'online').length, 'good'],
    ['Lỗi', assets.filter(a => a.status === 'fault').length, 'bad'],
    ['Mất kết nối', assets.filter(a => a.status === 'offline').length, 'muted'],
  ] as const

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">PCCOM / TRUNG TÂM ĐIỀU HÀNH</p>
          <h2>Tổng quan vận hành</h2>
        </div>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-4 mb-4">
        {cards.map(([name, value, cls]) => (
          <div className="panel" key={name}>
            <p className="muted">{name}</p>
            <strong className={`big ${cls}`}>{loaded ? value : '—'}</strong>
            <small className="muted block">Thiết bị trong phạm vi API</small>
          </div>
        ))}
        <div className="panel">
          <p className="muted">Cảnh báo AI</p>
          <strong className={`big ${alertCount ? 'bad' : ''}`}>{alertCount == null ? '—' : alertCount}</strong>
          <small className="muted block">{alertCount == null ? 'Chưa có dữ liệu từ API cảnh báo' : 'Đang hiệu lực (F01–F04)'}</small>
        </div>
      </div>
      <div className="panel mb-4">
        <h3>Vị trí và trạng thái Pilot</h3>
        <MapView assets={assets} alertsByAsset={alertsByAsset} />
      </div>
      <Energy assets={assets} />
    </section>
  )
}

function Console({ user, onLogout }: { user: User; onLogout: () => void }) {
  const q = useQuery({ queryKey: ['assets'], queryFn: ({ signal }) => listAssets(signal), refetchInterval: 5000 })
  const assets = q.data || []
  const stale = q.isError || q.isPending || !q.dataUpdatedAt || Date.now() - q.dataUpdatedAt > 15000

  // Cảnh báo AI: poll 10 giây; dừng poll tự động khi backend chưa có endpoint (404/405/501).
  const aq = useQuery({
    queryKey: ['alerts'],
    queryFn: ({ signal }) => listAlerts(signal),
    refetchInterval: query => (isNotImplemented(query.state.error) ? false : 10000),
  })
  const feed: AlertsFeed = {
    alerts: aq.data,
    error: aq.error,
    isPending: aq.isPending,
    isFetching: aq.isFetching,
    updatedAt: aq.dataUpdatedAt,
    refetch: () => { void aq.refetch() },
    notImplemented: isNotImplemented(aq.error),
    path: alertsPath,
  }
  const alertsByAsset = useMemo(() => groupActiveByAsset(aq.data), [aq.data])
  const alertCount = aq.data ? aq.data.filter(isAlertActive).length : null

  // Màn hình LED ngoài trời (kind = led): dùng chung cho trang Nội dung LED và Phát khẩn cấp.
  const lq = useQuery({ queryKey: ['led-screens'], queryFn: ({ signal }) => listLedScreens(signal), refetchInterval: 15000 })
  const screens = useMemo(() => lq.data ?? [], [lq.data])

  // Phát khẩn cấp: poll 10 giây, tăng lên 2 giây khi có lệnh đang phát; dừng khi backend chưa có endpoint.
  const emergencyScopes = useMemo(() => scopesOf([...(q.data ?? []), ...screens]), [q.data, screens])
  const emergencyScopeKey = emergencyScopes.map(sc => `${sc.tenant_id}/${sc.site_id}`).join(',')
  const eq = useQuery({
    queryKey: ['emergency', emergencyScopeKey],
    queryFn: ({ signal }) => listEmergencies(emergencyScopes, signal),
    enabled: emergencyScopes.length > 0,
    refetchInterval: query => (isNotImplemented(query.state.error) ? false : query.state.data?.some(isActiveEmergency) ? 2000 : 10000),
  })
  const emergencyFeed: EmergencyFeed = {
    items: eq.data,
    error: eq.error,
    isPending: eq.isPending,
    isFetching: eq.isFetching,
    updatedAt: eq.dataUpdatedAt,
    refetch: () => { void eq.refetch() },
    notImplemented: isNotImplemented(eq.error),
    path: emergencyPath,
  }
  const activeEmergencies = useMemo(() => (eq.data ?? []).filter(isActiveEmergency), [eq.data])

  // Nhật ký đổi trạng thái: so sánh lần polling trước và sau.
  const [events, setEvents] = useState<StatusEvent[]>([])
  const previous = useRef<Asset[] | undefined>(undefined)
  useEffect(() => {
    if (!q.data) return
    const changed = diffStatuses(previous.current, q.data, q.dataUpdatedAt)
    previous.current = q.data
    if (changed.length) setEvents(old => [...changed, ...old].slice(0, 30))
  }, [q.data, q.dataUpdatedAt])

  return (
    <div className="shell">
      <header className="top">
        <div><strong className="brand">PCCOM</strong><span className="muted product"> SMART CITY OPERATIONS</span></div>
        <div className="top-actions">
          <span className={stale ? 'bad' : 'good'}>{q.isPending ? 'Đang kết nối' : stale ? 'API chưa đồng bộ' : '● API Staging'}</span>
          <span className="muted">{user.roles.join(', ')}</span>
          <button onClick={onLogout}>Đăng xuất</button>
        </div>
      </header>
      <aside>
        <p className="eyebrow">ĐIỀU HÀNH TRUNG TÂM</p>
        {nav.map(([path, label, num]) => (
          <NavLink end={path === '/'} key={path} to={path} className={({ isActive }) => (isActive ? 'nav active' : 'nav')}>
            <span>{num}</span>{label}
            {path === '/alerts' && !!alertCount && <em className="count">{alertCount}</em>}
            {path === '/emergency' && activeEmergencies.length > 0 && <em className="count">{activeEmergencies.length}</em>}
          </NavLink>
        ))}
        <p className="eyebrow mt-6">NGOÀI PHẠM VI W7-FE</p>
        <p className="muted side-note">Lịch chiếu sáng · Hiện trường: chưa có API tương ứng trong gói backend.</p>
      </aside>
      <main>
        <EmergencyBanner active={activeEmergencies} receivedAt={eq.dataUpdatedAt} />
        {q.isError && (
          <div role="alert" className="notice error">
            {errorText(q.error)} {q.data ? '· Đang hiển thị dữ liệu cũ, khóa điều khiển.' : ''}
            <button onClick={() => q.refetch()}>Thử lại</button>
          </div>
        )}
        {q.isPending && <div role="status" className="notice">Đang truy vấn thiết bị từ backend…</div>}
        <Routes>
          <Route index element={<Overview assets={assets} loaded={!!q.data} alertCount={alertCount} alertsByAsset={aq.data ? alertsByAsset : undefined} />} />
          <Route path="gis" element={<GIS assets={assets} events={events} alertsByAsset={aq.data ? alertsByAsset : undefined} />} />
          <Route path="dimming" element={<Dimming assets={assets} allowed={user.roles.some(r => r === 'ADMIN' || r === 'OPERATOR')} stale={stale} />} />
          <Route path="energy" element={<Energy assets={assets} />} />
          <Route path="alerts" element={<Alerts assets={assets} feed={feed} />} />
          <Route path="led" element={<LedPage user={user} screens={screens} activeEmergencies={activeEmergencies} emergencyReceivedAt={eq.dataUpdatedAt} />} />
          <Route path="emergency" element={<EmergencyPage user={user} screens={screens} feed={emergencyFeed} />} />
          <Route path="diagnostics" element={<DiagnosticsPage user={user} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <footer>
          <span>Polling: thiết bị 5 giây · cảnh báo 10 giây · khẩn cấp 2–10 giây · Không sử dụng mock data</span>
          <span>API đồng bộ: {q.dataUpdatedAt ? new Date(q.dataUpdatedAt).toLocaleTimeString('vi-VN') : '—'} <button onClick={() => q.refetch()} disabled={q.isFetching}>Làm mới</button></span>
        </footer>
      </main>
    </div>
  )
}

export default function App() {
  const [user, setUser] = useState<User | null>(null)
  const [expired, setExpired] = useState(false)
  const qc = useQueryClient()

  useEffect(() => {
    setUnauthorizedHandler(() => { qc.clear(); setUser(null); setExpired(true) })
    return () => setUnauthorizedHandler(null)
  }, [qc])

  function logout() {
    clearSession()
    qc.clear()
    setExpired(false)
    setUser(null)
  }

  return user
    ? <Console user={user} onLogout={logout} />
    : <Login onLogin={u => { setExpired(false); setUser(u) }} expired={expired} />
}
