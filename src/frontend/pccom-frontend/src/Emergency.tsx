import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import Modal from './Modal'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { cancelEmergency, createEmergency, errorText, newId, rolesAt, scopesOf } from './api'
import type { Asset, Scope, User } from './api'
import { Countdown } from './EmergencyBanner'
import {
  EMERGENCY_STATUS_LABEL, LATENCY_TARGET_SECONDS, SEVERITIES, TARGET_STATUS_LABEL, TTL_OPTIONS,
  broadcastLatency, canTriggerEmergency, emptyEmergencyForm, formToBody, isActiveEmergency, validateEmergencyForm,
} from './emergencyModel'
import type { Emergency, EmergencyForm } from './emergencyModel'

export type EmergencyFeed = {
  items?: Emergency[]
  error: unknown
  isPending: boolean
  isFetching: boolean
  updatedAt: number
  refetch: () => void
  /** Backend trả 404/405/501: endpoint chưa tồn tại. */
  notImplemented: boolean
  path: string
}

const siteKey = (s: Scope) => `${s.tenant_id}/${s.site_id}`
const fmt = (iso: string | null) => (iso && !Number.isNaN(Date.parse(iso)) ? new Date(iso).toLocaleString('vi-VN') : '—')

/** Xem trước đúng như màn hình LED sẽ hiển thị: nền đỏ/vàng, chữ trắng lớn, biểu tượng cảnh báo (docs G1 mục III.2). */
export function EmergencyPreview({ message, severity }: { message: string; severity: string }) {
  return (
    <div role="group" className={`led-frame emergency-preview ${severity === 'warning' ? 'sev-warning' : 'sev-critical'}`} aria-label="Xem trước màn hình LED">
      <span className="emergency-icon" aria-hidden="true">⚠</span>
      <span className="emergency-text">{message.trim() || 'Nội dung thông điệp khẩn cấp'}</span>
    </div>
  )
}

