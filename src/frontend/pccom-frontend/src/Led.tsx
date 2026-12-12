import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createContent, errorText, isNotImplemented, listContent, scopesOf, updateContent } from './api'
import type { Asset, Scope, User } from './api'
import LedDetail from './LedDetail'
import LedForm from './LedForm'
import { PHASE_LABEL, buildPlaylists, contentToForm, emptyForm, formToCreateBody, formToPatch, phaseOf, statusLabel } from './ledContent'
import type { ContentForm, ValidationResult } from './ledContent'
import { formatCountdown, remainingFrom } from './emergencyModel'
import type { Emergency } from './emergencyModel'
import { useNow } from './hooks'

const siteKey = (s: Scope) => `${s.tenant_id}/${s.site_id}`
const browserTz = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Ho_Chi_Minh' } catch { return 'Asia/Ho_Chi_Minh' } }
const range = (a: string | null, b: string | null) => {
  const f = (v: string | null) => (v && !Number.isNaN(Date.parse(v)) ? new Date(v).toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' }) : '—')
  return `${f(a)} → ${f(b)}`
}

export default function LedPage({ user, screens, activeEmergencies, emergencyReceivedAt }: {
  user: User; screens: Asset[]; activeEmergencies: Emergency[]; emergencyReceivedAt: number
}) {
  const qc = useQueryClient()
  const scopes = scopesOf(screens)
  const [picked, setPicked] = useState('')
  const scope = scopes.find(s => siteKey(s) === picked) ?? scopes[0]
  const siteScreens = useMemo(() => screens.filter(s => !scope || s.site_id === scope.site_id), [screens, scope])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [mode, setMode] = useState<'view' | 'create' | 'edit'>('view')
  const [showEnded, setShowEnded] = useState(false)
  // Bộ nhớ theo phiên: hợp đồng chưa cho tra lại approvalId / publicationId / kết quả kiểm tra từ Content.
  const [approvals, setApprovals] = useState<Record<string, string>>({})
  const [publications, setPublications] = useState<Record<string, string>>({})
  const [validations, setValidations] = useState<Record<string, ValidationResult>>({})
  const now = useNow(1000)

  const list = useQuery({
    queryKey: ['content', scope ? siteKey(scope) : ''],
    queryFn: ({ signal }) => listContent(scope as Scope, signal),
    enabled: !!scope,
    refetchInterval: query => (isNotImplemented(query.state.error) ? false : 5000),
  })
  const notImplemented = isNotImplemented(list.error)
  const contents = useMemo(() => list.data?.items ?? [], [list.data])
  const selected = contents.find(c => c.contentId === selectedId) ?? null
  const groups = useMemo(() => buildPlaylists(contents, siteScreens.map(s => ({ assetId: s.asset_id, name: s.location_name ? `${s.asset_code} · ${s.location_name}` : s.asset_code })), showEnded), [contents, siteScreens, showEnded])

  const createM = useMutation({
    mutationFn: (f: ContentForm) => createContent(scope as Scope, formToCreateBody(f)),
    onSuccess: c => { void qc.invalidateQueries({ queryKey: ['content'] }); setSelectedId(c.contentId); setMode('view') },
  })
  const editM = useMutation({
    mutationFn: (f: ContentForm) => {
      const patch = formToPatch(selected!, f)
      if (!Object.keys(patch).length) throw new Error('Chưa có thay đổi nào để lưu')
      return updateContent(scope as Scope, selected!.contentId, patch)
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['content'] }); setMode('view') },
  })

  const activeHere = activeEmergencies.filter(e => !scope || e.siteId === scope.site_id)

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">OUTDOOR LED / PLAYLIST & APPROVAL WORKFLOW</p>
          <h2>Nội dung màn hình LED</h2>
        </div>
        <div className="controls">
          {scopes.length > 1 && (
            <select aria-label="Site" value={scope ? siteKey(scope) : ''} onChange={e => { setPicked(e.target.value); setSelectedId(null); setMode('view') }}>
              {scopes.map(s => <option key={siteKey(s)} value={siteKey(s)}>Site {s.site_id.slice(0, 8)}</option>)}
            </select>
          )}
          <label className="check"><input type="checkbox" checked={showEnded} onChange={e => setShowEnded(e.target.checked)} /> Hiện nội dung đã kết thúc</label>
          <button className="primary" disabled={!scope || notImplemented} onClick={() => { setMode('create'); createM.reset() }}>+ Tạo nội dung</button>
        </div>
      </div>

      {activeHere.map(e => (
        <div key={e.emergencyId} className="notice error" role="alert">
          <span>Đang phát khẩn cấp ở site này: danh sách phát thương mại bị ngắt, còn {formatCountdown(remainingFrom(e, emergencyReceivedAt, now).seconds)} sẽ tự khôi phục.</span>
        </div>
      ))}
      {!scope && <div className="notice"><span>Chưa có màn hình LED nào trong phạm vi API (tài sản kind = led), nên chưa tạo được nội dung.</span></div>}
      {notImplemented && (
        <div role="alert" className="notice error">
          <span>Backend Staging chưa có API nội dung LED (<code>GET /api/v1/content</code> trả 404/405/501). Chưa thể tạo, duyệt hay xuất bản nội dung thật. Hợp đồng: CoreAPIOpenAPI (LED Content); điểm còn thiếu: docs/ui/LED_EMERGENCY_API_PROPOSAL.md.</span>
        </div>
      )}
      {!notImplemented && list.isError && <div role="alert" className="notice error"><span>Không tải được danh sách nội dung: {errorText(list.error)}</span></div>}
      {list.data && list.data.total > contents.length && <div className="notice"><span>Đang hiển thị {contents.length}/{list.data.total} nội dung mới nhất.</span></div>}

      <div className="led-layout">
        <div>
          {groups.map(g => (
            <div className="panel playlist" key={g.screen.assetId}>
              <h3>{g.screen.name} <span className="muted">({g.entries.length})</span></h3>
              {!g.entries.length && <p className="muted">{list.isPending && scope ? 'Đang tải…' : 'Chưa có nội dung nào trong danh sách phát.'}</p>}
              <ul className="playlist-items">
                {g.entries.map(c => (
                  <li key={c.contentId}>
                    <button className={`playlist-item ${c.contentId === selectedId && mode !== 'create' ? 'selected' : ''}`} onClick={() => { setSelectedId(c.contentId); setMode('view') }}>
                      <strong>{c.title}</strong>
                      <span className={`phase phase-${phaseOf(c)}`}>{PHASE_LABEL[phaseOf(c)]}</span>
                      <small className="muted block">{range(c.startAt, c.endAt)} · {statusLabel(c.status)}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div>
          {mode === 'create' && scope && (
            <LedForm mode="create" screens={siteScreens} initial={{ ...emptyForm(browserTz()), targetIds: siteScreens.length === 1 ? [siteScreens[0].asset_id] : [] }}
              busy={createM.isPending} error={createM.isError ? errorText(createM.error) : ''} onSubmit={f => createM.mutate(f)} onCancel={() => setMode('view')} />
          )}
          {mode === 'edit' && selected && scope && (
            <LedForm mode="edit" screens={siteScreens} initial={contentToForm(selected, browserTz())}
              busy={editM.isPending} error={editM.isError ? errorText(editM.error) : ''} onSubmit={f => editM.mutate(f)} onCancel={() => setMode('view')} />
          )}
          {mode === 'view' && selected && scope && (
            <LedDetail key={selected.contentId} content={selected} scope={scope} user={user} screens={siteScreens}
              approvalId={selected.pendingApprovalId ?? approvals[selected.contentId] ?? null} publicationId={publications[selected.contentId] ?? null}
              validation={validations[selected.contentId] ?? null}
              onApproval={id => setApprovals(m => ({ ...m, [selected.contentId]: id }))}
              onPublication={id => setPublications(m => ({ ...m, [selected.contentId]: id }))}
              onValidation={v => setValidations(m => ({ ...m, [selected.contentId]: v }))}
              onEdit={() => { editM.reset(); setMode('edit') }} />
          )}
          {mode === 'view' && !selected && <div className="panel muted">Chọn một nội dung trong danh sách phát để xem trước, duyệt hoặc xuất bản.</div>}
        </div>
      </div>
    </section>
  )
}
