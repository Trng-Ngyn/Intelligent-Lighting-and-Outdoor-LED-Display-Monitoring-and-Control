import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { decideApproval, errorText, getPublication, publishContent, revokeContent, submitApproval, validateContent } from './api'
import type { Asset, Scope, User } from './api'
import { WORKFLOW_STEPS, contentActions, localInputToIso, statusLabel, workflowStage } from './ledContent'
import type { ContentItem, ValidationResult } from './ledContent'
import LedPreview from './LedPreview'

const fmt = (iso: string | null) => (iso && !Number.isNaN(Date.parse(iso)) ? new Date(iso).toLocaleString('vi-VN') : '—')
const FINAL_PUBLICATION = ['active', 'revoked', 'failed']
type Panel = null | 'submit' | 'approve' | 'reject' | 'publish' | 'revoke'

export default function LedDetail({ content, scope, user, screens, approvalId, publicationId, validation, onApproval, onPublication, onValidation, onEdit }: {
  content: ContentItem
  scope: Scope
  user: User
  screens: Asset[]
  approvalId: string | null
  publicationId: string | null
  validation: ValidationResult | null
  onApproval: (id: string) => void
  onPublication: (id: string) => void
  onValidation: (v: ValidationResult) => void
  onEdit: () => void
}) {
  const qc = useQueryClient()
  const [panel, setPanel] = useState<Panel>(null)
  const [text, setText] = useState('')
  const [mode, setMode] = useState<'immediate' | 'scheduled'>('immediate')
  const [startLocal, setStartLocal] = useState('')
  const refresh = () => { void qc.invalidateQueries({ queryKey: ['content'] }) }
  const close = () => { setPanel(null); setText(''); setStartLocal(''); setMode('immediate') }

  const actions = contentActions(content, user, approvalId)
  const stage = workflowStage(content, !!approvalId)
  const screenName = (id: string) => screens.find(s => s.asset_id === id)?.asset_code ?? id.slice(0, 8)

  const validateM = useMutation({ mutationFn: () => validateContent(scope, content.contentId), onSuccess: v => { onValidation(v); refresh() } })
  const submitM = useMutation({ mutationFn: () => submitApproval(scope, content.contentId, text), onSuccess: a => { onApproval(a.approvalId); close(); refresh() } })
  const decideM = useMutation({
    mutationFn: (d: 'approve' | 'reject') => decideApproval(scope, approvalId as string, d, text),
    onSuccess: () => { close(); refresh() },
  })
  const publishM = useMutation({
    mutationFn: () => publishContent(scope, content.contentId, mode === 'immediate' ? { scheduleMode: 'immediate', note: text.trim() || undefined }
      : { scheduleMode: 'scheduled', requestedStartAt: localInputToIso(startLocal), note: text.trim() || undefined }),
    onSuccess: p => { onPublication(p.publicationId); close(); refresh() },
  })
  const revokeM = useMutation({ mutationFn: () => revokeContent(scope, content.contentId, text), onSuccess: () => { close(); refresh() } })

  const pub = useQuery({
    queryKey: ['publication', publicationId],
    queryFn: ({ signal }) => getPublication(scope, publicationId as string, signal),
    enabled: !!publicationId,
    refetchInterval: query => (FINAL_PUBLICATION.includes(query.state.data?.status ?? '') || query.state.error ? false : 3000),
  })

  const mutationError = [validateM, submitM, decideM, publishM, revokeM].find(m => m.isError)?.error
  const busy = [validateM, submitM, decideM, publishM, revokeM].some(m => m.isPending)
  const nextKey = content.status === 'drafted' ? 'validate' : content.status === 'validated' ? (approvalId ? 'approve' : 'submit')
    : content.status === 'approved' ? 'publish' : ['distributing', 'ready', 'active'].includes(content.status) ? 'revoke' : null
  const hint = nextKey ? actions[nextKey as keyof typeof actions] : null
  const previewUri = validation?.previewUri ?? content.mediaUri
  const scheduledInvalid = mode === 'scheduled' && !localInputToIso(startLocal)

  return (
    <div className="panel">
      <div className="section-title">
        <h3>{content.title}</h3>
        <span className={`badge ${content.status === 'active' ? 'info' : ['revoked', 'failed'].includes(content.status) ? 'critical' : ''}`}>{statusLabel(content.status)}</span>
      </div>
      <p className="muted">Phiên bản {content.version} · băm {content.contentHash ? content.contentHash.slice(0, 10) : '—'} · tác giả {content.authorId ? content.authorId.slice(0, 8) : '—'}</p>

      <ol className="stepper" aria-label="Luồng duyệt đa tầng">
        {WORKFLOW_STEPS.map((label, i) => (
          <li key={label} className={stage === -1 ? '' : i < stage ? 'done' : i === stage ? 'current' : ''}>{label}</li>
        ))}
      </ol>
      {stage === -1 && <p className="muted">Nội dung đã kết thúc ({statusLabel(content.status)}).</p>}

      <LedPreview uri={previewUri} mediaType={content.mediaType ?? 'video/mp4'} caption={previewUri ? undefined : 'API chưa trả đường dẫn media; chạy "Kiểm tra kỹ thuật" để nhận đường dẫn xem trước'} />

      <dl className="meta">
        <dt>Màn hình</dt><dd>{content.targetIds.map(screenName).join(', ') || '—'}</dd>
        <dt>Khung phát</dt><dd>{fmt(content.startAt)} → {fmt(content.endAt)} ({content.timeZone ?? '—'})</dd>
        {content.description && <><dt>Mô tả</dt><dd>{content.description}</dd></>}
        {content.contentRightsReference && <><dt>Bản quyền</dt><dd>{content.contentRightsReference}</dd></>}
      </dl>

      {validation && (
        <div className="validation">
          <p className={validation.passed ? 'good' : 'bad'}>Kiểm tra kỹ thuật: {validation.passed ? 'ĐẠT' : 'KHÔNG ĐẠT'} ({fmt(validation.validatedAt)})</p>
          <ul>{validation.checks.map(c => <li key={c.name} className={c.passed ? '' : 'bad'}>{c.passed ? '✓' : '✗'} {c.name}{c.message ? `: ${c.message}` : ''}</li>)}</ul>
        </div>
      )}

      {pub.data && (
        <div className="validation">
          <p>Xuất bản: <strong>{pub.data.status}</strong> (manifest {pub.data.manifestId ? pub.data.manifestId.slice(0, 8) : '—'})</p>
          <ul>{pub.data.perTargetResults.map(t => <li key={t.targetId}>{screenName(t.targetId)}: {t.status}{t.message ? ` · ${t.message}` : ''}</li>)}</ul>
        </div>
      )}
      {pub.isError && <p className="muted">Không tra được trạng thái xuất bản: {errorText(pub.error)}</p>}

      <div className="action-row">
        <button disabled={!actions.edit.allowed || busy} title={actions.edit.why ?? undefined} onClick={onEdit}>Sửa</button>
        <button disabled={!actions.validate.allowed || busy} title={actions.validate.why ?? undefined} onClick={() => validateM.mutate()}>{validateM.isPending ? 'Đang kiểm tra…' : 'Kiểm tra kỹ thuật'}</button>
        <button disabled={!actions.submit.allowed || busy} title={actions.submit.why ?? undefined} onClick={() => setPanel('submit')}>Gửi duyệt</button>
        <button className="primary" disabled={!actions.approve.allowed || busy} title={actions.approve.why ?? undefined} onClick={() => setPanel('approve')}>Duyệt</button>
        <button disabled={!actions.approve.allowed || busy} title={actions.approve.why ?? undefined} onClick={() => setPanel('reject')}>Từ chối</button>
        <button className="primary" disabled={!actions.publish.allowed || busy} title={actions.publish.why ?? undefined} onClick={() => setPanel('publish')}>Xuất bản / lập lịch</button>
        <button className="danger" disabled={!actions.revoke.allowed || busy} title={actions.revoke.why ?? undefined} onClick={() => setPanel('revoke')}>Thu hồi</button>
      </div>
      {hint && !hint.allowed && <p className="muted">Bước tiếp theo chưa thực hiện được: {hint.why}</p>}
      {content.status === 'validated' && !content.pendingApprovalId && !approvalId && (
        <p className="muted">Lưu ý: API chưa cho biết nội dung này có yêu cầu duyệt đang chờ hay không (thiếu pendingApprovalId), nên người duyệt chưa thể duyệt từ danh sách.</p>
      )}

      {panel && (
        <div className="inline-panel">
          {panel === 'publish' && (
            <>
              <label className="check"><input type="radio" checked={mode === 'immediate'} onChange={() => setMode('immediate')} /> Phân phối ngay</label>
              <label className="check"><input type="radio" checked={mode === 'scheduled'} onChange={() => setMode('scheduled')} /> Lập lịch bắt đầu</label>
              {mode === 'scheduled' && (
                <label className="field">Thời điểm bắt đầu phát
                  <input type="datetime-local" value={startLocal} onChange={e => setStartLocal(e.target.value)} />
                </label>
              )}
            </>
          )}
          <label className="field">
            {panel === 'submit' ? 'Ghi chú cho người duyệt (tùy chọn)' : panel === 'approve' ? 'Nhận xét (tùy chọn)' : panel === 'reject' ? 'Lý do từ chối (bắt buộc, tối thiểu 3 ký tự)'
              : panel === 'publish' ? 'Ghi chú (tùy chọn)' : 'Lý do thu hồi (bắt buộc, tối thiểu 3 ký tự)'}
            <textarea rows={2} value={text} onChange={e => setText(e.target.value)} />
          </label>
          <div className="modal-actions">
            <button onClick={close} disabled={busy}>Đóng</button>
            {panel === 'submit' && <button className="primary" disabled={busy} onClick={() => submitM.mutate()}>Gửi duyệt</button>}
            {panel === 'approve' && <button className="primary" disabled={busy} onClick={() => decideM.mutate('approve')}>Xác nhận duyệt</button>}
            {panel === 'reject' && <button className="danger" disabled={busy || text.trim().length < 3} onClick={() => decideM.mutate('reject')}>Xác nhận từ chối</button>}
            {panel === 'publish' && <button className="primary" disabled={busy || scheduledInvalid} onClick={() => publishM.mutate()}>{mode === 'immediate' ? 'Xuất bản ngay' : 'Lập lịch xuất bản'}</button>}
            {panel === 'revoke' && <button className="danger" disabled={busy || text.trim().length < 3} onClick={() => revokeM.mutate()}>Xác nhận thu hồi</button>}
          </div>
        </div>
      )}
      {mutationError != null && <p role="alert" className="bad">{errorText(mutationError)}</p>}
    </div>
  )
}
