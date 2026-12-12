/** Chẩn đoán đồng bộ frontend <-> backend: phần logic thuần để đánh giá kết quả các lần gọi thử (chỉ GET). */
import type { Asset, Sample } from './api'

export type ProbeStatus = 'ok' | 'warn' | 'missing' | 'error'
export type ProbeResult = { id: string; label: string; path: string; status: ProbeStatus; http: number | null; ms: number; notes: string[] }
export const PROBE_LABEL: Record<ProbeStatus, string> = { ok: 'Khớp', warn: 'Cần chú ý', missing: 'Backend chưa có', error: 'Lỗi' }
const rank: Record<ProbeStatus, number> = { ok: 0, warn: 1, missing: 2, error: 3 }
export const worst = (a: ProbeStatus, b: ProbeStatus): ProbeStatus => (rank[a] >= rank[b] ? a : b)

/** Đánh giá chất lượng dữ liệu /assets (mọi loại tài sản). */
export function assessAssets(assets: Asset[], nowMs: number): { status: ProbeStatus; notes: string[] } {
  const lighting = assets.filter(a => a.kind === 'lighting')
  const led = assets.filter(a => a.kind === 'led')
  const notes = [`${assets.length} tài sản: ${lighting.length} đèn đường, ${led.length} màn hình LED`]
  let status: ProbeStatus = 'ok'
  const warn = (msg: string) => { notes.push(msg); status = worst(status, 'warn') }
  if (!lighting.length) { notes.push('Không có đèn đường nào trong phạm vi API'); return { status: 'error', notes } }
  const withPos = lighting.filter(a => typeof a.latitude === 'number' && typeof a.longitude === 'number')
  notes.push(`${withPos.length}/${lighting.length} đèn có tọa độ`)
  if (withPos.length < lighting.length) warn(`${lighting.length - withPos.length} đèn thiếu tọa độ, sẽ không có marker trên bản đồ`)
  const fresh = lighting.filter(a => a.last_seen && nowMs - Date.parse(a.last_seen) <= 2 * a.heartbeat_s * 1000)
  notes.push(`${fresh.length}/${lighting.length} đèn có telemetry trong 2× chu kỳ heartbeat`)
  if (!fresh.length) warn('Không đèn nào có telemetry mới: pipeline nhận telemetry (MQTT vào TimescaleDB) có đang chạy không?')
  const noCircuit = lighting.filter(a => !a.circuit_id)
  if (noCircuit.length) warn(`${noCircuit.length} đèn chưa gán mạch, sẽ rơi vào nhóm "Chưa gán mạch" khi điều khiển theo nhóm`)
  const neverSeen = lighting.filter(a => !a.last_seen)
  if (neverSeen.length) warn(`${neverSeen.length} đèn chưa từng có telemetry (độ sáng hiển thị 0% do backend mặc định COALESCE 0)`)
  const allZero = fresh.length > 0 && fresh.every(a => a.brightness === 0)
  if (allZero) warn('Mọi đèn có telemetry đều báo độ sáng 0%: có thể pipeline chưa ánh xạ metrics.dimming_pct sang details.brightness')
  return { status, notes }
}

/** Đánh giá dữ liệu biểu đồ operations-series. */
export function assessSeries(samples: Sample[], nowMs: number): { status: ProbeStatus; notes: string[] } {
  if (!samples.length) return { status: 'warn', notes: ['Không có điểm dữ liệu nào trong 1 giờ qua (bảng telemetry trống hoặc đèn không gửi dữ liệu)'] }
  const last = samples[samples.length - 1]
  const age = (nowMs - Date.parse(last.bucket)) / 60000
  const notes = [`${samples.length} điểm dữ liệu, điểm cuối cách đây ${age.toFixed(1)} phút`]
  if (age > 15) return { status: 'warn', notes: [...notes, 'Dữ liệu cũ hơn 15 phút: biểu đồ thời gian thực sẽ không cập nhật'] }
  return { status: 'ok', notes }
}

/** Phân loại lỗi HTTP: 404/405/501 coi là backend chưa triển khai endpoint. */
export function classifyHttp(status: number | null): ProbeStatus {
  if (status != null && [404, 405, 501].includes(status)) return 'missing'
  return 'error'
}

export function formatReport(results: ProbeResult[], meta: { when: string; apiBase: string; user: string }): string {
  const lines = [
    'BÁO CÁO KIỂM TRA ĐỒNG BỘ FRONTEND <-> BACKEND',
    `Thời điểm: ${meta.when} · API: ${meta.apiBase || '(cùng origin, qua proxy)'} · Người dùng: ${meta.user}`,
    '',
  ]
  for (const r of results) {
    lines.push(`[${PROBE_LABEL[r.status].toUpperCase()}] ${r.label}  GET ${r.path}  -> ${r.http ?? 'không có phản hồi'} (${r.ms} ms)`)
    for (const n of r.notes) lines.push(`    - ${n}`)
  }
  const counts = (['ok', 'warn', 'missing', 'error'] as ProbeStatus[]).map(s => `${PROBE_LABEL[s]}: ${results.filter(r => r.status === s).length}`).join(' · ')
  return [...lines, '', `Tổng hợp: ${counts}`].join('\n')
}
