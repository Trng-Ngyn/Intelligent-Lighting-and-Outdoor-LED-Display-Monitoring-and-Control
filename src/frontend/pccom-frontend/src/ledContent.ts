/**
 * Nội dung / playlist màn hình LED và luồng duyệt đa tầng.
 * Hợp đồng: docs/backend/SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml (tag "LED Content").
 * Backend Staging Complete CHƯA cài các route này; file chỉ chứa logic thuần, không gọi mạng.
 * Các trường đánh dấu [ĐỀ XUẤT] chưa có trong hợp đồng; xem docs/ui/LED_EMERGENCY_API_PROPOSAL.md.
 */
import { asArray, asNumber, asRecord, asString } from './jsonUtil'

export const STATUS_LABEL: Record<string, string> = {
  drafted: 'Bản nháp', validated: 'Đã kiểm tra kỹ thuật', approved: 'Đã duyệt', distributing: 'Đang phân phối', ready: 'Sẵn sàng phát',
  active: 'Đang phát', expired: 'Hết hạn', revoked: 'Đã thu hồi', failed: 'Lỗi phân phối',
}
export const statusLabel = (s: string) => STATUS_LABEL[s] ?? s
/** Trạng thái đã được đưa xuống thiết bị (đang hoặc sắp phát). */
export const LIVE_STATUSES = ['distributing', 'ready', 'active']
export const ENDED_STATUSES = ['expired', 'revoked', 'failed']
export const MEDIA_TYPES = [
  { value: 'video/mp4', label: 'Video H.264 / MP4' },
  { value: 'video/hevc', label: 'Video H.265 / HEVC' },
  { value: 'image/jpeg', label: 'Ảnh JPEG' },
  { value: 'image/png', label: 'Ảnh PNG' },
]

export type ContentItem = {
  contentId: string; tenantId: string | null; siteId: string | null; title: string; version: number; status: string
  authorId: string | null; contentHash: string | null; targetIds: string[]; startAt: string | null; endAt: string | null; timeZone: string | null
  createdAt: string | null; updatedAt: string | null
  // [ĐỀ XUẤT] backend cần trả thêm để xem trước và duyệt được từ trang web:
  description: string | null; mediaUri: string | null; mediaType: string | null; pendingApprovalId: string | null
  brightnessPolicyId: string | null; fallbackPolicyId: string | null; contentRightsReference: string | null
}
export type Approval = {
  approvalId: string; contentId: string; contentVersion: number | null; authorId: string | null; approverId: string | null
  status: string; note: string | null; createdAt: string | null; decidedAt: string | null
}
export type TargetResult = { targetId: string; status: string; message: string | null }
export type Publication = {
  publicationId: string; contentId: string; status: string; manifestId: string | null; requestedAt: string | null
  completedAt: string | null; perTargetResults: TargetResult[]
}
export type ValidationCheck = { name: string; passed: boolean; message: string | null }
export type ValidationResult = { passed: boolean; checks: ValidationCheck[]; previewUri: string | null; validatedAt: string | null }
export type ContentPage = { items: ContentItem[]; total: number; page: number; pageSize: number }

export function normalizeContent(raw: unknown): ContentItem | null {
  const r = asRecord(raw)
  const contentId = asString(r?.contentId)
  if (!r || !contentId) return null
  return {
    contentId, tenantId: asString(r.tenantId), siteId: asString(r.siteId), title: asString(r.title) ?? '(không có tiêu đề)',
    version: asNumber(r.version) ?? 1, status: asString(r.status) ?? 'unknown', authorId: asString(r.authorId), contentHash: asString(r.contentHash),
    targetIds: asArray(r.targetIds).filter((x): x is string => typeof x === 'string'), startAt: asString(r.startAt), endAt: asString(r.endAt),
    timeZone: asString(r.timeZone), createdAt: asString(r.createdAt), updatedAt: asString(r.updatedAt),
    description: asString(r.description), mediaUri: asString(r.mediaUri), mediaType: asString(r.mediaType), pendingApprovalId: asString(r.pendingApprovalId),
    brightnessPolicyId: asString(r.brightnessPolicyId), fallbackPolicyId: asString(r.fallbackPolicyId), contentRightsReference: asString(r.contentRightsReference),
  }
}

