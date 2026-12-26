import { asArray, asNumber, asRecord, asString } from './jsonUtil.ts'

export const TTL_OPTIONS = [
  { seconds: 900, label: '15 phút' },
  { seconds: 1800, label: '30 phút' },
  { seconds: 7200, label: '2 giờ' },
]
export const SEVERITIES = [
  { value: 'warning', label: 'Cảnh báo (vàng)' },
  { value: 'high', label: 'Mức cao' },
  { value: 'critical', label: 'Nghiêm trọng (đỏ)' },
]
/** Chỉ tiêu độ trễ của DSP 08: lệnh phải hiển thị trên màn hình LED trong vòng dưới 15 giây. */
export const LATENCY_TARGET_SECONDS = 15

export type EmergencyTarget = { targetId: string; status: string; latencySeconds: number | null }
export type Emergency = {
  tenantId: string | null; title: string | null; authMethod: string | null; verifiedBy: string | null
  emergencyId: string; siteId: string | null; status: string; severityLevel: string | null; emergencyReason: string | null; message: string | null
  ttlSeconds: number | null; ttlRequestedSeconds: number | null; approvalAuthority: string | null; operatorId: string | null
  startedAt: string | null; expiresAt: string | null; cancelledAt: string | null; serverTime: string | null; remainingSeconds: number | null
  targets: EmergencyTarget[]
}
export const isActiveEmergency = (e: Emergency) => e.status === 'active'

export const EMERGENCY_STATUS_LABEL: Record<string, string> = {
  active: 'Đang phát khẩn cấp', expired: 'Đã hết hạn', cancelled: 'Đã hủy', failed: 'Lỗi',
}
export const TARGET_STATUS_LABEL: Record<string, string> = {
  queued: 'Đang chờ gửi', sent: 'Đã gửi', acknowledged: 'Đã nhận', restored: 'Đã khôi phục', expired: 'Hết hạn',
  pending: 'Đang gửi lệnh', active: 'Đang hiển thị', failed: 'Lỗi', recovered: 'Đã khôi phục',
}

export function normalizeEmergency(raw: unknown): Emergency {
  const r = asRecord(raw)
  const emergencyId = asString(r?.broadcastId ?? r?.emergencyId ?? r?.emergency_id)
  if (!r || !emergencyId) throw new Error('Phản hồi khẩn cấp thiếu broadcastId')
  const startedAt = asString(r.activatedAt ?? r.startedAt ?? r.started_at)
  return {
    emergencyId, title: asString(r.title), siteId: asString(r.siteId ?? r.site_id), tenantId: asString(r.tenantId ?? r.tenant_id),
    status: asString(r.status)?.toLowerCase() ?? 'unknown',
    severityLevel: asString(r.severity ?? r.severityLevel ?? r.severity_level)?.toLowerCase() ?? null,
    emergencyReason: asString(r.reason ?? r.emergencyReason ?? r.emergency_reason),
    message: asString(r.message), ttlSeconds: asNumber(r.ttlSeconds ?? r.ttl_seconds),
    ttlRequestedSeconds: asNumber(r.ttlRequestedSeconds ?? r.ttl_requested_seconds),
    approvalAuthority: asString(r.authorityName ?? r.approvalAuthority ?? r.approval_authority),
    operatorId: asString(r.requestedBy ?? r.operatorId ?? r.operator_id),
    verifiedBy: asString(r.verifiedBy), authMethod: asString(r.authMethod), startedAt,
    expiresAt: asString(r.expiresAt ?? r.expires_at), cancelledAt: asString(r.endedAt ?? r.cancelledAt ?? r.cancelled_at),
    serverTime: asString(r.serverTime ?? r.server_time),
    remainingSeconds: asNumber(r.remainingTtlSeconds ?? r.remainingSeconds ?? r.remaining_seconds),
    targets: asArray(r.targets).map(x => {
      const t = asRecord(x)
      const targetId = asString(t?.assetId ?? t?.targetId ?? t?.target_id)
      if (!t || !targetId) throw new Error('Thiếu mã màn hình trong phản hồi khẩn cấp')
      const status = asString(t.state ?? t.status) ?? 'unknown'
      return { targetId, status, latencySeconds: asNumber(t.latencySeconds ?? t.latency_seconds) }
    }),
  }
}

export function normalizeEmergencyList(payload: unknown): Emergency[] {
  const root = asRecord(payload)
  const list = Array.isArray(payload) ? payload : Array.isArray(root?.items) ? (root!.items as unknown[]) : null
  if (!list) throw new Error('Phản hồi danh sách khẩn cấp không đúng hợp đồng: thiếu mảng "items"')
  return list.map(normalizeEmergency)
}

/* ------------------------------------------------------------------------- đếm ngược */
export type Remaining = { seconds: number; source: 'server' | 'server-clock' | 'local-clock' }

/**
 * Số giây còn lại của lệnh khẩn cấp tại thời điểm nowMs.
 * Ưu tiên remaining_seconds do server trả (không phụ thuộc đồng hồ máy); phần thời gian trôi từ lúc nhận (receivedAtMs)
 * được trừ bằng đồng hồ máy, nên đồng hồ máy sai lệch vài giờ vẫn không làm sai bộ đếm.
 * Dự phòng 1: expires_at - server_time. Dự phòng 2 (kém tin cậy): expires_at - đồng hồ máy.
 */
