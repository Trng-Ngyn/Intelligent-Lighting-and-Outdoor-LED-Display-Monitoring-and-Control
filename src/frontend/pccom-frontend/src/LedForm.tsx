import { useState } from 'react'
import { MEDIA_TYPES, validateContentForm } from './ledContent'
import type { ContentForm } from './ledContent'
import type { Asset } from './api'
import LedPreview from './LedPreview'

/** Biểu mẫu tạo hoặc sửa nội dung. Ở chế độ sửa, định dạng media không đổi được (hợp đồng ContentUpdate không có mediaType). */
export default function LedForm({ mode, screens, initial, busy, error, onSubmit, onCancel }: {
  mode: 'create' | 'edit'
  screens: Asset[]
  initial: ContentForm
  busy: boolean
  error: string
  onSubmit: (form: ContentForm) => void
  onCancel: () => void
}) {
  const [form, setForm] = useState<ContentForm>(initial)
  const [touched, setTouched] = useState(false)
  const errors = validateContentForm(form, Date.now())
  const set = <K extends keyof ContentForm>(k: K, v: ContentForm[K]) => setForm(f => ({ ...f, [k]: v }))
  const show = (k: string) => touched && errors[k] && <small className="bad">{errors[k]}</small>

  return (
    <form className="panel" onSubmit={e => { e.preventDefault(); setTouched(true); if (!Object.keys(errors).length) onSubmit(form) }}>
      <h3>{mode === 'create' ? 'Tạo nội dung mới' : 'Sửa nội dung'}</h3>
      {mode === 'edit' && <p className="muted">Sửa nội dung làm yêu cầu duyệt cũ mất hiệu lực: nội dung quay về bản nháp và cần kiểm tra, gửi duyệt lại.</p>}
      <label className="field">Tiêu đề
        <input value={form.title} maxLength={200} onChange={e => set('title', e.target.value)} />
        {show('title')}
      </label>
      <label className="field">Mô tả
        <textarea rows={2} value={form.description} onChange={e => set('description', e.target.value)} />
        {show('description')}
      </label>
      <div className="form-grid">
        <label className="field">Đường dẫn media (http/https)
          <input value={form.mediaUri} onChange={e => set('mediaUri', e.target.value)} placeholder="https://…/video.mp4" />
          {show('mediaUri')}
        </label>
        <label className="field">Định dạng
          <select value={form.mediaType} disabled={mode === 'edit'} onChange={e => set('mediaType', e.target.value)}>
            {MEDIA_TYPES.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>
          {show('mediaType')}
        </label>
      </div>
      <LedPreview uri={form.mediaUri.trim() || null} mediaType={form.mediaType} caption="Xem trước từ đường dẫn đã nhập (chưa qua kiểm tra kỹ thuật)" />
      <fieldset className="field">
        <legend>Màn hình LED phát nội dung</legend>
        {screens.map(s => (
          <label key={s.asset_id} className="check">
            <input type="checkbox" checked={form.targetIds.includes(s.asset_id)}
              onChange={e => set('targetIds', e.target.checked ? [...form.targetIds, s.asset_id] : form.targetIds.filter(x => x !== s.asset_id))} />
            {s.asset_code} · {s.location_name ?? 'Chưa có tên vị trí'}
          </label>
        ))}
        {show('targetIds')}
      </fieldset>
      <div className="form-grid">
        <label className="field">Bắt đầu
          <input type="datetime-local" value={form.startLocal} onChange={e => set('startLocal', e.target.value)} />
          {show('startLocal')}
        </label>
        <label className="field">Kết thúc
          <input type="datetime-local" value={form.endLocal} onChange={e => set('endLocal', e.target.value)} />
          {show('endLocal')}
        </label>
      </div>
      <label className="field">Múi giờ (IANA)
        <input value={form.timeZone} onChange={e => set('timeZone', e.target.value)} />
        <small className="muted">Giờ nhập theo múi giờ của trình duyệt và được gửi lên dạng UTC.</small>
        {show('timeZone')}
      </label>
      <div className="form-grid">
        <label className="field">Mã bản quyền nội dung (khuyến nghị)
          <input value={form.contentRightsReference} onChange={e => set('contentRightsReference', e.target.value)} />
        </label>
        <label className="field">Chính sách độ sáng (tùy chọn)
          <input value={form.brightnessPolicyId} onChange={e => set('brightnessPolicyId', e.target.value)} />
        </label>
        <label className="field">Chính sách dự phòng (tùy chọn)
          <input value={form.fallbackPolicyId} onChange={e => set('fallbackPolicyId', e.target.value)} />
        </label>
      </div>
      {error && <p role="alert" className="bad">{error}</p>}
      <div className="modal-actions">
        <button type="button" onClick={onCancel} disabled={busy}>Hủy</button>
        <button className="primary" disabled={busy}>{busy ? 'Đang lưu…' : mode === 'create' ? 'Tạo bản nháp' : 'Lưu thay đổi'}</button>
      </div>
    </form>
  )
}
