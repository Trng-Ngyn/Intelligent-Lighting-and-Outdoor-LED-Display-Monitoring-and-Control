import { asArray, asNumber, asRecord, asString } from './jsonUtil.ts'

export const STATUS_LABEL: Record<string, string> = {
  draft: 'Bản nháp', review: 'Chờ duyệt', approved: 'Đã duyệt', scheduled: 'Đã lên lịch',
  active: 'Đang phát', expired: 'Hết hạn', revoked: 'Đã thu hồi', failed: 'Lỗi phân phối',
}
export const statusLabel = (s: string) => STATUS_LABEL[s] ?? s
/** Trạng thái đã được đưa xuống thiết bị (đang hoặc sắp phát). */
export const LIVE_STATUSES = ['scheduled', 'active']
export const ENDED_STATUSES = ['expired', 'revoked', 'failed']
export const MEDIA_TYPES = [
  { value: 'video/mp4', label: 'Video H.264 / MP4' },
  { value: 'video/hevc', label: 'Video H.265 / HEVC' },
  { value: 'image/jpeg', label: 'Ảnh JPEG' },
  { value: 'video/webm', label: 'Video WebM' },
  { value: 'image/webp', label: 'Ảnh WebP' },
  { value: 'image/png', label: 'Ảnh PNG' },
]

