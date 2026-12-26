import { Activity, ChartNoAxesCombined, ClipboardList, LayoutDashboard, Lightbulb, LogOut, MapPinned, MonitorPlay, RadioTower, Siren, TriangleAlert } from 'lucide-react'
import Overview from './Overview'
import { displayState, isDemo, localTime } from './observation'
import Audit from './Audit'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { alertsPath, filters, assetKey, endSession, emergencyPath, errorText, isNotImplemented, listAlerts, listAllAssets, listEmergencies, login, scopesOf, setUnauthorizedHandler } from './api'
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
  ['/', 'Tổng quan', LayoutDashboard],
  ['/gis', 'Bản đồ GIS', MapPinned],
  ['/dimming', 'Điều khiển chiếu sáng', Lightbulb],
  ['/energy', 'Giám sát năng lượng', ChartNoAxesCombined],
  ['/alerts', 'Cảnh báo AI', TriangleAlert],
  ['/led', 'Nội dung LED', MonitorPlay],
  ['/emergency', 'Phát khẩn cấp', Siren],
  ['/diagnostics', 'Kiểm tra đồng bộ API', Activity],
  ['/audit', 'Nhật ký kiểm toán', ClipboardList],
] as const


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
    <div className="login-shell" role="main">
      <form className="panel login" onSubmit={submit}>
        <p className="eyebrow">PCCOM / SMART CITY OPERATIONS</p>
        <h1>Operations Console</h1>
        <p className="muted">Đăng nhập bằng tài khoản vận hành</p>
        <label className="field">Tài khoản<input autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} /></label>
        <label className="field">Mật khẩu<input type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /></label>
        {expired && !error && <p role="alert" className="bad">Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.</p>}
        {error && <p role="alert" className="bad">{error}</p>}
        <button className="primary" disabled={busy}>{busy ? 'Đang đăng nhập…' : 'Đăng nhập'}</button>
        <small className="muted">Phiên đăng nhập kết thúc khi bạn tải lại trang.</small>
      </form>
    </div>
  )
}

