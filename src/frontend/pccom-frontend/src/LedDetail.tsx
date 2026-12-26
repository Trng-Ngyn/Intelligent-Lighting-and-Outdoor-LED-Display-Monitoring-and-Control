import { useState, useRef } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { decideApproval, errorText, contentDetail, publishContent, revokeContent, submitApproval, validateContent } from './api'
import type { Asset, Scope, User } from './api'
import { WORKFLOW_STEPS, contentActions, localInputToIso, statusLabel, workflowStage } from './ledContent'
import type { ContentItem } from './ledContent'
import LedPreview from './LedPreview'

const fmt = (iso: string | null) => (iso && !Number.isNaN(Date.parse(iso)) ? new Date(iso).toLocaleString('vi-VN') : '—')
type Panel = null | 'submit' | 'approve' | 'reject' | 'publish' | 'revoke'

export default function LedDetail({ content, scope, user, screens, stale, onEdit }: {
  content: ContentItem; scope: Scope; user: User; screens: Asset[]; stale: boolean; onEdit: () => void
}) {
  const detail = useQuery({
    queryKey: ['content', scope.tenant_id, scope.site_id, content.contentId, content.version, content.status],
    queryFn: ({ signal }) => contentDetail(scope, content.contentId, signal),
    refetchInterval: 5000,
  })
  const pub = detail.data?.latestPublication
  const approvalId = content.pendingApprovalId
  const [preview, setPreview] = useState(0)
  const item = content.playlistItems[preview]
  const qc = useQueryClient()
  const [panel, setPanel] = useState<Panel>(null)
  const [text, setText] = useState('')
  const [mode, setMode] = useState<'immediate' | 'scheduled'>('immediate')
  const [startLocal, setStartLocal] = useState('')
  const refresh = () => qc.invalidateQueries({ queryKey: ['content'] })
  const opener = useRef<HTMLElement | null>(null)
  function openPanel(action: Panel) {
    opener.current = document.activeElement as HTMLElement
    setPanel(action)
    requestAnimationFrame(() => document.getElementById('led-action')?.querySelector<HTMLElement>('input:checked, textarea')?.focus())
  }
  const close = () => { opener.current?.focus(); setPanel(null); setText(''); setStartLocal(''); setMode('immediate') }

  const actions = contentActions(content, user, approvalId)
  const stage = workflowStage(content)
  const screenName = (id: string) => screens.find(s => s.asset_id === id)?.asset_code ?? id.slice(0, 8)

  const validateM = useMutation({ mutationFn: () => validateContent(scope, content.contentId), onSuccess: refresh })
  const submitM = useMutation({ mutationFn: () => submitApproval(scope, content.contentId, text), onSuccess: () => { close(); return refresh() } })
  const decideM = useMutation({
    mutationFn: (d: 'approve' | 'reject') => decideApproval(scope, approvalId as string, d, text),
    onSuccess: () => { close(); return refresh() },
  })
  const publishM = useMutation({
    mutationFn: () => publishContent(scope, content.contentId, mode === 'immediate' ? { scheduleMode: 'immediate', note: text.trim() || undefined }
      : { scheduleMode: 'scheduled', requestedStartAt: localInputToIso(startLocal), note: text.trim() || undefined }),
    onSuccess: () => { close(); return refresh() },
  })
  const revokeM = useMutation({ mutationFn: () => revokeContent(scope, content.contentId, text), onSuccess: () => { close(); return refresh() } })

  const validation = validateM.data ?? content.validation
  const mismatch = !!detail.data && (content.version !== detail.data.version || content.status !== detail.data.status ||
    content.pendingApprovalId !== detail.data.pendingApprovalId)
  const mutationError = [validateM, submitM, decideM, publishM, revokeM].find(m => m.isError)?.error
  const busy = stale || detail.isError || mismatch || [validateM, submitM, decideM, publishM, revokeM].some(m => m.isPending)
  const nextKey = content.status === 'draft' ? (content.validationStatus === 'passed' ? 'submit' : 'validate')
    : content.status === 'review' ? 'approve' : content.status === 'approved' ? 'publish'
    : ['scheduled', 'active'].includes(content.status) ? 'revoke' : null
  const hint = nextKey ? actions[nextKey] : null
  const previewUri = item?.mediaUri ?? content.mediaUri
  const when = Date.parse(localInputToIso(startLocal))
  const scheduledInvalid = mode === 'scheduled' && (!Number.isFinite(when) || when <= Date.now() ||
    when >= Date.parse(content.endAt ?? '') || when < Date.parse(content.startAt ?? ''))
  return (
    <div className="panel">
      <div className="section-title">
        <h3>{content.title}</h3>
        <span className={`badge ${content.status === 'active' ? 'info' : ['revoked', 'failed'].includes(content.status) ? 'critical' : ''}`}>{statusLabel(content.status)}</span>
      </div>
      <p className="muted">Phiên bản {content.version} · băm {content.contentHash ? content.contentHash.slice(0, 10) : '—'} · tác giả {content.authorUsername ?? content.authorId?.slice(0, 8) ?? '—'}</p>

      <ol className="stepper" aria-label="Luồng duyệt đa tầng">
        {WORKFLOW_STEPS.map((label, i) => (
          <li key={label} aria-current={i === stage ? 'step' : undefined} className={stage === -1 ? '' : i < stage ? 'done' : i === stage ? 'current' : ''}>{label}</li>
        ))}
      </ol>
      {stage === -1 && <p className="muted">Nội dung đã kết thúc ({statusLabel(content.status)}).</p>}

      {mismatch && <p role="status">Nội dung vừa thay đổi, đang chờ đồng bộ.</p>}
      {detail.isError && <p role="alert" className="bad">{errorText(detail.error)}</p>}
      {content.status === 'draft' && content.lastRejectionReason && <p className="bad">Lý do từ chối · {content.lastRejectionReason}</p>}
      {content.playlistItems.length > 0 && <label className="field">Danh sách phát
        <select value={preview} onChange={e => setPreview(Number(e.target.value))}>
          {content.playlistItems.map((file, i) => <option value={i} key={i}>{i+1}. {file.title} · {file.durationSec} giây</option>)}
        </select>
      </label>}
      <LedPreview caption={item?.title || content.title} key={preview} uri={previewUri} mediaType={item?.mediaType ?? content.mediaType} />
      {!!detail.data?.approvals.length && <details className="review-log">
        <summary>Lịch sử duyệt ({detail.data.approvals.length})</summary>
        {detail.data.approvals.map(entry => <p key={entry.approvalId}>
          v{entry.contentVersion} · {entry.status} · {entry.approverUsername ?? 'Chưa có người duyệt'} · {fmt(entry.decidedAt ?? entry.createdAt)}
          {entry.comment && <span className="block">{entry.comment}</span>}
          {entry.note && <span className="block">{entry.note}</span>}
        </p>)}
      </details>}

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

      {pub && (
        <div className="validation">
          <p>Xuất bản: <strong>{pub.status}</strong> (manifest {pub.manifestId ? pub.manifestId.slice(0, 8) : '—'})</p>
          <ul>{pub.perTargetResults.map(t => <li key={t.targetId}>{screenName(t.targetId)}: {t.status}{t.message ? ` · ${t.message}` : ''}</li>)}</ul>
        </div>
      )}

      <div className="action-row">
        <button disabled={!actions.edit.allowed || busy} title={actions.edit.why ?? undefined} onClick={onEdit}>Sửa</button>
        <button disabled={!actions.validate.allowed || busy} title={actions.validate.why ?? undefined} onClick={() => validateM.mutate()}>{validateM.isPending ? 'Đang kiểm tra…' : 'Kiểm tra kỹ thuật'}</button>
        <button disabled={!actions.submit.allowed || busy} title={actions.submit.why ?? undefined} onClick={() => openPanel('submit')}>Gửi duyệt</button>
        <button className="primary" disabled={!actions.approve.allowed || busy} title={actions.approve.why ?? undefined} onClick={() => openPanel('approve')}>Duyệt</button>
        <button disabled={!actions.approve.allowed || busy} title={actions.approve.why ?? undefined} onClick={() => openPanel('reject')}>Từ chối</button>
        <button className="primary" disabled={!actions.publish.allowed || busy} title={actions.publish.why ?? undefined} onClick={() => openPanel('publish')}>Xuất bản / lập lịch</button>
        <button className="danger" disabled={!actions.revoke.allowed || busy} title={actions.revoke.why ?? undefined} onClick={() => openPanel('revoke')}>Thu hồi</button>
      </div>
      {hint && !hint.allowed && <p className="muted">Bước tiếp theo chưa thực hiện được: {hint.why}</p>}
      {content.status === 'review' && !approvalId && (
        <p className="muted">Thiếu mã yêu cầu duyệt. Hãy tải lại danh sách.</p>
      )}

      {panel && (
        <div className="inline-panel" id="led-action" onKeyDown={e => {
          if (e.key === 'Escape' && !busy) close()
        }}>
          {panel === 'publish' && (
            <>
              <label className="check"><input name="schedule" type="radio" checked={mode === 'immediate'} onChange={() => setMode('immediate')} /> Phân phối ngay</label>
              <label className="check"><input name="schedule" type="radio" checked={mode === 'scheduled'} onChange={() => setMode('scheduled')} /> Lập lịch bắt đầu</label>
              {mode === 'scheduled' && (
                <label className="field">Thời điểm bắt đầu phát
                  <input type="datetime-local" value={startLocal} onChange={e => setStartLocal(e.target.value)} />
                  {scheduledInvalid && <small className="bad">Chọn thời điểm trong tương lai, nằm trong khung phát.</small>}
                </label>
              )}
            </>
          )}
          <label className="field">
            {panel === 'submit' ? 'Ghi chú cho người duyệt (tùy chọn)' : panel === 'approve' ? 'Nhận xét (tùy chọn)' : panel === 'reject' ? 'Lý do từ chối (bắt buộc, tối thiểu 3 ký tự)'
              : panel === 'publish' ? 'Ghi chú (tùy chọn)' : 'Lý do thu hồi (bắt buộc, tối thiểu 3 ký tự)'}
            <textarea rows={2} maxLength={1000} value={text} onChange={e => setText(e.target.value)} />
          </label>
          <div className="modal-actions">
            <button onClick={close} disabled={busy}>Đóng</button>
            {panel === 'submit' && <button className="primary" disabled={busy} onClick={() => submitM.mutate()}>Xác nhận gửi duyệt</button>}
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