function TriggerDialog({ scope, screens, user, onClose }: { scope: Scope; screens: Asset[]; user: User; onClose: () => void }) {
  const qc = useQueryClient()
  const siteScreens = screens.filter(s => siteKey(s) === siteKey(scope))
  const [form, setForm] = useState<EmergencyForm>(() => ({ ...emptyEmergencyForm(), method: user.mfa_enabled === false ? 'dual' : 'totp' }))
  const [touched, setTouched] = useState(false)
  // Giữ một khóa cho cả lần mở hộp thoại: bấm đúp không tạo hai lệnh khẩn cấp.
  const [idempotencyKey] = useState(() => newId())
  const errors = validateEmergencyForm(form)
  if (form.method === 'dual' && user.username && form.secondaryUsername.trim().toLowerCase() === user.username.toLowerCase())
    errors.secondaryUsername = 'Người xác nhận phải dùng tài khoản khác'
  if (form.targetIds.some(id => !siteScreens.some(s => s.asset_id === id))) errors.targetIds = 'Danh sách màn hình đã thay đổi. Hãy mở lại hộp thoại.'
  const valid = Object.keys(errors).length === 0
  const set = <K extends keyof EmergencyForm>(k: K, v: EmergencyForm[K]) => setForm(f => ({
    ...f, ...(k === 'method' ? { mfaCode: '', secondaryUsername: '', secondaryPassword: '' } : {}),
    ...(k !== 'confirmed' && k !== 'mfaCode' && k !== 'secondaryPassword' ? { confirmed: false } : {}), [k]: v,
  }))
  const mutation = useMutation({
    gcTime: 0,
    onError: () => setForm(f => ({ ...f, mfaCode: '', secondaryPassword: '', confirmed: false })),
    mutationFn: () => createEmergency(scope, formToBody(form), idempotencyKey),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['emergency'] }); onClose() },
  })
  const ttlLabel = TTL_OPTIONS.find(o => o.seconds === form.ttlSeconds)?.label ?? ''
  const show = (k: string) => touched && errors[k]
  const validation = (key: string) => ({
    'aria-invalid': !!show(key), 'aria-describedby': show(key) ? 'err-' + key : undefined,
  })

  return (
    <Modal close={onClose} busy={mutation.isPending} titleId="em-title">
        <h2 id="em-title" className="bad">Phát khẩn cấp lên màn hình LED</h2>
        <p className="muted">Hành động này ngắt toàn bộ danh sách phát thương mại trên các màn hình đã chọn và được ghi vào nhật ký kiểm toán. Chỉ thực hiện khi có lệnh của cơ quan có thẩm quyền.</p>
        <label className="field">Tiêu đề cảnh báo
          <input maxLength={120} {...validation('title')} value={form.title} onChange={e => set('title', e.target.value)} />
          {show('title') && <small id="err-title" className="bad">{errors.title}</small>}
        </label>
        <EmergencyPreview message={form.message} severity={form.severityLevel} />
        <div className="form-grid">
          <label className="field">Mức độ
            <select value={form.severityLevel} onChange={e => set('severityLevel', e.target.value)}>
              {SEVERITIES.map(s => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </label>
          <label className="field">Thời gian hiệu lực (TTL)
            <select value={form.ttlSeconds} onChange={e => set('ttlSeconds', Number(e.target.value))}>
              {TTL_OPTIONS.map(o => <option key={o.seconds} value={o.seconds}>{o.label}</option>)}
            </select>
          </label>
        </div>
        <label className="field">Thông điệp hiển thị trên màn hình ({form.message.trim().length}/200)
          <input {...validation('message')} value={form.message} maxLength={200} onChange={e => set('message', e.target.value)} placeholder="Ví dụ: BÃO KHẨN CẤP: TÌM NƠI TRÚ ẨN AN TOÀN" />
          {show('message') && <small id="err-message" className="bad">{errors.message}</small>}
        </label>
        <label className="field">Lý do / căn cứ ra lệnh
          <textarea rows={2} {...validation('emergencyReason')} value={form.emergencyReason} onChange={e => set('emergencyReason', e.target.value)} />
          {show('emergencyReason') && <small id="err-emergencyReason" className="bad">{errors.emergencyReason}</small>}
        </label>
        <label className="field">Cơ quan / người có thẩm quyền ra lệnh
          <input maxLength={160} {...validation('approvalAuthority')} value={form.approvalAuthority} onChange={e => set('approvalAuthority', e.target.value)} placeholder="Ví dụ: Ban chỉ huy Phòng chống thiên tai TP" />
          {show('approvalAuthority') && <small id="err-approvalAuthority" className="bad">{errors.approvalAuthority}</small>}
        </label>
        <fieldset className="field">
          <legend>Màn hình LED áp dụng ({form.targetIds.length}/{siteScreens.length})</legend>
          {siteScreens.map(s => (
            <label key={s.asset_id} className="check">
              <input type="checkbox" {...validation('targetIds')} checked={form.targetIds.includes(s.asset_id)}
                onChange={e => set('targetIds', e.target.checked ? [...form.targetIds, s.asset_id] : form.targetIds.filter(x => x !== s.asset_id))} />
              {s.asset_code} · {s.location_name ?? 'Chưa có tên vị trí'}
            </label>
          ))}
          {show('targetIds') && <small id="err-targetIds" className="bad">{errors.targetIds}</small>}
        </fieldset>
        <fieldset className="field" disabled={mutation.isPending}>
          <legend>Xác thực phát khẩn cấp</legend>
          <label className="field">Phương thức xác thực
            <select value={form.method} onChange={e => set('method', e.target.value === 'dual' ? 'dual' : 'totp')}>
              <option value="totp">Mã TOTP</option>
              <option value="dual">Người thứ hai xác nhận</option>
            </select>
          </label>
          {form.method === 'totp' ? (
            <label className="field">Mã TOTP 6 chữ số
              <input type="text" autoComplete="one-time-code" inputMode="numeric" maxLength={12}
                {...validation('mfaCode')} value={form.mfaCode} onChange={e => set('mfaCode', e.target.value.replace(/\s/g, ''))} />
              {show('mfaCode') && <small id="err-mfaCode" className="bad">{errors.mfaCode}</small>}
            </label>
          ) : (
            <>
              <p className="muted">Người được phân quyền xác nhận trực tiếp bằng tài khoản riêng.</p>
              <label className="field">Tài khoản xác nhận
                <input autoComplete="off" maxLength={128} {...validation('secondaryUsername')} value={form.secondaryUsername} onChange={e => set('secondaryUsername', e.target.value)} />
                {show('secondaryUsername') && <small id="err-secondaryUsername" className="bad">{errors.secondaryUsername}</small>}
              </label>
              <label className="field">Mật khẩu xác nhận
                <input type="password" autoComplete="off" {...validation('secondaryPassword')} value={form.secondaryPassword} onChange={e => set('secondaryPassword', e.target.value)} />
                {show('secondaryPassword') && <small id="err-secondaryPassword" className="bad">{errors.secondaryPassword}</small>}
              </label>
            </>
          )}
        </fieldset>
        <label className="check">
          <input type="checkbox" {...validation('confirmed')} checked={form.confirmed} onChange={e => set('confirmed', e.target.checked)} />
          Tôi xác nhận có lệnh phát khẩn cấp từ cơ quan có thẩm quyền và hiểu rằng nội dung thương mại sẽ bị ngắt trong {ttlLabel}.
        </label>
        {show('confirmed') && <small id="err-confirmed" className="bad">{errors.confirmed}</small>}
        {mutation.isError && <p role="alert" className="bad">{errorText(mutation.error)}</p>}
        <div className="modal-actions">
          <button type="button" onClick={onClose} disabled={mutation.isPending}>Hủy bỏ</button>
          <button type="button" className="danger" disabled={mutation.isPending}
            onClick={event => {
              setTouched(true)
              if (valid) { mutation.mutate(); return }
              const dialog = event.currentTarget.closest('dialog')
              requestAnimationFrame(() => dialog?.querySelector<HTMLElement>('[aria-invalid=true]')?.focus())
            }}>
            {mutation.isPending ? 'Đang gửi lệnh…' : 'PHÁT KHẨN CẤP NGAY'}
          </button>
        </div>
    </Modal>
  )
}

function CancelDialog({ scope, emergency, onClose }: { scope: Scope; emergency: Emergency; onClose: () => void }) {
  const qc = useQueryClient()
  const [reason, setReason] = useState('')
  const mutation = useMutation({
    mutationFn: () => cancelEmergency(scope, emergency.emergencyId, reason),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['emergency'] }); onClose() },
  })
  const ok = reason.trim().length >= 3
  return (
    <Modal close={onClose} busy={mutation.isPending} titleId="cx-title">
        <h2 id="cx-title">Hủy phát khẩn cấp sớm</h2>
        <p className="muted">Các màn hình sẽ quay lại danh sách phát thương mại. Lý do được ghi vào nhật ký kiểm toán.</p>
        <label className="field">Lý do hủy
          <input value={reason} onChange={e => setReason(e.target.value)} placeholder="Ví dụ: báo động giả, tình huống đã được kiểm soát" />
        </label>
        {mutation.isError && <p role="alert" className="bad">{errorText(mutation.error)}</p>}
        <div className="modal-actions">
          <button type="button" onClick={onClose} disabled={mutation.isPending}>Quay lại</button>
          <button type="button" className="danger" disabled={!ok || mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? 'Đang hủy…' : 'Xác nhận hủy phát khẩn cấp'}
          </button>
        </div>
    </Modal>
  )
}