export function remainingFrom(e: Emergency, receivedAtMs: number, nowMs: number): Remaining {
  if (!isActiveEmergency(e)) return { seconds: 0, source: 'server' }
  const elapsed = Math.max(0, (nowMs - receivedAtMs) / 1000)
  const clamp = (n: number) => Math.max(0, Math.ceil(n))
  if (e.remainingSeconds != null) return { seconds: clamp(e.remainingSeconds - elapsed), source: 'server' }
  const exp = e.expiresAt ? Date.parse(e.expiresAt) : NaN
  const srv = e.serverTime ? Date.parse(e.serverTime) : NaN
  if (!Number.isNaN(exp) && !Number.isNaN(srv)) return { seconds: clamp((exp - srv) / 1000 - elapsed), source: 'server-clock' }
  if (!Number.isNaN(exp)) return { seconds: clamp((exp - nowMs) / 1000), source: 'local-clock' }
  return { seconds: 0, source: 'local-clock' }
}

/** 905 -> "15:05"; 7200 -> "2:00:00". */
export function formatCountdown(totalSeconds: number): string {
  const s = Math.max(0, Math.floor(totalSeconds))
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60
  const two = (n: number) => String(n).padStart(2, '0')
  return h > 0 ? `${h}:${two(m)}:${two(sec)}` : `${two(m)}:${two(sec)}`
}

/** Tỷ lệ TTL đã trôi qua (0..1), dùng cho thanh tiến trình. */
export function elapsedFraction(e: Emergency, remainingSeconds: number): number {
  const ttl = e.ttlSeconds ?? 0
  return ttl > 0 ? Math.min(1, Math.max(0, 1 - remainingSeconds / ttl)) : 0
}

/** Thời gian từ lúc phát đến khi màn hình cuối cùng hiển thị; null nếu chưa đủ màn hình hiển thị. */
export function broadcastLatency(e: Emergency): { seconds: number; withinTarget: boolean } | null {
  if (!e.targets.length || e.targets.some(t => t.status !== 'active')) return null
  const values = e.targets.map(t => t.latencySeconds).filter((x): x is number => x != null)
  if (values.length !== e.targets.length) return null
  const seconds = Math.max(...values)
  return { seconds, withinTarget: seconds < LATENCY_TARGET_SECONDS }
}

/* ------------------------------------------------------------------------- biểu mẫu */
export type EmergencyForm = {
  title: string; method: 'totp' | 'dual'; mfaCode: string; secondaryUsername: string; secondaryPassword: string
  severityLevel: string; emergencyReason: string; message: string; ttlSeconds: number; approvalAuthority: string; targetIds: string[]; confirmed: boolean
}
export const emptyEmergencyForm = (): EmergencyForm => ({
  title: '', method: 'totp', mfaCode: '', secondaryUsername: '', secondaryPassword: '',
  severityLevel: 'critical', emergencyReason: '', message: '', ttlSeconds: TTL_OPTIONS[0].seconds, approvalAuthority: '', targetIds: [], confirmed: false,
})

export function validateEmergencyForm(f: EmergencyForm): Record<string, string> {
  const e: Record<string, string> = {}
  if (!f.title.trim() || f.title.trim().length > 120) e.title = 'Nhập tiêu đề từ 1 đến 120 ký tự'
  if (f.method === 'totp') {
    if (!/^\d{6}$/.test(f.mfaCode.replace(/\s/g, ''))) e.mfaCode = 'Cần mã TOTP 6 chữ số'
  } else {
    if (!f.secondaryUsername.trim()) e.secondaryUsername = 'Nhập tài khoản người xác nhận'
    if (!f.secondaryPassword) e.secondaryPassword = 'Cần mật khẩu người xác nhận'
  }
  if (!SEVERITIES.some(s => s.value === f.severityLevel)) e.severityLevel = 'Chọn mức độ'
  const reason = f.emergencyReason.trim()
  if (reason.length < 5) e.emergencyReason = 'Nhập lý do (ít nhất 5 ký tự): căn cứ ra lệnh khẩn cấp'
  else if (reason.length > 500) e.emergencyReason = 'Tối đa 500 ký tự'
  const msg = f.message.trim()
  if (!msg) e.message = 'Nhập nội dung hiển thị trên màn hình'
  else if (msg.length > 200) e.message = 'Tối đa 200 ký tự để vừa màn hình'
  const auth = f.approvalAuthority.trim()
  if (auth.length < 2) e.approvalAuthority = 'Nhập cơ quan / người có thẩm quyền ra lệnh (ghi vào nhật ký kiểm toán)'
  else if (auth.length > 160) e.approvalAuthority = 'Tối đa 160 ký tự'
  if (!TTL_OPTIONS.some(o => o.seconds === f.ttlSeconds)) e.ttlSeconds = 'Chọn thời gian hiệu lực'
  if (!f.targetIds.length) e.targetIds = 'Chọn ít nhất một màn hình LED'
  if (!f.confirmed) e.confirmed = 'Cần xác nhận có lệnh của cơ quan có thẩm quyền'
  return e
}

export function formToBody(f: EmergencyForm): Record<string, unknown> {
  if (Object.keys(validateEmergencyForm(f)).length) throw new Error('Chưa đủ thông tin hoặc chưa xác nhận phát')
  return {
    title: f.title.trim(), message: f.message.trim(), severity: f.severityLevel.toUpperCase(),
    reason: f.emergencyReason.trim(), ttlSeconds: f.ttlSeconds, authorityName: f.approvalAuthority.trim(),
    targetIds: f.targetIds, confirmOverride: f.confirmed,
    ...(f.method === 'totp' ? { mfaCode: f.mfaCode.replace(/\s/g, '') }
      : { secondaryUsername: f.secondaryUsername.trim(), secondaryPassword: f.secondaryPassword }),
  }
}

/** Chỉ ADMIN hoặc OPERATOR được phát/hủy khẩn cấp (tương ứng EMERGENCY_OPERATOR trong tài liệu G1). */
export const canTriggerEmergency = (roles: string[]) => roles.includes('ADMIN') || roles.includes('OPERATOR')