/** Ném lỗi khi sai hình dạng để lộ vi phạm hợp đồng thay vì lặng lẽ hiện danh sách rỗng. */
export function normalizeContentPage(payload: unknown): ContentPage {
  const root = asRecord(payload)
  const list = Array.isArray(payload) ? payload : Array.isArray(root?.items) ? (root!.items as unknown[]) : null
  if (!list) throw new Error('Phản hồi danh sách nội dung không đúng hợp đồng: thiếu mảng "items"')
  const items = list.flatMap(x => { const c = normalizeContent(x); return c ? [c] : [] })
  return { items, total: asNumber(root?.total) ?? items.length, page: asNumber(root?.page) ?? 1, pageSize: asNumber(root?.pageSize) ?? items.length }
}

export function normalizeApproval(raw: unknown): Approval {
  const r = asRecord(raw)
  const approvalId = asString(r?.approvalId)
  if (!r || !approvalId) throw new Error('Phản hồi duyệt không đúng hợp đồng: thiếu approvalId')
  return {
    approvalId, contentId: asString(r.contentId) ?? '', contentVersion: asNumber(r.contentVersion), authorId: asString(r.authorId), approverId: asString(r.approverId),
    status: asString(r.status) ?? 'unknown', note: asString(r.note), createdAt: asString(r.createdAt), decidedAt: asString(r.decidedAt),
  }
}

export function normalizePublication(raw: unknown): Publication {
  const r = asRecord(raw)
  const publicationId = asString(r?.publicationId)
  if (!r || !publicationId) throw new Error('Phản hồi xuất bản không đúng hợp đồng: thiếu publicationId')
  return {
    publicationId, contentId: asString(r.contentId) ?? '', status: asString(r.status) ?? 'unknown', manifestId: asString(r.manifestId),
    requestedAt: asString(r.requestedAt), completedAt: asString(r.completedAt),
    perTargetResults: asArray(r.perTargetResults).flatMap(x => {
      const t = asRecord(x)
      const targetId = asString(t?.targetId)
      return t && targetId ? [{ targetId, status: asString(t.status) ?? 'unknown', message: asString(t.message) }] : []
    }),
  }
}

export function normalizeValidation(raw: unknown): ValidationResult {
  const r = asRecord(raw)
  if (!r || typeof r.passed !== 'boolean') throw new Error('Phản hồi kiểm tra không đúng hợp đồng: thiếu "passed"')
  return {
    passed: r.passed, previewUri: asString(r.previewUri), validatedAt: asString(r.validatedAt),
    checks: asArray(r.checks).flatMap(x => {
      const c = asRecord(x)
      const name = asString(c?.name)
      return c && name ? [{ name, passed: c.passed === true, message: asString(c.message) }] : []
    }),
  }
}

/* ------------------------------------------------------------------ phân quyền + luồng */
export type Actor = { user_id: string; roles: string[] }
const hasRole = (u: Actor, ...roles: string[]) => u.roles.includes('ADMIN') || roles.some(r => u.roles.includes(r))

export type ActionState = { allowed: boolean; why: string | null }
export type ContentActions = Record<'edit' | 'validate' | 'submit' | 'approve' | 'publish' | 'revoke', ActionState>

const yes: ActionState = { allowed: true, why: null }
const no = (why: string): ActionState => ({ allowed: false, why })

