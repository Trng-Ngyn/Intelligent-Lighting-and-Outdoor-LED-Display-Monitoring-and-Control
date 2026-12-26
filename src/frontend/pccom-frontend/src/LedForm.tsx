import { useLayoutEffect, useRef, useState } from 'react'
import { MEDIA_TYPES, newItem, validateContentForm } from './ledContent'
import type { ContentForm, PlaylistItem } from './ledContent'
import type { Asset } from './api'
import LedPreview from './LedPreview'


export default function LedForm({ mode, screens, initial, busy, error, onSubmit, onCancel }: {
  mode: 'create' | 'edit'
  screens: Asset[]
  initial: ContentForm
  busy: boolean
  error: string
  onSubmit: (form: ContentForm) => void
  onCancel: () => void
}) {
  const root = useRef<HTMLFormElement>(null)
  useLayoutEffect(() => {
    const prev = document.activeElement
    root.current?.querySelector('input')?.focus()
    return () => { if (prev instanceof HTMLElement && prev.isConnected) prev.focus() }
  }, [])
  const [form, setForm] = useState<ContentForm>(initial)
  const [touched, setTouched] = useState(false)
  const errors = validateContentForm(form, Date.now())
  if (form.targetIds.some(id => !screens.some(screen => screen.asset_id === id))) {
    errors.targetIds = 'Màn hình đích đã thay đổi. Hãy đóng rồi mở lại biểu mẫu.'
  }
  const set = <K extends keyof ContentForm>(k: K, v: ContentForm[K]) => setForm(f => ({ ...f, [k]: v }))
  const updateItem = (index: number, changes: Partial<PlaylistItem>) => {
    set('playlistItems', form.playlistItems.map((item, i) => {
      if (i !== index) return item
      if (changes.mediaUri != null && changes.mediaUri !== item.mediaUri)
        return { ...newItem(i), title: item.title, mediaType: item.mediaType, durationSec: item.durationSec, ...changes }
      return { ...item, ...changes }
    }))
  }
  const focusItem = (i: number) => requestAnimationFrame(() => {
    root.current?.querySelectorAll('.media-item')[i]?.querySelector('input')?.focus()
  })
  const move = (i: number, step: number) => {
    const next = [...form.playlistItems]
    next.splice(i + step, 0, ...next.splice(i, 1))
    set('playlistItems', next)
    focusItem(i + step)
  }
  const show = (k: string) => touched && errors[k] && <small id={'led-error-' + k} className="bad">{errors[k]}</small>
  const validation = (key: string) => ({
    'aria-invalid': touched && !!errors[key],
    'aria-describedby': touched && errors[key] ? 'led-error-' + key : undefined,
  })

  return (
    <form ref={root} className="panel" onSubmit={e => {
      e.preventDefault()
      setTouched(true)
      if (!Object.keys(errors).length) onSubmit(form)
      else requestAnimationFrame(() => root.current?.querySelector<HTMLElement>('[aria-invalid=true]')?.focus())
    }}>
      <h3>{mode === 'create' ? 'Tạo nội dung mới' : 'Sửa nội dung'}</h3>
      {mode === 'edit' && <p className="muted">Sửa nội dung làm yêu cầu duyệt cũ mất hiệu lực: nội dung quay về bản nháp và cần kiểm tra, gửi duyệt lại.</p>}
      <label className="field">Tiêu đề
        <input {...validation('title')} value={form.title} maxLength={200} onChange={e => set('title', e.target.value)} />
        {show('title')}
      </label>
      <label className="field">Mô tả
        <textarea rows={2} {...validation('description')} value={form.description} onChange={e => set('description', e.target.value)} />
        {show('description')}
      </label>
      <div className="section-title"><h3>Tệp trong playlist ({form.playlistItems.length})</h3>
        <button type="button" disabled={form.playlistItems.length >= 200} onClick={() => {
          set('playlistItems', [...form.playlistItems, newItem(form.playlistItems.length)])
          focusItem(form.playlistItems.length)
        }}>+ Thêm tệp</button>
      </div>
      {show('playlistItems')}
      {form.playlistItems.map((item, i) => (
        <fieldset key={i} className="field media-item">
          <legend>Mục {i+1}</legend>
          <label className="field">Tên mục {i+1}
            <input maxLength={200} placeholder="Mặc định theo tiêu đề" value={item.title} onChange={e => updateItem(i, {title: e.target.value})} />
          </label>
          <label className="field">Đường dẫn media {i+1}
            <input maxLength={1024} {...validation(`mediaUri${i}`)} value={item.mediaUri} onChange={e => updateItem(i, {mediaUri: e.target.value})} placeholder="https://…" />
            {show(`mediaUri${i}`)}
          </label>
          <div className="form-grid">
            <label className="field">Định dạng {i+1}
              <select {...validation(`mediaType${i}`)} value={item.mediaType} onChange={e => updateItem(i, {mediaType: e.target.value})}>
                {MEDIA_TYPES.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
              </select>{show(`mediaType${i}`)}
            </label>
            <label className="field">Thời lượng {i+1} (giây)
              <input type="number" min={1} max={3600} {...validation(`duration${i}`)} value={item.durationSec || ''} onChange={e => updateItem(i, {durationSec: Number(e.target.value)})} />
              {show(`duration${i}`)}
            </label>
          </div>
          <LedPreview caption={item.title || 'Mục ' + (i+1)} uri={item.mediaUri.trim() || null} mediaType={item.mediaType} />
          <div className="controls">
            <button type="button" disabled={i === 0} onClick={() => move(i, -1)}>Lên</button>
            <button type="button" disabled={i === form.playlistItems.length-1} onClick={() => move(i, 1)}>Xuống</button>
            <button type="button" disabled={form.playlistItems.length === 1} onClick={() => {
              set('playlistItems', form.playlistItems.filter((_, j) => i !== j))
              focusItem(Math.min(i, form.playlistItems.length - 2))
            }}>Xóa mục</button>
          </div>
        </fieldset>
      ))}
      <fieldset className="field">
        <legend>Màn hình LED phát nội dung</legend>
        {screens.map(s => (
          <label key={s.asset_id} className="check">
            <input type="checkbox" {...validation('targetIds')} checked={form.targetIds.includes(s.asset_id)}
              onChange={e => set('targetIds', e.target.checked ? [...form.targetIds, s.asset_id] : form.targetIds.filter(x => x !== s.asset_id))} />
            {s.asset_code} · {s.location_name ?? 'Chưa có tên vị trí'}
          </label>
        ))}
        {show('targetIds')}
      </fieldset>
      <div className="form-grid">
        <label className="field">Bắt đầu
          <input type="datetime-local" {...validation('startLocal')} value={form.startLocal} onChange={e => set('startLocal', e.target.value)} />
          {show('startLocal')}
        </label>
        <label className="field">Kết thúc
          <input type="datetime-local" {...validation('endLocal')} value={form.endLocal} onChange={e => set('endLocal', e.target.value)} />
          {show('endLocal')}
        </label>
      </div>
      <label className="field">Múi giờ (IANA)
        <input {...validation('timeZone')} value={form.timeZone} onChange={e => set('timeZone', e.target.value)} />
        <small className="muted">Giờ nhập theo múi giờ của trình duyệt và được gửi lên dạng UTC.</small>
        {show('timeZone')}
      </label>
      <div className="form-grid">
        <label className="field">Mã bản quyền (cần khi gửi duyệt)
          <input maxLength={256} value={form.contentRightsReference} onChange={e => set('contentRightsReference', e.target.value)} />
        </label>
        <label className="field">Chính sách độ sáng (tùy chọn)
          <input maxLength={64} value={form.brightnessPolicyId} onChange={e => set('brightnessPolicyId', e.target.value)} />
        </label>
        <label className="field">Chính sách dự phòng (tùy chọn)
          <input maxLength={64} value={form.fallbackPolicyId} onChange={e => set('fallbackPolicyId', e.target.value)} />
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
