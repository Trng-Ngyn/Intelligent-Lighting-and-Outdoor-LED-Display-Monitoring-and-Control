import { useState } from 'react'
import { normalizeAlerts } from './alertModel'
import { alertsPath, api, coerceAsset, errorText, emergencyPath, filters, httpStatusOf, scopesOf } from './api'
import type { Asset, Sample, User } from './api'
import { PROBE_LABEL, assessAssets, assessSeries, classifyHttp, formatReport } from './diagnosticsModel'
import type { ProbeResult, ProbeStatus } from './diagnosticsModel'
import { normalizeEmergencyList } from './emergencyModel'
import { normalizeContentPage } from './ledContent'

type Outcome = { http: number; status: ProbeStatus; notes: string[] }

async function timed(id: string, label: string, path: string, run: () => Promise<Outcome>): Promise<ProbeResult> {
  const t0 = performance.now()
  try {
    const r = await run()
    return { id, label, path, status: r.status, http: r.http, ms: Math.round(performance.now() - t0), notes: r.notes }
  } catch (e) {
    const http = httpStatusOf(e)
    const status = classifyHttp(http)
    const note = status === 'missing' ? 'Endpoint chưa tồn tại ở backend (404/405/501)' : errorText(e)
    return { id, label, path, status, http, ms: Math.round(performance.now() - t0), notes: [note] }
  }
}

const skipped = (id: string, label: string, path: string, why: string): ProbeResult => ({ id, label, path, status: 'warn', http: null, ms: 0, notes: [`Bỏ qua: ${why}`] })

/** Chỉ GET, không gửi lệnh điều khiển hay phát khẩn cấp. */
async function runProbes(): Promise<ProbeResult[]> {
  const out: ProbeResult[] = []
  let assets: Asset[] = []

  out.push(await timed('me', 'Đăng nhập / phiên', '/api/v1/auth/me', async () => {
    const r = await api.get('/api/v1/auth/me')
    const ok = typeof r.data?.user_id === 'string' && Array.isArray(r.data?.roles)
    return { http: r.status, status: ok ? 'ok' : 'error', notes: [ok ? `Vai trò: ${r.data.roles.join(', ')}` : 'Phản hồi thiếu user_id / roles'] }
  }))

  out.push(await timed('assets', 'Danh sách đèn + màn hình LED (Bản đồ, Dimming)', '/api/v1/assets', async () => {
    const r = await api.get('/api/v1/assets', { params: filters })
    if (!Array.isArray(r.data?.items)) return { http: r.status, status: 'error', notes: ['Phản hồi thiếu mảng "items"'] }
    assets = (r.data.items as Asset[]).map(coerceAsset)
    const a = assessAssets(assets, Date.now())
    return { http: r.status, status: a.status, notes: a.notes }
  }))

  const scopes = scopesOf(assets)
  const ledScopes = scopesOf(assets.filter(a => a.kind === 'led'))
  const seriesPath = '/api/v1/analytics/telemetry/operations-series'
  if (!scopes.length) {
    out.push(skipped('series', 'Biểu đồ phụ tải / năng lượng (Energy)', seriesPath, 'chưa có tài sản nào để xác định tenant/site'))
  } else {
    out.push(await timed('series', 'Biểu đồ phụ tải / năng lượng (Energy)', seriesPath, async () => {
      const end = new Date(), start = new Date(end.getTime() - 3600000)
      const r = await api.get(seriesPath, { params: { ...scopes[0], start_time: start.toISOString(), end_time: end.toISOString(), bucket_s: 60 } })
      if (!Array.isArray(r.data?.items)) return { http: r.status, status: 'error', notes: ['Phản hồi thiếu mảng "items"'] }
      const a = assessSeries(r.data.items as Sample[], Date.now())
      return { http: r.status, status: a.status, notes: [`Site ${scopes[0].site_id.slice(0, 8)}`, ...a.notes] }
    }))
  }

  out.push(await timed('alerts', 'Cảnh báo AI F01-F04', alertsPath, async () => {
    const r = await api.get(alertsPath, { params: { ...filters, limit: 1 } })
    const items = normalizeAlerts(r.data)
    return { http: r.status, status: 'ok', notes: [`Hợp đồng đúng, ${items.length} cảnh báo trong trang đầu`] }
  }))

  if (!ledScopes.length) {
    out.push(skipped('content', 'Nội dung / playlist LED', '/api/v1/content', 'chưa có màn hình LED nào để xác định site'))
    out.push(skipped('emergency', 'Phát khẩn cấp', emergencyPath, 'chưa có màn hình LED nào để xác định site'))
  } else {
    const headers = { 'X-Tenant-Id': ledScopes[0].tenant_id, 'X-Site-Id': ledScopes[0].site_id }
    out.push(await timed('content', 'Nội dung / playlist LED', '/api/v1/content', async () => {
      const r = await api.get('/api/v1/content', { params: { page: 1, pageSize: 1 }, headers })
      const page = normalizeContentPage(r.data)
      return { http: r.status, status: 'ok', notes: [`Hợp đồng đúng, tổng ${page.total} nội dung`] }
    }))
    out.push(await timed('emergency', 'Phát khẩn cấp', emergencyPath, async () => {
      const r = await api.get(emergencyPath, { headers })
      const items = normalizeEmergencyList(r.data)
      return { http: r.status, status: 'ok', notes: [`Hợp đồng đúng, ${items.length} lệnh gần đây, ${items.filter(e => e.status === 'active').length} đang hiệu lực`] }
    }))
  }
  return out
}