/**
 * Quyền thao tác gợi ý cho giao diện (backend mới là nơi quyết định cuối cùng).
 * approvalId: lấy từ content.pendingApprovalId, hoặc từ phản hồi gửi duyệt trong phiên này.
 * Vai trò theo baseline 4 role của backend: ADMIN, OPERATOR, CONTENT_AUTHOR, CONTENT_APPROVER.
 */
export function contentActions(c: ContentItem, user: Actor, approvalId: string | null): ContentActions {
  const isAuthor = !!c.authorId && c.authorId === user.user_id
  const authorOk = hasRole(user, 'CONTENT_AUTHOR') && (user.roles.includes('ADMIN') || isAuthor)
  const edit = !['drafted', 'validated', 'approved'].includes(c.status)
    ? no(`Không sửa được khi nội dung ở trạng thái "${statusLabel(c.status)}"`)
    : !hasRole(user, 'CONTENT_AUTHOR') ? no('Cần vai trò CONTENT_AUTHOR')
    : !authorOk ? no('Chỉ tác giả được sửa nội dung') : yes
  const validate = !['drafted', 'validated'].includes(c.status) ? no('Chỉ kiểm tra được bản nháp hoặc bản đã kiểm tra')
    : !hasRole(user, 'CONTENT_AUTHOR', 'OPERATOR') ? no('Cần vai trò CONTENT_AUTHOR hoặc OPERATOR') : yes
  const submit = c.status !== 'validated' ? no('Cần kiểm tra kỹ thuật đạt trước khi gửi duyệt')
    : approvalId ? no('Đã có yêu cầu duyệt đang chờ')
    : !authorOk ? no('Chỉ tác giả (CONTENT_AUTHOR) được gửi duyệt') : yes
  const approve = c.status !== 'validated' ? no('Chưa có nội dung chờ duyệt')
    : !approvalId ? no('Chưa biết yêu cầu duyệt nào đang chờ (API chưa trả approvalId)')
    : !hasRole(user, 'CONTENT_APPROVER') ? no('Cần vai trò CONTENT_APPROVER')
    : isAuthor ? no('Người duyệt phải khác tác giả') : yes
  const publish = c.status !== 'approved' ? no('Chỉ xuất bản được nội dung đã duyệt')
    : !hasRole(user, 'OPERATOR') ? no('Cần vai trò OPERATOR') : yes
  const revoke = !LIVE_STATUSES.includes(c.status) ? no('Chỉ thu hồi được nội dung đã/đang phân phối')
    : !hasRole(user, 'OPERATOR') ? no('Cần vai trò OPERATOR') : yes
  return { edit, validate, submit, approve, publish, revoke }
}

export const WORKFLOW_STEPS = ['Soạn thảo', 'Kiểm tra kỹ thuật', 'Chờ duyệt', 'Đã duyệt', 'Phân phối', 'Đang phát'] as const
/** Chỉ số bước hiện tại (0..5), hoặc -1 nếu nội dung đã kết thúc (hết hạn/thu hồi/lỗi). */
export function workflowStage(c: ContentItem, approvalPending: boolean): number {
  if (ENDED_STATUSES.includes(c.status)) return -1
  if (c.status === 'active') return 5
  if (c.status === 'distributing' || c.status === 'ready') return 4
  if (c.status === 'approved') return 3
  if (c.status === 'validated') return approvalPending ? 2 : 1
  return 0
}

/* ------------------------------------------------------------------ danh sách phát */
export type Phase = 'playing' | 'scheduled' | 'distributing' | 'pending' | 'ended'
export const PHASE_LABEL: Record<Phase, string> = { playing: 'Đang phát', scheduled: 'Sắp phát', distributing: 'Đang phân phối', pending: 'Chưa lên lịch', ended: 'Đã kết thúc' }
export function phaseOf(c: ContentItem): Phase {
  if (c.status === 'active') return 'playing'
  if (c.status === 'ready') return 'scheduled'
  if (c.status === 'distributing') return 'distributing'
  if (ENDED_STATUSES.includes(c.status)) return 'ended'
  return 'pending'
}
export type Screen = { assetId: string; name: string }
export type PlaylistGroup = { screen: Screen; entries: ContentItem[] }