export type PlaylistItem = {
  title: string; mediaUri: string; mediaType: string; durationSec: number; orderIndex: number
  itemId?: string; sha256?: string | null; fileSizeBytes?: number; widthPx?: number; heightPx?: number; transition?: string
}
export type ContentItem = {
  playlistItems: PlaylistItem[]; authorUsername: string | null; lastRejectionReason: string | null
  validationStatus: string | null; validation: ValidationResult | null; latestPublication: Publication | null
  approvals: Approval[]
  contentId: string; tenantId: string | null; siteId: string | null; title: string; version: number; status: string
  authorId: string | null; contentHash: string | null; targetIds: string[]; startAt: string | null; endAt: string | null; timeZone: string | null
  createdAt: string | null; updatedAt: string | null
  description: string | null; mediaUri: string | null; mediaType: string | null; pendingApprovalId: string | null
  brightnessPolicyId: string | null; fallbackPolicyId: string | null; contentRightsReference: string | null
}
export type Approval = {
  comment: string | null; approverUsername: string | null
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
    authorUsername: asString(r.authorUsername), lastRejectionReason: asString(r.lastRejectionReason),
    validationStatus: asString(r.validationStatus),
    validation: typeof asRecord(r.validationResult)?.passed === 'boolean' ? normalizeValidation(r.validationResult) : null,
    latestPublication: r.latestPublication ? normalizePublication(r.latestPublication) : null,
    approvals: asArray(r.approvalHistory).map(normalizeApproval),
    playlistItems: asArray(r.playlistItems).map((rawItem, i) => {
      const item = asRecord(rawItem)
      if (!item || !asString(item.mediaUri) || !asString(item.mediaType)) throw new Error('Thiếu thông tin tệp trong playlist')
      return {
        ...item, title: asString(item.title) ?? `Mục ${i+1}`, mediaUri: asString(item.mediaUri)!, mediaType: asString(item.mediaType)!,
        durationSec: asNumber(item.durationSec) ?? 15, orderIndex: asNumber(item.orderIndex) ?? i,
      } as PlaylistItem
    }).sort((a, b) => a.orderIndex - b.orderIndex),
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
    comment: asString(r.comment), approverUsername: asString(r.approverUsername),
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

// The API enforces permissions. UI additionally prevents self approval for all roles.
export function contentActions(c: ContentItem, user: Actor, approvalId = c.pendingApprovalId): ContentActions {
  const isAuthor = c.authorId === user.user_id
  const author = user.roles.includes('ADMIN') || (isAuthor && hasRole(user, 'CONTENT_AUTHOR'))
  const edit = !['draft', 'review', 'approved', 'failed'].includes(c.status)
    ? no('Không thể sửa ở trạng thái này') : !author ? no('Chỉ tác giả hoặc quản trị viên được sửa') : yes
  const validate = !['draft', 'failed'].includes(c.status) ? no('Chỉ kiểm tra bản nháp hoặc bản lỗi')
    : !hasRole(user, 'CONTENT_AUTHOR') ? no('Cần quyền soạn nội dung') : yes
  const submit = c.status !== 'draft' ? no('Chỉ bản nháp được gửi duyệt')
    : !author ? no('Chỉ tác giả hoặc quản trị viên được gửi duyệt') : yes
  const approve = c.status !== 'review' || !approvalId ? no('Chưa có yêu cầu chờ duyệt')
    : !c.authorId || isAuthor ? no('Người duyệt phải khác tác giả')
    : !hasRole(user, 'CONTENT_APPROVER') ? no('Cần quyền duyệt nội dung') : yes
  const publish = c.status !== 'approved' ? no('Chỉ xuất bản được nội dung đã duyệt')
    : !hasRole(user, 'OPERATOR', 'CONTENT_PUBLISHER') ? no('Cần quyền xuất bản') : yes
  const revoke = !['approved', ...LIVE_STATUSES].includes(c.status) ? no('Nội dung chưa được duyệt hoặc đã kết thúc')
    : !hasRole(user, 'OPERATOR', 'CONTENT_PUBLISHER', 'CONTENT_APPROVER') ? no('Cần quyền thu hồi') : yes
  return { edit, validate, submit, approve, publish, revoke }
}

export const WORKFLOW_STEPS = ['Soạn thảo', 'Kiểm tra kỹ thuật', 'Chờ duyệt', 'Đã duyệt', 'Đã lên lịch', 'Đang phát'] as const
export function workflowStage(c: ContentItem): number {
  if (c.status === 'draft') return c.validationStatus === 'passed' ? 1 : 0
  return ({ review: 2, approved: 3, scheduled: 4, active: 5 } as Record<string, number>)[c.status] ?? -1
}

export type Phase = 'playing' | 'scheduled' | 'pending' | 'ended'
export const PHASE_LABEL: Record<Phase, string> = {
  playing: 'Đang phát', scheduled: 'Sắp phát', pending: 'Chưa lên lịch', ended: 'Đã kết thúc'
}
export function phaseOf(c: ContentItem): Phase {
  if (c.status === 'active') return 'playing'
  if (c.status === 'scheduled') return 'scheduled'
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
  title: string; description: string; playlistItems: PlaylistItem[]; targetIds: string[]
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

export const newItem = (index: number): PlaylistItem => ({
  title: '', mediaType: MEDIA_TYPES[0].value, mediaUri: '', durationSec: 15, orderIndex: index,
})
export const emptyForm = (timeZone: string): ContentForm => ({
  title: '', description: '', playlistItems: [newItem(0)], targetIds: [], startLocal: '', endLocal: '', timeZone,
  brightnessPolicyId: '', fallbackPolicyId: '', contentRightsReference: '',
})
export const contentToForm = (c: ContentItem, fallbackTz: string): ContentForm => ({
  title: c.title, description: c.description ?? '', targetIds: [...c.targetIds],
  playlistItems: c.playlistItems.length ? c.playlistItems.map(item => ({ ...item })) :
    [{ ...newItem(0), title: c.title, mediaUri: c.mediaUri ?? '', mediaType: c.mediaType ?? MEDIA_TYPES[0].value }],
  startLocal: isoToLocalInput(c.startAt), endLocal: isoToLocalInput(c.endAt), timeZone: c.timeZone ?? fallbackTz,
  brightnessPolicyId: c.brightnessPolicyId ?? '', fallbackPolicyId: c.fallbackPolicyId ?? '', contentRightsReference: c.contentRightsReference ?? '',
})
export function validMediaUrl(uri: string) {
  try {
    const url = new URL(uri.trim())
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && uri.trim().length <= 1024
  } catch { return false }
}

export function validateContentForm(f: ContentForm, nowMs: number): Record<string, string> {
  const e: Record<string, string> = {}
  if (!f.title.trim()) e.title = 'Bắt buộc nhập tiêu đề'
  else if (f.title.length > 200) e.title = 'Tối đa 200 ký tự'
  if (f.description.length > 2000) e.description = 'Tối đa 2000 ký tự'
  if (!f.playlistItems.length || f.playlistItems.length > 200) e.playlistItems = 'Cần từ 1 đến 200 mục'
  f.playlistItems.forEach((item, i) => {
    if (!validMediaUrl(item.mediaUri)) e[`mediaUri${i}`] = 'Cần đường dẫn HTTP hoặc HTTPS hợp lệ'
    if (!MEDIA_TYPES.some(m => m.value === item.mediaType)) e[`mediaType${i}`] = 'Chọn định dạng được hỗ trợ'
    if (!Number.isInteger(item.durationSec) || item.durationSec < 1 || item.durationSec > 3600)
      e[`duration${i}`] = 'Thời lượng phải từ 1 đến 3600 giây'
  })
  if (f.contentRightsReference.trim().length > 256) e.contentRightsReference = 'Tối đa 256 ký tự'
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
function orderedItems(f: ContentForm) {
  return f.playlistItems.map((item, i) => ({
    ...item, title: item.title.trim() || f.title.trim(), mediaUri: item.mediaUri.trim(), orderIndex: i,
  }))
}
export function formToCreateBody(f: ContentForm): Record<string, unknown> {
  const playlistItems = orderedItems(f)
  const first = playlistItems[0]
  return {
    title: f.title.trim(), description: opt(f.description), playlistItems, targetIds: f.targetIds,
    mediaUri: first.mediaUri, mediaType: first.mediaType, durationSec: first.durationSec,
    startAt: localInputToIso(f.startLocal), endAt: localInputToIso(f.endLocal), timeZone: f.timeZone.trim(),
    brightnessPolicyId: opt(f.brightnessPolicyId), fallbackPolicyId: opt(f.fallbackPolicyId), contentRightsReference: opt(f.contentRightsReference),
  }
}

// Compare wall-clock fields as displayed, to preserve seconds on an unrelated edit.
export function formToPatch(original: ContentItem, f: ContentForm): Record<string, unknown> {
  const patch: Record<string, unknown> = {}
  const prior = contentToForm(original, f.timeZone)
  for (const key of ['title', 'description', 'timeZone', 'contentRightsReference', 'brightnessPolicyId', 'fallbackPolicyId'] as const) {
    if (prior[key].trim() === f[key].trim()) continue
    patch[key] = f[key].trim() || (key === 'contentRightsReference' ? null :
      key === 'brightnessPolicyId' ? 'default-outdoor-cap' : key === 'fallbackPolicyId' ? 'default-safe-fallback' : '')
  }
  if (JSON.stringify(orderedItems(f)) !== JSON.stringify(orderedItems(prior))) {
    const body = formToCreateBody(f)
    for (const key of ['mediaUri', 'mediaType', 'durationSec', 'playlistItems']) patch[key] = body[key]
  }
  if ([...f.targetIds].sort().join() !== [...original.targetIds].sort().join()) patch.targetIds = f.targetIds
  if (f.startLocal !== prior.startLocal) patch.startAt = localInputToIso(f.startLocal)
  if (f.endLocal !== prior.endLocal) patch.endAt = localInputToIso(f.endLocal)
  return patch
}