export default function DiagnosticsPage({ user }: { user: User }) {
  const [results, setResults] = useState<ProbeResult[] | null>(null)
  const [running, setRunning] = useState(false)
  const [copied, setCopied] = useState('')

  async function run() {
    setRunning(true)
    setCopied('')
    try { setResults(await runProbes()) } finally { setRunning(false) }
  }

  const report = results
    ? formatReport(results, { when: new Date().toLocaleString('vi-VN'), apiBase: import.meta.env.VITE_API_BASE_URL || '', user: `${user.user_id.slice(0, 8)} (${user.roles.join(', ')})` })
    : ''

  async function copy() {
    try { await navigator.clipboard.writeText(report); setCopied('Đã sao chép báo cáo.') } catch { setCopied('Trình duyệt chặn sao chép tự động (cần HTTPS hoặc localhost). Hãy chọn nội dung bên dưới và sao chép thủ công.') }
  }

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">KIỂM TRA ĐỒNG BỘ FRONTEND / BACKEND</p>
          <h2>Kiểm tra đồng bộ API</h2>
        </div>
        <div className="controls">
          <button className="primary" onClick={run} disabled={running}>{running ? 'Đang kiểm tra…' : 'Chạy kiểm tra'}</button>
        </div>
      </div>
      <div className="notice"><span>Chỉ gọi GET (không gửi lệnh điều khiển, không phát khẩn cấp). Mỗi trang giao diện được đối chiếu hình dạng dữ liệu với endpoint của nó và đánh giá chất lượng dữ liệu thật.</span></div>

      {results && (
        <>
          <div className="panel">
            <div className="table-wrap" role="region" tabIndex={0} aria-label="Kết quả kiểm tra API">
              <table>
                <thead><tr><th>Chức năng</th><th>Endpoint</th><th>HTTP</th><th>Thời gian</th><th>Kết quả</th><th>Ghi chú</th></tr></thead>
                <tbody>
                  {results.map(r => (
                    <tr key={r.id}>
                      <td><strong>{r.label}</strong></td>
                      <td><code>GET {r.path}</code></td>
                      <td>{r.http ?? '—'}</td>
                      <td>{r.ms} ms</td>
                      <td><span className={`badge ${r.status === 'ok' ? 'info' : r.status === 'warn' ? 'warning' : 'critical'}`}>{PROBE_LABEL[r.status]}</span></td>
                      <td><ul className="notes">{r.notes.map((n, i) => <li key={i}>{n}</li>)}</ul></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="panel mt-4">
            <div className="section-title"><h3>Báo cáo gửi người phụ trách backend</h3><button onClick={copy}>Sao chép</button></div>
            {copied && <p role="status" className="muted">{copied}</p>}
            <textarea aria-label="Báo cáo kiểm tra đồng bộ API" className="report" readOnly rows={Math.min(24, report.split('\n').length + 1)} value={report} onFocus={e => e.currentTarget.select()} />
          </div>
        </>
      )}
      {!results && !running && <div className="panel muted">Bấm "Chạy kiểm tra" để đối chiếu giao diện với backend đang kết nối.</div>}
    </section>
  )
}