/**
 * Gom nội dung theo màn hình LED; trong mỗi màn hình xếp theo thời gian bắt đầu.
 * Một nội dung nhắm nhiều màn hình sẽ xuất hiện ở từng màn hình. Mục nhắm màn hình không có trong danh sách
 * (ví dụ ngoài phạm vi quyền) được gom vào nhóm "Màn hình không xác định" để không bị mất.
 */
export function buildPlaylists(contents: ContentItem[], screens: Screen[], includeEnded: boolean): PlaylistGroup[] {
  const visible = contents.filter(c => includeEnded || phaseOf(c) !== 'ended')
  const time = (c: ContentItem) => (c.startAt ? Date.parse(c.startAt) : NaN)
  const sorted = [...visible].sort((a, b) => (Number.isNaN(time(a)) ? Infinity : time(a)) - (Number.isNaN(time(b)) ? Infinity : time(b)) || a.title.localeCompare(b.title))
  const known = new Set(screens.map(s => s.assetId))
  const groups: PlaylistGroup[] = screens.map(screen => ({ screen, entries: sorted.filter(c => c.targetIds.includes(screen.assetId)) }))
  const orphans = sorted.filter(c => c.targetIds.length === 0 || c.targetIds.some(t => !known.has(t)))
  if (orphans.length) groups.push({ screen: { assetId: '?', name: 'Màn hình không xác định' }, entries: orphans })
  return groups
}

/* ------------------------------------------------------------------ biểu mẫu tạo/sửa */
export type ContentForm = {
  title: string; description: string; mediaUri: string; mediaType: string; targetIds: string[]
  startLocal: string; endLocal: string; timeZone: string; brightnessPolicyId: string; fallbackPolicyId: string; contentRightsReference: string
}
export const MIN_DURATION_SECONDS = 15 // docs G1: slot 15 hoặc 30 giây

