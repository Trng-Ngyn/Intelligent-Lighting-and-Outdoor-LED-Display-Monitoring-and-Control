import axios from 'axios'
import { stepSeconds } from './observation'
import type { Hours } from './observation'
import { normalizeStatus } from './status.ts'
import type { InternalAxiosRequestConfig } from 'axios'
import { normalizeAlerts } from './alertModel'
import { normalizeApproval, normalizeContent, normalizeContentPage, normalizePublication, normalizeValidation } from './ledContent'
import { normalizeEmergency, normalizeEmergencyList } from './emergencyModel'

/* ------------------------------------------------------------------ types */
export type Asset = {
  tenant_id: string; site_id: string; asset_id: string; asset_code: string; device_id: string
  kind: string; model?: string; is_demo?: boolean; circuit_id: string | null; circuit_code: string | null; location_name: string | null
  latitude: number | null; longitude: number | null
  status: 'online' | 'degraded' | 'offline' | 'unknown'
  brightness: number | null; fault_code: string | null
  last_seen: string | null; source_time: string | null; power_w: number | null; heartbeat_s: number
}
export type Sample = { bucket: string; power_kw: number | null; energy_kwh: number | null; power_assets: number; energy_assets: number }
export type User = {
  user_id: string; username?: string; roles: string[]; permissions?: string[]; mfa_enabled?: boolean
  scopes?: (Scope & { roles: string[] })[]
}
export function rolesAt(user: User, site: Scope | undefined) {
  if (!site) return []
  if (!user.scopes?.length) return user.roles
  return user.scopes.find(s => s.tenant_id === site.tenant_id && s.site_id === site.site_id)?.roles ?? []
}
export type Scope = { tenant_id: string; site_id: string }
/** Payload command.result.v1: observed_value là object {kind, value}, không phải số. */
export type ObservedValue = { kind: string; value: unknown }
export type CommandState = {
  command_id: string; status: string
  result?: { observed_value?: ObservedValue | null; reason?: string | null } | null
  error?: string | null; updated_at?: string
}

/* ---------------------------------------------------------------- session */
// Token chỉ giữ trong bộ nhớ (không localStorage) để giảm rủi ro XSS.
let accessToken = ''
let refreshToken = ''
let onUnauthorized: (() => void) | null = null
let refreshing: Promise<void> | null = null

let session = 0
export function clearSession() {
  ++session
  accessToken = ''
  refreshToken = ''
  refreshing = null
}
export async function endSession() {
  const token = refreshToken
  clearSession()
  if (token) await axios.post(`${baseURL}/api/v1/auth/logout`, { refresh_token: token }, { timeout: 10000 })
}
/** App đăng ký callback để quay về màn hình đăng nhập khi phiên hết hạn hẳn. */
export function setUnauthorizedHandler(fn: (() => void) | null) { onUnauthorized = fn }

const baseURL = import.meta.env.VITE_API_BASE_URL || ''
export const api = axios.create({ baseURL, timeout: 15000 })

api.interceptors.request.use(c => {
  Object.assign(c, { _session: session })
  if (accessToken) c.headers.Authorization = `Bearer ${accessToken}`
  if (import.meta.env.VITE_TENANT_ID && !c.headers.has('X-Tenant-Id')) c.headers.set('X-Tenant-Id', import.meta.env.VITE_TENANT_ID)
  if (import.meta.env.VITE_SITE_ID && !c.headers.has('X-Site-Id')) c.headers.set('X-Site-Id', import.meta.env.VITE_SITE_ID)
  return c
})

async function refreshAccessToken() {
  const started = session
  // Dùng axios trần để không đi qua interceptor (tránh vòng lặp 401).
  const { data } = await axios.post(`${baseURL}/api/v1/auth/refresh`, { refresh_token: refreshToken }, { timeout: 15000 })
  if (session !== started) throw new Error('Phiên đã thay đổi')
  if (!data.access_token || !data.refresh_token) throw new Error('Máy chủ chưa trả đủ cặp token')
  accessToken = data.access_token
  refreshToken = data.refresh_token
}

// Access token backend chỉ sống 30 phút. Khi gặp 401: refresh một lần rồi gửi lại.
// An toàn cho POST dim: 401 bị từ chối ở bước xác thực, trước khi command được tạo;
// request gửi lại vẫn mang nguyên Idempotency-Key.
api.interceptors.response.use(r => r, async error => {
  const cfg = error.config as (InternalAxiosRequestConfig & { _retried?: boolean; _session?: number }) | undefined
  const url = cfg?.url ?? ''
  const isAuthCall = url.includes('/auth/login') || url.includes('/auth/refresh')
  if (!axios.isAxiosError(error) || error.response?.status !== 401 || !cfg || isAuthCall) return Promise.reject(error)
  if (cfg._session !== session) return Promise.reject(error)
  const started = session
  if (!cfg._retried && refreshToken) {
    cfg._retried = true
    try {
      // A delayed 401 may refer to the token which another request already refreshed.
      if (cfg.headers.Authorization === `Bearer ${accessToken}`) {
        refreshing ??= refreshAccessToken().finally(() => { if (session === started) refreshing = null })
        await refreshing
      }
      if (session !== started) return Promise.reject(error)
      return api(cfg)
    } catch { /* refresh thất bại → đăng xuất bên dưới */ }
  }
  if (session === started) { clearSession(); onUnauthorized?.() }
  return Promise.reject(error)
})