export default function EmergencyPage({ user, screens, feed }: { user: User; screens: Asset[]; feed: EmergencyFeed }) {
  const scopes = scopesOf(screens)
  const [params] = useSearchParams()
  const [selected, setSelected] = useState(params.get('site') ?? '')
  const scope = selected ? scopes.find(s => siteKey(s) === selected) : scopes[0]
  const [dialog, setDialog] = useState<{ scope: string; cancelId?: string } | null>(null)
  const allowed = canTriggerEmergency(rolesAt(user, scope))
  const items = (feed.items ?? []).filter(e => scope && e.tenantId === scope.tenant_id && e.siteId === scope.site_id)
  const active = items.find(e => isActiveEmergency(e) && e.emergencyId === params.get('broadcast')) ?? items.find(isActiveEmergency)
  // A recovered request must not reopen a form carrying an old target or second factor.
  useEffect(() => {
    if (!dialog) return
    if (!allowed || !scope || dialog.scope !== siteKey(scope) ||
        (dialog.cancelId ? dialog.cancelId !== active?.emergencyId : active || feed.error)) setDialog(null)
  }, [scope, allowed, dialog, active, feed.error])
  const latency = active ? broadcastLatency(active) : null
  const screenName = (id: string) => screens.find(s => s.asset_id === id)?.asset_code ?? id.slice(0, 8)

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">ƯU TIÊN PHÁT · DSP 08</p>
          <h2>Phát khẩn cấp màn hình LED</h2>
        </div>
        <div className="controls">
          {(scopes.length > 1 || (!scope && scopes.length > 0)) && (
            <label className="filter">Khu vực<select value={scope ? siteKey(scope) : ''} onChange={e => setSelected(e.target.value)}>
              {!scope && <option value="">Chọn khu vực</option>}
              {scopes.map(s => <option key={siteKey(s)} value={siteKey(s)}>Site {s.site_id.slice(0, 8)}</option>)}
            </select></label>
          )}
          <span className="muted">Cập nhật · {feed.updatedAt ? new Date(feed.updatedAt).toLocaleTimeString('vi-VN') : '—'}</span>
          <button onClick={() => !feed.isFetching && feed.refetch()} aria-disabled={feed.isFetching}>Làm mới</button>
        </div>
      </div>

      {feed.notImplemented && (
        <div role="alert" className="notice error">
          <span>Backend Staging chưa có API phát khẩn cấp (<code>{feed.path}</code> trả 404/405/501). Không thể phát hay hiển thị lệnh khẩn cấp thật.</span>
        </div>
      )}
      {!feed.notImplemented && !!feed.error && <div role="alert" className="notice error"><span>Không tải được trạng thái khẩn cấp: {errorText(feed.error)}</span></div>}
      {!allowed && <div className="notice"><span>Tài khoản không có quyền phát khẩn cấp (cần ADMIN hoặc OPERATOR). Bạn chỉ xem được trạng thái.</span></div>}
      {!scope && <div className="notice"><span>Chưa xác định được màn hình LED tại khu vực này.</span></div>}

      {active ? (
        <div className="panel emergency-active">
          <div className="section-title">
            <h3 className="bad">⚠ {EMERGENCY_STATUS_LABEL[active.status] ?? active.status}</h3>
            {allowed && scope && <button className="danger" onClick={() => setDialog({ scope: siteKey(scope), cancelId: active.emergencyId })}>Hủy phát khẩn cấp</button>}
          </div>
          <p>{active.title} · {active.authMethod === 'dual_control' ? 'Hai người xác nhận' : active.authMethod === 'totp' ? 'Xác thực TOTP' : active.authMethod ?? 'Chưa rõ phương thức xác thực'}</p>
          <EmergencyPreview message={active.message ?? ''} severity={active.severityLevel ?? 'critical'} />
          <p className="muted">Thời gian còn lại (thời hạn {active.ttlSeconds != null ? `${Math.round(active.ttlSeconds / 60)} phút` : '—'}):</p>
          <Countdown emergency={active} receivedAt={feed.updatedAt} large />
          {active.ttlRequestedSeconds != null && active.ttlSeconds != null && active.ttlRequestedSeconds !== active.ttlSeconds && (
            <p className="muted">Lưu ý: backend áp TTL {active.ttlSeconds} giây khác với {active.ttlRequestedSeconds} giây đã yêu cầu.</p>
          )}
          <p className="muted">Sau khi hết hạn, máy chủ gửi lệnh khôi phục. Kiểm tra trạng thái thiết bị để xác nhận.</p>
          <div className="table-wrap" role="region" tabIndex={0} aria-label="Trạng thái từng màn hình">
            <table>
              <thead><tr><th>Màn hình</th><th>Trạng thái</th><th>Độ trễ hiển thị</th></tr></thead>
              <tbody>
                {active.targets.map(t => (
                  <tr key={t.targetId}>
                    <td>{screenName(t.targetId)}</td>
                    <td><span className={`badge ${t.status === 'active' ? 'info' : t.status === 'failed' ? 'critical' : ''}`}>{TARGET_STATUS_LABEL[t.status] ?? t.status}</span></td>
                    <td>{t.latencySeconds == null ? '—' : <span className={t.latencySeconds < LATENCY_TARGET_SECONDS ? 'good' : 'bad'}>{t.latencySeconds.toFixed(1)} giây</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {latency
            ? <p className={latency.withinTarget ? 'good' : 'bad'}>Toàn bộ màn hình hiển thị sau {latency.seconds.toFixed(1)} giây ({latency.withinTarget ? `đạt chỉ tiêu < ${LATENCY_TARGET_SECONDS} giây` : `vượt chỉ tiêu ${LATENCY_TARGET_SECONDS} giây`}).</p>
            : <p className="muted">Chưa đủ số liệu về độ trễ hiển thị. Xem trạng thái từng màn hình ở trên.</p>}
          <p className="muted">Lý do: {active.emergencyReason ?? '—'} · Cơ quan ra lệnh: {active.approvalAuthority ?? '—'} · Bắt đầu: {fmt(active.startedAt)}</p>
        </div>
      ) : (
        <div className="panel">
          <p className="muted">{feed.error || feed.isPending || !scope ? 'Chưa xác định trạng thái phát khẩn cấp.' : 'Hiện không có lệnh phát khẩn cấp nào đang hiệu lực ở site này.'}</p>
          <button className="danger big-button" disabled={!allowed || !scope || feed.notImplemented || feed.isPending || !!feed.error} onClick={() => setDialog({ scope: siteKey(scope) })}
            title={!allowed ? 'Cần vai trò ADMIN hoặc OPERATOR' : feed.notImplemented ? 'Backend chưa có API phát khẩn cấp' : undefined}>
            ⚠ Kích hoạt phát khẩn cấp
          </button>
        </div>
      )}

      <div className="panel mt-4">
        <h3>Lịch sử phát khẩn cấp gần đây</h3>
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Lịch sử lệnh khẩn cấp">
          <table>
            <thead><tr><th>Bắt đầu</th><th>Mức độ</th><th>Thông điệp</th><th>Cơ quan ra lệnh</th><th>TTL</th><th>Trạng thái</th></tr></thead>
            <tbody>
              {items.map(e => (
                <tr key={e.emergencyId}>
                  <td>{fmt(e.startedAt)}</td>
                  <td><span className={`badge ${e.severityLevel === 'critical' ? 'critical' : 'warning'}`}>{e.severityLevel === 'critical' ? 'Nghiêm trọng' : e.severityLevel === 'high' ? 'Cao' : 'Cảnh báo'}</span></td>
                  <td>{e.message ?? '—'}</td>
                  <td>{e.approvalAuthority ?? '—'}</td>
                  <td>{e.ttlSeconds != null ? `${Math.round(e.ttlSeconds / 60)} phút` : '—'}</td>
                  <td>{EMERGENCY_STATUS_LABEL[e.status] ?? e.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!items.length && <p className="muted">{feed.items ? 'Chưa có lệnh khẩn cấp nào ở site này.' : 'Chưa có dữ liệu.'}</p>}
        </div>
      </div>

      {dialog && !dialog.cancelId && allowed && !active && !feed.error && scope && dialog.scope === siteKey(scope) && <TriggerDialog key={siteKey(scope)} user={user} scope={scope} screens={screens} onClose={() => setDialog(null)} />}
      {dialog && allowed && scope && dialog.scope === siteKey(scope) && active && dialog.cancelId === active.emergencyId && <CancelDialog key={active.emergencyId} scope={scope} emergency={active} onClose={() => setDialog(null)} />}
    </section>
  )
}