const two = (n: number) => String(n).padStart(2, '0')
/** ISO UTC -> giá trị cho <input type="datetime-local"> theo múi giờ trình duyệt. */
export function isoToLocalInput(iso: string | null): string {
  const t = iso ? Date.parse(iso) : NaN
  if (Number.isNaN(t)) return ''
  const d = new Date(t)
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`
}
/** Giá trị datetime-local (giờ máy) -> ISO UTC; '' nếu sai. */
export function localInputToIso(value: string): string {
  const t = value ? new Date(value).getTime() : NaN
  return Number.isNaN(t) ? '' : new Date(t).toISOString()
}

export const emptyForm = (timeZone: string): ContentForm => ({
  title: '', description: '', mediaUri: '', mediaType: MEDIA_TYPES[0].value, targetIds: [], startLocal: '', endLocal: '', timeZone,
  brightnessPolicyId: '', fallbackPolicyId: '', contentRightsReference: '',
})
export const contentToForm = (c: ContentItem, fallbackTz: string): ContentForm => ({
  title: c.title, description: c.description ?? '', mediaUri: c.mediaUri ?? '', mediaType: c.mediaType ?? MEDIA_TYPES[0].value, targetIds: [...c.targetIds],
  startLocal: isoToLocalInput(c.startAt), endLocal: isoToLocalInput(c.endAt), timeZone: c.timeZone ?? fallbackTz,
  brightnessPolicyId: c.brightnessPolicyId ?? '', fallbackPolicyId: c.fallbackPolicyId ?? '', contentRightsReference: c.contentRightsReference ?? '',
})

export function validateContentForm(f: ContentForm, nowMs: number): Record<string, string> {
  const e: Record<string, string> = {}
  if (!f.title.trim()) e.title = 'Bắt buộc nhập tiêu đề'
  else if (f.title.length > 200) e.title = 'Tối đa 200 ký tự'
  if (f.description.length > 2000) e.description = 'Tối đa 2000 ký tự'
  try {
    const u = new URL(f.mediaUri.trim())
    if (u.protocol !== 'http:' && u.protocol !== 'https:') throw new Error('protocol')
  } catch { e.mediaUri = 'Cần đường dẫn http(s) hợp lệ tới tệp media' }
  if (!MEDIA_TYPES.some(m => m.value === f.mediaType)) e.mediaType = 'Chọn định dạng được hỗ trợ'
  if (!f.targetIds.length) e.targetIds = 'Chọn ít nhất một màn hình LED'
  if (!f.timeZone.trim()) e.timeZone = 'Bắt buộc nhập múi giờ IANA'
  const start = f.startLocal ? new Date(f.startLocal).getTime() : NaN
  const end = f.endLocal ? new Date(f.endLocal).getTime() : NaN
  if (Number.isNaN(start)) e.startLocal = 'Chọn thời điểm bắt đầu'
  if (Number.isNaN(end)) e.endLocal = 'Chọn thời điểm kết thúc'
  else if (end <= nowMs) e.endLocal = 'Thời điểm kết thúc đã ở quá khứ'
  if (!Number.isNaN(start) && !Number.isNaN(end) && !e.endLocal) {
    if (end <= start) e.endLocal = 'Kết thúc phải sau bắt đầu'
    else if ((end - start) / 1000 < MIN_DURATION_SECONDS) e.endLocal = `Khung phát tối thiểu ${MIN_DURATION_SECONDS} giây`
  }
  return e
}

const opt = (v: string) => (v.trim() ? v.trim() : undefined)
export function formToCreateBody(f: ContentForm): Record<string, unknown> {
  return {
    title: f.title.trim(), description: opt(f.description), mediaUri: f.mediaUri.trim(), mediaType: f.mediaType, targetIds: f.targetIds,
    startAt: localInputToIso(f.startLocal), endAt: localInputToIso(f.endLocal), timeZone: f.timeZone.trim(),
    brightnessPolicyId: opt(f.brightnessPolicyId), fallbackPolicyId: opt(f.fallbackPolicyId), contentRightsReference: opt(f.contentRightsReference),
  }
}

/** Chỉ gửi trường đã đổi (PATCH). Trường backend không trả về (undefined) coi như chưa biết: chỉ gửi khi người dùng nhập. */
export function formToPatch(original: ContentItem, f: ContentForm): Record<string, unknown> {
  const patch: Record<string, unknown> = {}
  const same = (a: string, b: string | null) => a.trim() === (b ?? '').trim()
  if (!same(f.title, original.title)) patch.title = f.title.trim()
  if (!same(f.description, original.description)) patch.description = f.description.trim()
  if (!same(f.mediaUri, original.mediaUri)) patch.mediaUri = f.mediaUri.trim()
  const a = [...f.targetIds].sort().join(','), b = [...original.targetIds].sort().join(',')
  if (a !== b) patch.targetIds = f.targetIds
  const start = localInputToIso(f.startLocal), end = localInputToIso(f.endLocal)
  if (start && Date.parse(start) !== Date.parse(original.startAt ?? '')) patch.startAt = start
  if (end && Date.parse(end) !== Date.parse(original.endAt ?? '')) patch.endAt = end
  if (!same(f.timeZone, original.timeZone)) patch.timeZone = f.timeZone.trim()
  if (!same(f.brightnessPolicyId, original.brightnessPolicyId)) patch.brightnessPolicyId = f.brightnessPolicyId.trim()
  if (!same(f.fallbackPolicyId, original.fallbackPolicyId)) patch.fallbackPolicyId = f.fallbackPolicyId.trim()
  if (!same(f.contentRightsReference, original.contentRightsReference)) patch.contentRightsReference = f.contentRightsReference.trim()
  return patch
}
