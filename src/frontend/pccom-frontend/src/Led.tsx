import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { rolesAt, createContent, errorText, isNotImplemented, listContent, scopesOf, updateContent } from './api'
import type { Asset, Scope, User } from './api'
import LedDetail from './LedDetail'
import LedForm from './LedForm'
import { PHASE_LABEL, buildPlaylists, contentToForm, emptyForm, formToCreateBody, formToPatch, phaseOf, statusLabel } from './ledContent'
import type { ContentForm } from './ledContent'
import type { Emergency } from './emergencyModel'

const siteKey = (s: Scope) => `${s.tenant_id}/${s.site_id}`
const browserTz = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || 'Asia/Ho_Chi_Minh' } catch { return 'Asia/Ho_Chi_Minh' } }
const range = (a: string | null, b: string | null) => {
  const f = (v: string | null) => (v && !Number.isNaN(Date.parse(v)) ? new Date(v).toLocaleString('vi-VN', { dateStyle: 'short', timeStyle: 'short' }) : '—')
  return `${f(a)} → ${f(b)}`
}

export default function LedPage({ user, screens, activeEmergencies }: {
  user: User; screens: Asset[]; activeEmergencies: Emergency[]
}) {
  const qc = useQueryClient()
  const scopes = useMemo(() => scopesOf(screens), [screens])
  const [picked, setPicked] = useState('')
  const scope = picked ? scopes.find(s => siteKey(s) === picked) : scopes[0]
  const siteScreens = useMemo(() => screens.filter(s => scope && siteKey(s) === siteKey(scope)), [screens, scope])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [mode, setMode] = useState<'view' | 'create' | 'edit'>('view')
  const [showEnded, setShowEnded] = useState(false)
  const siteRoles = rolesAt(user, scope)
  const canCreate = siteRoles.some(role => ['ADMIN','CONTENT_AUTHOR'].includes(role))
  const [onlyPending, setOnlyPending] = useState(false)

  const list = useQuery({
    queryKey: ['content', scope ? siteKey(scope) : ''],
    queryFn: ({ signal }) => listContent(scope as Scope, signal),
    enabled: !!scope,
    refetchInterval: query => (isNotImplemented(query.state.error) ? false : 5000),
  })
  const notImplemented = isNotImplemented(list.error)
  const contents = useMemo(() => list.data?.items ?? [], [list.data])
  const selected = contents.find(c => c.contentId === selectedId) ?? null
  const groups = useMemo(() => buildPlaylists(onlyPending ? contents.filter(c => c.status === 'review') : contents, siteScreens.map(s => ({ assetId: s.asset_id, name: s.location_name ? `${s.asset_code} · ${s.location_name}` : s.asset_code })), showEnded), [contents, siteScreens, showEnded, onlyPending])

  const createM = useMutation({
    mutationFn: (f: ContentForm) => createContent(scope as Scope, formToCreateBody(f)),
    onSuccess: c => { setOnlyPending(false); void qc.invalidateQueries({ queryKey: ['content'] }); setSelectedId(c.contentId); setMode('view') },
  })
  const editM = useMutation({
    mutationFn: (f: ContentForm) => {
      const patch = formToPatch(selected!, f)
      if (!Object.keys(patch).length) throw new Error('Chưa có thay đổi nào để lưu')
      return updateContent(scope as Scope, selected!.contentId, patch)
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['content'] }); setMode('view') },
  })

  const activeHere = activeEmergencies.filter(e => scope && e.tenantId === scope.tenant_id && e.siteId === scope.site_id)

  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">DANH SÁCH PHÁT VÀ PHÊ DUYỆT</p>
          <h2>Nội dung màn hình LED</h2>
        </div>
        <div className="controls">
          {(scopes.length > 1 || (!scope && scopes.length > 0)) && (
            <label className="filter">Khu vực<select value={scope ? siteKey(scope) : ''} onChange={e => { setPicked(e.target.value); setSelectedId(null); setMode('view') }}>
              {!scope && <option value="">Chọn khu vực</option>}
              {scopes.map(s => <option key={siteKey(s)} value={siteKey(s)}>Site {s.site_id.slice(0, 8)}</option>)}
            </select></label>
          )}
          <label className="check"><input type="checkbox" checked={onlyPending} onChange={e => {setOnlyPending(e.target.checked); setSelectedId(null); setMode('view')}} /> Chờ duyệt ({contents.filter(c => c.status === 'review').length})</label>
          <label className="check"><input type="checkbox" disabled={onlyPending} checked={showEnded} onChange={e => setShowEnded(e.target.checked)} /> Hiện nội dung đã kết thúc</label>
          <button className="primary" disabled={!canCreate || list.isError || list.isPending} onClick={() => { setMode('create'); createM.reset() }}>+ Tạo nội dung</button>
        </div>
      </div>

      {activeHere.length > 0 && <p className="notice error">
        Lệnh khẩn cấp được ưu tiên trên màn hình đích. Chọn Chi tiết để kiểm tra từng màn hình.
      </p>}
      {!scope && <div className="notice"><span>Chưa xác định được màn hình LED tại khu vực này.</span></div>}
      {notImplemented && (
        <div role="alert" className="notice error">
          <span>Backend Staging chưa có API nội dung LED (<code>GET /api/v1/content</code> trả 404/405/501). Chưa thể tạo, duyệt hay xuất bản nội dung thật.</span>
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
                    <button aria-pressed={c.contentId === selectedId && mode !== 'create'} aria-controls="led-details" className={`playlist-item ${c.contentId === selectedId && mode !== 'create' ? 'selected' : ''}`} onClick={() => { setSelectedId(c.contentId); setMode('view'); requestAnimationFrame(() => document.getElementById('led-details')?.focus()) }}>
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

        <div id="led-details" role="region" aria-label="Nội dung được chọn" tabIndex={-1}>
          {mode === 'create' && scope && (
            <LedForm key={siteKey(scope)} mode="create" screens={siteScreens} initial={{ ...emptyForm(browserTz()), targetIds: siteScreens.length === 1 ? [siteScreens[0].asset_id] : [] }}
              busy={createM.isPending} error={createM.isError ? errorText(createM.error) : ''} onSubmit={f => createM.mutate(f)} onCancel={() => setMode('view')} />
          )}
          {mode === 'edit' && selected && scope && (
            <LedForm key={selected.contentId} mode="edit" screens={siteScreens} initial={contentToForm(selected, browserTz())}
              busy={editM.isPending} error={editM.isError ? errorText(editM.error) : ''} onSubmit={f => editM.mutate(f)} onCancel={() => setMode('view')} />
          )}
          {mode === 'view' && selected && scope && (
            <LedDetail key={`${selected.contentId}-${selected.version}-${selected.status}-${selected.pendingApprovalId}`}
              content={selected} scope={scope} user={{ ...user, roles: siteRoles }} screens={siteScreens} stale={list.isError}
              onEdit={() => { editM.reset(); setMode('edit') }} />
          )}
          {mode === 'view' && !selected && <div className="panel muted">Chọn một nội dung trong danh sách phát để xem trước, duyệt hoặc xuất bản.</div>}
        </div>
      </div>
    </section>
  )
}
