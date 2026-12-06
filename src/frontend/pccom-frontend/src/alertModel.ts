/**
 * Cảnh báo dị thường F01–F04 từ AI Inference Service (qua Backend API).
 *
 * LƯU Ý: tại thời điểm viết, Backend Staging CHƯA có API cảnh báo. Hợp đồng dưới đây là
 * đề xuất (xem docs/ui/ALERTS_API_PROPOSAL.md). File này chỉ chứa logic thuần, không gọi mạng.
 */

/** Danh mục lỗi theo docs/ai/FAULT_TAXONOMY.md. Đây là tài liệu tham chiếu, không phải dữ liệu cảnh báo. */
export const FAULTS = {
  F01: { label: 'Mất nguồn / hỏng driver', rule: 'V = 0 hoặc I = 0 khi rơ-le ON và lệnh dimming > 0' },
  F02: { label: 'Kẹt trạng thái', rule: 'Không đổi độ sáng dù đã nhận lệnh điều khiển' },
  F03: { label: 'Quá nhiệt', rule: 'Nhiệt độ vượt 75°C liên tục hơn 5 phút' },
  F04: { label: 'Mất kết nối / mất đồng bộ', rule: 'Quá 180 giây không nhận heartbeat / telemetry' },
} as const

export type FaultCode = keyof typeof FAULTS
export const FAULT_CODES = Object.keys(FAULTS) as FaultCode[]
export type AlertStatus = 'open' | 'acknowledged' | 'resolved'
export type Severity = 'info' | 'warning' | 'critical'

export type AlertItem = {
  alert_id: string
  asset_id: string | null
  device_id: string | null
  /** F01–F04 nếu nhận diện được; null nếu backend trả mã lạ (khi đó xem raw_fault). */
  fault_code: FaultCode | null
  raw_fault: string
  severity: Severity | null
  status: AlertStatus
  detected_at: string | null
  resolved_at: string | null
  /** 0..1 */
  confidence: number | null
  model_version: string | null
  message: string | null
}

const SEVERITIES: Severity[] = ['info', 'warning', 'critical']
const STATUSES: AlertStatus[] = ['open', 'acknowledged', 'resolved']

const asRecord = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
const asString = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v.trim() : null)
const asNumber = (v: unknown): number | null =>
  v == null || v === '' || !Number.isFinite(Number(v)) ? null : Number(v)

/** "F03", "f03", "F03_OVERHEATING" → F03. "F010" hoặc "XF01" → null (không khớp nhầm). */
export function parseFaultCode(v: unknown): FaultCode | null {
  const m = /^\s*(F0[1-4])(?![0-9A-Za-z])/i.exec(String(v ?? ''))
  return m ? (m[1].toUpperCase() as FaultCode) : null
}

/**
 * Chuẩn hóa phản hồi backend ({items:[...]} hoặc mảng trần) thành AlertItem[].
 * Ném lỗi nếu hình dạng sai để lộ vi phạm hợp đồng, thay vì lặng lẽ hiển thị "không có cảnh báo".
 */
export function normalizeAlerts(payload: unknown): AlertItem[] {
  const root = asRecord(payload)
  const list = Array.isArray(payload) ? payload : Array.isArray(root?.items) ? (root.items as unknown[]) : null
  if (!list) throw new Error('Phản hồi cảnh báo không đúng hợp đồng: thiếu mảng "items"')
  return list.flatMap((raw, index) => {
    const r = asRecord(raw)
    if (!r) return []
    const rawFault = asString(r.fault_code) ?? asString(r.fault_type) ?? ''
    const detectedAt = asString(r.detected_at)
    const resolvedAt = asString(r.resolved_at)
    const assetId = asString(r.asset_id)
    const status = String(asString(r.status) ?? '').toLowerCase() as AlertStatus
    const severity = String(asString(r.severity) ?? '').toLowerCase() as Severity
    const confidence = asNumber(r.confidence)
    return [{
      alert_id: asString(r.alert_id) ?? asString(r.id) ?? `${assetId}:${rawFault}:${detectedAt}:${index}`,
      asset_id: assetId,
      device_id: asString(r.device_id),
      fault_code: parseFaultCode(rawFault),
      raw_fault: rawFault,
      severity: SEVERITIES.includes(severity) ? severity : null,
      // Thiếu status: có resolved_at thì coi là đã xử lý, ngược lại coi là đang mở.
      status: STATUSES.includes(status) ? status : resolvedAt ? 'resolved' : 'open',
      detected_at: detectedAt,
      resolved_at: resolvedAt,
      confidence: confidence == null ? null : Math.min(1, Math.max(0, confidence > 1 ? confidence / 100 : confidence)),
      model_version: asString(r.model_version),
      message: asString(r.message),
    }]
  })
}

/** Cảnh báo còn hiệu lực: mới hoặc đã xác nhận nhưng chưa xử lý xong. */
export const isActive = (a: AlertItem) => a.status !== 'resolved'

export function countActiveByFault(alerts: AlertItem[]): Record<FaultCode, number> {
  const counts: Record<FaultCode, number> = { F01: 0, F02: 0, F03: 0, F04: 0 }
  for (const a of alerts) if (isActive(a) && a.fault_code) counts[a.fault_code]++
  return counts
}

/** Nhóm cảnh báo còn hiệu lực theo asset_id để vẽ vòng cảnh báo trên bản đồ. */
export function groupActiveByAsset(alerts: AlertItem[] | undefined): Map<string, AlertItem[]> {
  const map = new Map<string, AlertItem[]>()
  for (const a of alerts ?? []) {
    if (!a.asset_id || !isActive(a)) continue
    map.set(a.asset_id, [...(map.get(a.asset_id) ?? []), a])
  }
  return map
}

/** Mới nhất lên đầu; cảnh báo thiếu/sai thời gian xuống cuối. */
export function sortAlerts(alerts: AlertItem[]): AlertItem[] {
  const time = (a: AlertItem) => {
    const t = a.detected_at ? Date.parse(a.detected_at) : NaN
    return Number.isNaN(t) ? Number.NEGATIVE_INFINITY : t
  }
  return [...alerts].sort((x, y) => (time(y) > time(x) ? 1 : time(y) < time(x) ? -1 : 0))
}