function AssetTable({ assets, alertsByAsset }: { assets: Asset[]; alertsByAsset?: AlertMap }) {
  return (
    <div className="table-wrap" role="region" aria-label="Danh sách đèn và liên kết điều khiển" tabIndex={0} id="devices">
      <table>
        <thead>
          <tr><th>Mã đèn</th><th>Vị trí / mạch</th><th>Trạng thái</th><th>Độ sáng</th><th>Công suất (W)</th><th>Bản tin cuối (UTC+7)</th><th>Cảnh báo AI</th><th>Thao tác</th></tr>
        </thead>
        <tbody>
          {assets.map(a => (
            <tr key={assetKey(a)}>
              <td><strong>{a.asset_code}</strong>{isDemo(a) && <small className="amber block">DEMO</small>}<small className="block muted">{a.asset_id.slice(0, 8)}</small></td>
              <td>{a.location_name || '—'}<small className="block muted">{a.circuit_code || 'Chưa gán mạch'}</small></td>
              <td><Status asset={a} />{a.fault_code && a.status === 'degraded' && <small className="block bad">{a.fault_code}</small>}</td>
              <td>{a.brightness == null ? '—' : `${a.brightness}%`}</td>
              <td>{a.power_w == null ? '—' : Number(a.power_w).toFixed(1)}</td>
              <td>{localTime(a.last_seen)}</td>
              <td>{alertsByAsset ? alertsByAsset.get(a.asset_id)?.map(x => x.fault_code ?? x.raw_fault).join(', ') || 'Không có' : 'Chưa rõ'}</td>
              <td><Link className="text-link" to={'/dimming?asset=' + encodeURIComponent(assetKey(a))}>Điều khiển<span className="sr-only"> {a.asset_code}</span></Link></td>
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
        : <ul className="events" tabIndex={0} aria-label="Thay đổi gần đây">{events.map(ev => (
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
    (!status || displayState(a) === status) &&
    `${a.asset_code} ${a.location_name || ''} ${a.circuit_code || ''}`.toLowerCase().includes(search.toLowerCase()))

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">VỊ TRÍ VÀ TRẠNG THÁI</p>
          <h2>Bản đồ cột đèn</h2>
        </div>
        <div className="controls">
          <label className="filter">Tìm cột đèn<input placeholder="Tìm mã đèn, vị trí…" value={search} onChange={e => setSearch(e.target.value)} /></label>
          <div className="filter"><label htmlFor="gis-state">Trạng thái</label><select id="gis-state" value={status} onChange={e => setStatus(e.target.value)}>
            <option value="">Tất cả trạng thái</option>
            {Object.entries(labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        </div>
      </div>
      <div className="panel">
        <a className="text-link mb-3" href="#devices">Đi tới danh sách và điều khiển đèn</a>
        <MapView assets={filtered} alertsByAsset={alertsByAsset} /></div>
      <StatusFeed events={events} />
      <div className="panel mt-4">
        <h3>Danh sách thiết bị ({filtered.length})</h3>
        <p className="muted">Dùng phím mũi tên để cuộn bảng và phím Tab để đến liên kết điều khiển.</p>
        <AssetTable assets={filtered} alertsByAsset={alertsByAsset} />
      </div>
    </section>
  )
}

function Console({ user, onLogout }: { user: User; onLogout: () => void }) {
  const location = useLocation()
  const main = useRef<HTMLElement>(null)
  const [expiredRead, setExpiredRead] = useState(0)
  const links = nav.filter(([path]) => path !== '/audit' || user.permissions?.includes('audit:read'))
  const title = links.find(([path]) => path === location.pathname)?.[1] ?? 'Tổng quan'
  useEffect(() => {
    document.title = title + ' · PCCOM'
    main.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
    return () => { document.title = 'PCCOM Smart City' }
  }, [title, location.pathname, location.search])

  const q = useQuery({ queryKey: ['assets'], queryFn: ({ signal }) => listAllAssets(signal), refetchInterval: 5000 })
  const assets = useMemo(() => (q.data ?? []).filter(a => a.kind === 'lighting'), [q.data])
  useEffect(() => {
    if (!q.dataUpdatedAt) return
    const id = window.setTimeout(() => setExpiredRead(q.dataUpdatedAt), Math.max(0, q.dataUpdatedAt + 15000 - Date.now()))
    return () => window.clearTimeout(id)
  }, [q.dataUpdatedAt])
  const stale = q.isError || q.isPending || !q.dataUpdatedAt || expiredRead === q.dataUpdatedAt || Date.now() - q.dataUpdatedAt >= 15000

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
  const screens = useMemo(() => (q.data ?? []).filter(a => a.kind === 'led'), [q.data])

  // Phát khẩn cấp: poll 10 giây, tăng lên 2 giây khi có lệnh đang phát; dừng khi backend chưa có endpoint.
  const emergencyScopes = useMemo(() => {
    const permitted = (user.scopes ?? []).filter(s => s.tenant_id && s.site_id &&
      (!filters.tenant_id || s.tenant_id === filters.tenant_id) &&
      (!filters.site_id || s.site_id === filters.site_id))
    return (q.data ? scopesOf(q.data) : permitted).sort((a, b) =>
      (a.tenant_id + a.site_id).localeCompare(b.tenant_id + b.site_id))
  }, [q.data, user.scopes])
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
    const changed = diffStatuses(previous.current, assets, q.dataUpdatedAt)
    previous.current = assets
    if (changed.length) setEvents(old => [...changed, ...old].slice(0, 30))
  }, [q.data, q.dataUpdatedAt, assets])

  return (
    <div className="shell">
      <a className="skip" href="#main" onClick={event => { event.preventDefault(); main.current?.focus(); window.scrollTo(0, 0) }}>Bỏ qua điều hướng</a>
      <header className="top">
        <h1 className="brand"><RadioTower size={25} aria-hidden />PCCOM<span className="product">Operations Console</span></h1>
        <div className="top-actions">
          <span className={stale ? 'bad' : 'good'}>{q.isPending ? 'Đang kết nối' : stale ? 'API chưa đồng bộ' : '● API sẵn sàng'}</span>
          <span className="muted">{user.roles.join(', ')}</span>
          <button onClick={onLogout}><LogOut size={16} aria-hidden /> Đăng xuất</button>
        </div>
      </header>
      <aside>
        <nav aria-label="Điều hành trung tâm">
          <p className="eyebrow">ĐIỀU HÀNH</p>
          {links.map(([path, label, Icon]) => (
            <NavLink end={path === '/'} key={path} to={path} className={({ isActive }) => isActive ? 'nav active' : 'nav'}>
              <Icon size={18} aria-hidden />{label}
              {path === '/alerts' && !!alertCount && <em className="count">{alertCount}</em>}
              {path === '/emergency' && activeEmergencies.length > 0 && <em className="count">{activeEmergencies.length}</em>}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main id="main" ref={main} aria-label={title} tabIndex={-1}>
        <EmergencyBanner active={activeEmergencies} receivedAt={eq.dataUpdatedAt} failed={eq.isError} />
        {!q.isError && !q.isPending && stale && <p role="alert" className="notice error">Dữ liệu thiết bị quá 15 giây. Tạm khóa điều khiển.</p>}
        {aq.isError && location.pathname !== '/alerts' && <p role="alert" className="notice error">Chưa cập nhật được cảnh báo AI. <Link className="text-link" to="/alerts">Kiểm tra cảnh báo</Link></p>}
        {q.isError && (
          <div role="alert" className="notice error">
            {errorText(q.error)} {q.data ? '· Đang hiển thị dữ liệu cũ, khóa điều khiển.' : ''}
            <button onClick={() => q.refetch()}>Thử lại</button>
          </div>
        )}
        {q.isPending && <div role="status" className="notice">Đang truy vấn thiết bị từ backend…</div>}
        <Routes>
          <Route index element={<Overview assets={assets} screens={screens} updatedAt={q.dataUpdatedAt} alertCount={alertCount} alertsByAsset={aq.data ? alertsByAsset : undefined} />} />
          <Route path="gis" element={<GIS assets={assets} events={events} alertsByAsset={aq.data ? alertsByAsset : undefined} />} />
          <Route path="dimming" element={<Dimming assets={assets} user={user} stale={stale} />} />
          <Route path="energy" element={<Energy assets={assets} />} />
          <Route path="alerts" element={<Alerts assets={assets} feed={feed} />} />
          <Route path="led" element={<LedPage user={user} screens={screens} activeEmergencies={activeEmergencies} />} />
          <Route path="emergency" element={<EmergencyPage key={location.search} user={user} screens={screens} feed={emergencyFeed} />} />
          {user.permissions?.includes('audit:read') && <Route path="audit" element={<Audit user={user} />} />}
          <Route path="diagnostics" element={<DiagnosticsPage user={user} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <footer>
          <span>Polling: thiết bị 5 giây · cảnh báo 10 giây · khẩn cấp 2–10 giây</span>
          <span>Đọc thiết bị lúc {localTime(q.dataUpdatedAt || null)} (UTC+7) <button onClick={() => !q.isFetching && q.refetch()} aria-disabled={q.isFetching}>Làm mới thiết bị</button></span>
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
    void endSession().catch(() => setExpired(true))
    qc.clear()
    setExpired(false)
    setUser(null)
  }

  return user
    ? <Console user={user} onLogout={logout} />
    : <Login onLogin={u => { setExpired(false); setUser(u) }} expired={expired} />
}