/* ---------------------------------------------------------------- helpers */
export const filters = { tenant_id: import.meta.env.VITE_TENANT_ID || undefined, site_id: import.meta.env.VITE_SITE_ID || undefined }
export const assetKey = (a: Asset) => `${a.tenant_id}/${a.site_id}/${a.asset_id}`
export const groupKey = (a: Asset) => `${a.tenant_id}/${a.site_id}/${a.circuit_id || 'none'}`
export const groupLabel = (a: Asset) => `${a.circuit_code || 'Chưa gán mạch'} · Site ${a.site_id.slice(0, 8)}`
const scope = (a: Scope) => ({ 'X-Tenant-Id': a.tenant_id, 'X-Site-Id': a.site_id })

/** Idempotency-Key. crypto.randomUUID chỉ có ở secure context (HTTPS/localhost);
 *  staging chạy http://<ip> sẽ không có, nên cần fallback getRandomValues. */
export function newId(): string {
  const c = globalThis.crypto
  if (typeof c?.randomUUID === 'function') return c.randomUUID()
  const b = c.getRandomValues(new Uint8Array(16))
  b[6] = (b[6] & 0x0f) | 0x40
  b[8] = (b[8] & 0x3f) | 0x80
  const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`
}

/** "tên trường: thông điệp"; bỏ dấu hai chấm khi thiếu một vế. */
const labelled = (label: string, msg?: string) => (msg ? (label ? `${label}: ${msg}` : msg) : label)

export function errorText(e: unknown) {
  if (axios.isAxiosError(e)) {
    const data = e.response?.data
    const detail = data?.detail
    let text = ''
    if (typeof detail === 'string') text = detail
    else if (Array.isArray(detail)) {
      // 422 của FastAPI: [{loc:[...], msg:...}]
      text = detail.slice(0, 3).map((d: { loc?: unknown[]; msg?: string }) => labelled((d.loc ?? []).slice(1).join('.'), d.msg)).join('; ')
    } else if (detail && typeof detail === 'object') {
      const checks = Array.isArray(detail.failedChecks)
        ? detail.failedChecks.map((item: { message?: string }) => item?.message).filter(Boolean)
        : []
      text = [detail.message || detail.code, ...checks].filter(Boolean).join(' · ')
    } else if (typeof data?.message === 'string') {
      // Hợp đồng CoreAPI: {code, message, details:[{field, msg}]}
      text = data.message
      const extra = Array.isArray(data.details)
        ? data.details.slice(0, 3).map((d: { field?: string; msg?: string }) => (d?.field ? labelled(d.field, d.msg) : '')).filter(Boolean).join('; ')
        : ''
      if (extra) text += ` (${extra})`
    }
    return `${e.response?.status ? `HTTP ${e.response.status} · ` : ''}${text || e.message}`
  }
  return e instanceof Error ? e.message : String(e)
}

/** Mã HTTP của lỗi axios, null nếu không có phản hồi (mất mạng, CORS, timeout). */
export const httpStatusOf = (e: unknown): number | null => (axios.isAxiosError(e) ? e.response?.status ?? null : null)

/** Danh sách (tenant, site) duy nhất của các đèn — operations-series bắt buộc có cả hai. */
export function scopesOf(assets: Asset[]): Scope[] {
  return [...new Map(assets.map(a => [`${a.tenant_id}/${a.site_id}`, { tenant_id: a.tenant_id, site_id: a.site_id }])).values()]
}

/* -------------------------------------------------------------------- API */
export async function login(username: string, password: string) {
  clearSession()
  const { data } = await api.post('/api/v1/auth/login', new URLSearchParams({ username, password }), { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } })
  accessToken = data.access_token
  refreshToken = data.refresh_token || ''
  try { return (await api.get<User>('/api/v1/auth/me')).data } catch (e) { clearSession(); throw e }
}

const num = (v: unknown): number | null => ((typeof v !== 'number' && typeof v !== 'string') || String(v).trim() === '' || !Number.isFinite(Number(v)) ? null : Number(v))

// Ép kiểu số phòng khi backend trả numeric/Decimal dạng chuỗi.
export const coerceAsset = (a: Asset): Asset => ({ ...a,
  status: normalizeStatus(a.status), latitude: num(a.latitude), longitude: num(a.longitude), brightness: num(a.brightness), power_w: num(a.power_w) })

export async function listAllAssets(signal?: AbortSignal) {
  const rows: Asset[] = []
  for (let page = 1; ; page++) {
    const { data } = await api.get<{ items: Asset[]; total: number }>('/api/v1/assets', {
      params: { ...filters, page, pageSize: 200 }, signal,
    })
    rows.push(...data.items.map(coerceAsset))
    if (!data.items.length || data.total == null || rows.length >= data.total) break
  }
  return [...new Map(rows.map(row => [assetKey(row), row])).values()]
}

async function seriesForScope(s: Scope, hours: Hours, assetId: string | undefined, end: Date, signal?: AbortSignal) {
  const start = new Date(end.getTime() - hours * 3600000)
  const { data } = await api.get<{ items: Sample[] }>('/api/v1/analytics/telemetry/operations-series', {
    params: { ...s, ...(assetId ? { asset_id: assetId } : {}), start_time: start.toISOString(), end_time: end.toISOString(), bucket_s: stepSeconds(hours) },
    signal,
  })
  return data.items.map(i => ({ ...i, power_kw: num(i.power_kw), energy_kwh: num(i.energy_kwh) }))
}

/** Gọi từng site song song rồi cộng theo bucket (các site không chung thiết bị nên cộng là hợp lệ). */
export async function series(hours: Hours, scopes: Scope[], assetId: string | undefined, signal?: AbortSignal) {
  const end = new Date()
  const parts = await Promise.all(scopes.map(s => seriesForScope(s, hours, assetId, end, signal)))
  const merged = new Map<number, Sample>()
  const add = (a: number | null, b: number | null) => (a == null ? b : b == null ? a : a + b)
  for (const item of parts.flat()) {
    const t = Date.parse(item.bucket)
    if (!Number.isFinite(t) || t % (stepSeconds(hours) * 1000) !== 0)
      throw new Error('Mốc thời gian năng lượng không hợp lệ')
    const cur = merged.get(t)
    merged.set(t, cur ? {
      bucket: cur.bucket, power_kw: add(cur.power_kw, item.power_kw), energy_kwh: add(cur.energy_kwh, item.energy_kwh),
      power_assets: cur.power_assets + item.power_assets, energy_assets: cur.energy_assets + item.energy_assets,
    } : item)
  }
  // Preserve query object identity when a poll returns no new data in the same bucket.
  const step = stepSeconds(hours) * 1000
  return { end: Math.floor(end.getTime() / step) * step, samples: [...merged.values()] }
}

export async function sendDim(a: Asset, brightness: number) {
  const body = import.meta.env.VITE_DIM_FIELD === 'brightness_pct'
    ? { asset_id: a.asset_id, brightness_pct: brightness, priority: 'operator', expires_in_seconds: 60 }
    : { asset_id: a.asset_id, brightness, policy_version: 'v1.0' }
  const res = await api.post('/api/v1/controls/lighting/dim', body, { headers: { ...scope(a), 'Idempotency-Key': newId() } })
  if (res.status !== 202) throw new Error(`Phản hồi không đúng hợp đồng: HTTP ${res.status}`)
  return res.data as { command_id?: string; status?: string; duplicate?: boolean }
}

export async function commandState(a: Asset, id: string, signal?: AbortSignal) {
  const { data } = await api.get<CommandState>(`/api/v1/controls/lighting/commands/${encodeURIComponent(id)}`, { headers: scope(a), signal })
  if (data.command_id !== id) throw new Error('Command ID trả về không khớp')
  return data
}

/** Đường dẫn API cảnh báo AI. Có thể đổi qua VITE_ALERTS_PATH. */
export const alertsPath: string = import.meta.env.VITE_ALERTS_PATH || '/api/v1/alerts'

/** 404/405/501 nghĩa là backend chưa triển khai endpoint này (khác với lỗi tạm thời). */
export const isNotImplemented = (e: unknown) =>
  axios.isAxiosError(e) && [404, 405, 501].includes(e.response?.status ?? 0)

export async function listAlerts(signal?: AbortSignal) {
  const { data } = await api.get(alertsPath, { params: { ...filters, limit: 200 }, signal })
  return normalizeAlerts(data)
}

/* ------------------------------------------------------ nội dung LED (hợp đồng CoreAPIOpenAPI) */
const scopeHeaders = (s: Scope) => ({ 'X-Tenant-Id': s.tenant_id, 'X-Site-Id': s.site_id })
const CONTENT = '/api/v1/content'

export async function listContent(scope: Scope, signal?: AbortSignal) {
  const items = new Map<string, NonNullable<ReturnType<typeof normalizeContent>>>()
  for (let page = 1; ; page++) {
    const { data } = await api.get(CONTENT, { params: { page, pageSize: 100 }, headers: scopeHeaders(scope), signal })
    const result = normalizeContentPage(data)
    for (const item of result.items) items.set(item.contentId, item)
    if (page * 100 >= result.total || !result.items.length) return { ...result, items: [...items.values()] }
  }
}

export async function contentDetail(scope: Scope, id: string, signal?: AbortSignal) {
  return requireContent((await api.get(`${CONTENT}/${encodeURIComponent(id)}`, {
    headers: scopeHeaders(scope), signal,
  })).data)
}

function requireContent(data: unknown) {
  const c = normalizeContent(data)
  if (!c) throw new Error('Phản hồi nội dung không đúng hợp đồng: thiếu contentId')
  return c
}

export async function createContent(scope: Scope, body: Record<string, unknown>) {
  return requireContent((await api.post(CONTENT, body, { headers: scopeHeaders(scope) })).data)
}

export async function updateContent(scope: Scope, contentId: string, patch: Record<string, unknown>) {
  return requireContent((await api.patch(`${CONTENT}/${encodeURIComponent(contentId)}`, patch, { headers: scopeHeaders(scope) })).data)
}

export async function validateContent(scope: Scope, contentId: string) {
  return normalizeValidation((await api.post(`${CONTENT}/${encodeURIComponent(contentId)}/validate`, undefined, { headers: scopeHeaders(scope) })).data)
}

export async function submitApproval(scope: Scope, contentId: string, note: string) {
  const body = note.trim() ? { note: note.trim() } : {}
  return normalizeApproval((await api.post(`${CONTENT}/${encodeURIComponent(contentId)}/submit-approval`, body, { headers: scopeHeaders(scope) })).data)
}

export async function decideApproval(scope: Scope, approvalId: string, decision: 'approve' | 'reject', comment: string) {
  const body = { decision, ...(comment.trim() ? { comment: comment.trim() } : {}) }
  return normalizeApproval((await api.post(`/api/v1/approvals/${encodeURIComponent(approvalId)}/decision`, body, { headers: scopeHeaders(scope) })).data)
}

export async function publishContent(scope: Scope, contentId: string, req: { scheduleMode: 'immediate' | 'scheduled'; requestedStartAt?: string; note?: string }) {
  const body = { ...req, idempotencyKey: newId() }
  return normalizePublication((await api.post(`${CONTENT}/${encodeURIComponent(contentId)}/publish`, body, { headers: { ...scopeHeaders(scope), 'Idempotency-Key': body.idempotencyKey } })).data)
}

export async function revokeContent(scope: Scope, contentId: string, reason: string) {
  return normalizePublication((await api.post(`${CONTENT}/${encodeURIComponent(contentId)}/revoke`, { reason: reason.trim() }, { headers: scopeHeaders(scope) })).data)
}

export async function getPublication(scope: Scope, publicationId: string, signal?: AbortSignal) {
  return normalizePublication((await api.get(`/api/v1/publications/${encodeURIComponent(publicationId)}`, { headers: scopeHeaders(scope), signal })).data)
}

/* ------------------------------------------------- phát khẩn cấp • SCRUM-61 */
export const emergencyPath: string = import.meta.env.VITE_EMERGENCY_PATH || '/api/v1/emergency/broadcast'

/** Gọi từng site rồi gộp; mới nhất lên đầu. Ném lỗi nếu bất kỳ site nào lỗi (để hiện rõ, không che lỗi). */
export async function listEmergencies(scopes: Scope[], signal?: AbortSignal) {
  const parts = await Promise.all(scopes.map(async s => normalizeEmergencyList((await api.get(emergencyPath, { headers: scopeHeaders(s), signal })).data)))
  return parts.flat().sort((a, b) => (Date.parse(b.startedAt ?? '') || 0) - (Date.parse(a.startedAt ?? '') || 0))
}

/** idempotencyKey do giao diện giữ cố định cho mỗi lần mở hộp thoại, để bấm đúp không tạo hai lệnh. */
export async function createEmergency(scope: Scope, body: Record<string, unknown>, idempotencyKey: string) {
  try {
    return normalizeEmergency((await api.post(emergencyPath, body, { headers: { ...scopeHeaders(scope), 'Idempotency-Key': idempotencyKey } })).data)
  } catch (error) {
    // Do not keep the Axios request (which may contain an OTP) in the mutation cache.
    throw new Error(errorText(error))
  }
}

export async function cancelEmergency(scope: Scope, emergencyId: string, reason: string) {
  return normalizeEmergency((await api.post(`${emergencyPath}/${encodeURIComponent(emergencyId)}/cancel`, { reason: reason.trim() }, { headers: scopeHeaders(scope) })).data)
}
