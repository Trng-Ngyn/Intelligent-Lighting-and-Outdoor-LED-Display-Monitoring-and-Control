import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQueryClient, useQuery } from '@tanstack/react-query'
import { assetKey, rolesAt, groupKey, groupLabel, errorText, sendDim, commandState } from './api'
import type { Asset, User, CommandState } from './api'
import { Status } from './MapView'
type Outcome = {
  key: string
  name: string
  target: number
  at: number
  state: 'accepted' | 'error'
  detail: string
  id?: string
}
const FINAL_STATUS = ['executed', 'verified', 'rejected', 'expired', 'failed', 'unknown']
function describeCommand(state: CommandState) {
  const obs = state.result?.observed_value
  const reason = state.result?.reason || state.error
  return `Command: ${state.status}${obs ? ` · observed: ${obs.kind}=${String(obs.value)}` : ''}${reason ? ` · ${reason}` : ''}`
}
function CommandResult({ asset, id }: { asset: Asset; id: string }) {
  const q = useQuery({
    queryKey: ['command', assetKey(asset), id],
    queryFn: ({ signal }) => commandState(asset, id, signal),
    refetchInterval: (q) =>
      q.state.error ? false : FINAL_STATUS.includes(q.state.data?.status || '') ? false : 5000,
  })
  const state = q.data
  return (
    <small className="block muted">
      {q.isError
        ? `Không tra được ACK: ${errorText(q.error)}`
        : state
          ? describeCommand(state)
          : 'Đang tra cứu command.result…'}
    </small>
  )
}
export default function Dimming({ assets, user, stale }: { assets: Asset[]; user: User; stale: boolean }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState<'single' | 'group'>('single')
  const [params] = useSearchParams()
  const [selected, setSelected] = useState(params.get('asset') || '')
  const [level, setLevel] = useState<number | null>(null)
  const [outcomes, setOutcomes] = useState<Outcome[]>([])
  const groups = [...new Map(assets.map((a) => [groupKey(a), groupLabel(a)])).entries()]
  const targets = assets.filter((a) => (mode === 'single' ? assetKey(a) === selected : groupKey(a) === selected))
  const canDim = (a: Asset) => rolesAt(user, a).some((r) => r === 'ADMIN' || r === 'OPERATOR')
  const allowed = (targets.length ? targets : assets).some(canDim)
  const eligible = targets.filter(canDim).filter((a) => a.status === 'online')
  const observed = targets.length === 1 ? targets[0].brightness : null
  const brightness = level ?? observed ?? 50
  const mutation = useMutation({
    mutationFn: async ({ list, value }: { list: Asset[]; value: number }) => {
      const results: Outcome[] = []
      let cursor = 0
      await Promise.all(
        Array.from({ length: Math.min(4, list.length) }, async () => {
          while (cursor < list.length) {
            const a = list[cursor++]
            const base = { key: assetKey(a), name: a.asset_code, target: value, at: Date.now() }
            try {
              const r = await sendDim(a, value)
              results.push({
                ...base,
                state: 'accepted',
                detail: 'API đã tiếp nhận (202), chưa có ACK thiết bị',
                id: r.command_id,
              })
            } catch (e) {
              results.push({ ...base, state: 'error', detail: errorText(e) })
            }
            setOutcomes([...results])
          }
        }),
      )
      return results
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['assets'] }),
  })
  function apply() {
    if (!allowed || stale || mutation.isPending || !eligible.length || level === null) return
    if (!window.confirm(`Gửi lệnh ${brightness}% đến ${eligible.length} đèn đang Online?`)) return
    setOutcomes([])
    mutation.mutate({ list: eligible, value: brightness })
  }
  return (
    <section>
      <div className="section-title">
        <div>
          <p className="eyebrow">ĐIỀU KHIỂN CHIẾU SÁNG</p>
          <h2>Điều khiển Dimming</h2>
        </div>
      </div>
      {!allowed && <div className="notice error">Tài khoản không có quyền OPERATOR hoặc ADMIN.</div>}
      {stale && <div className="notice error">Dữ liệu thiết bị chưa được cập nhật. Tạm khóa gửi lệnh.</div>}
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_1.3fr] gap-4">
        <div className="panel">
          <div className="tabs">
            <button
              aria-pressed={mode === 'single'}
              className={mode === 'single' ? 'active' : ''}
              onClick={() => {
                setMode('single')
                setSelected('')
                setLevel(null)
              }}
              disabled={mutation.isPending}
            >
              Từng cột đèn
            </button>
            <button
              aria-pressed={mode === 'group'}
              className={mode === 'group' ? 'active' : ''}
              onClick={() => {
                setMode('group')
                setSelected('')
                setLevel(null)
              }}
              disabled={mutation.isPending}
            >
              Nhóm theo mạch / site
            </button>
          </div>
          <label className="field">
            Đối tượng điều khiển
            <select
              value={selected}
              onChange={(e) => {
                setSelected(e.target.value)
                setLevel(null)
              }}
              disabled={mutation.isPending}
            >
              <option value="">Chọn {mode === 'single' ? 'cột đèn' : 'nhóm'}</option>
              {mode === 'single'
                ? assets.map((a) => (
                    <option key={assetKey(a)} value={assetKey(a)}>
                      {a.asset_code} · {a.location_name || a.site_id.slice(0, 8)}
                    </option>
                  ))
                : groups.map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
            </select>
          </label>
          <div className="slider-head">
            <div>
              <p className="muted">Mức độ sáng yêu cầu</p>
              <strong className="big">{level === null ? '—' : `${brightness}%`}</strong>
            </div>
            <div className="muted">Quan sát: {observed == null ? '—' : `${observed}%`}</div>
          </div>
          <input
            aria-label="Mức độ sáng yêu cầu"
            aria-valuetext={brightness + '%'}
            type="range"
            min={0}
            max={100}
            step={1}
            value={brightness}
            disabled={!allowed || stale || !eligible.length || mutation.isPending}
            onChange={(e) => setLevel(Number(e.target.value))}
          />
          <div className="slider-marks">
            <span>0%</span>
            <span>25%</span>
            <span>50%</span>
            <span>75%</span>
            <span>100%</span>
          </div>
          <div className="tabs" role="group" aria-label="Mức nhanh">
            {[0, 25, 50, 75, 100].map((v) => (
              <button
                key={v}
                type="button"
                aria-pressed={level === v}
                className={level === v ? 'active' : ''}
                disabled={!allowed || stale || !eligible.length || mutation.isPending}
                onClick={() => setLevel(v)}
              >
                {v}%
              </button>
            ))}
          </div>
          <p className="muted">
            {targets.length} đèn được chọn · {eligible.length} Online · {targets.length - eligible.length} bỏ qua
            (trạng thái hoặc quyền)
          </p>
          <button
            className="primary w-full mt-4"
            disabled={!allowed || stale || !eligible.length || mutation.isPending || level === null}
            onClick={apply}
          >
            {mutation.isPending ? 'Đang gửi lệnh…' : 'Áp dụng độ sáng'}
          </button>
          <p className="muted mt-3">Dùng phím mũi tên hoặc chọn mức nhanh rồi xác nhận áp dụng.</p>
        </div>
        <div className="panel">
          <h3>Thiết bị trong phạm vi chọn</h3>
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Thiết bị đã chọn">
            <table>
              <thead>
                <tr>
                  <th>Cột đèn</th>
                  <th>Trạng thái</th>
                  <th>Độ sáng thực tế</th>
                </tr>
              </thead>
              <tbody>
                {targets.map((a) => (
                  <tr key={assetKey(a)}>
                    <td>{a.asset_code}</td>
                    <td>
                      <Status asset={a} />
                    </td>
                    <td>{a.brightness == null ? '—' : `${a.brightness}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!targets.length && <p className="muted">Chọn một cột đèn hoặc nhóm.</p>}
          </div>
        </div>
      </div>
      <div className="panel mt-4">
        <h3>Kết quả gửi lệnh trong phiên</h3>
        {!outcomes.length ? (
          <p className="muted">Chưa gửi lệnh.</p>
        ) : (
          <div className="table-wrap" tabIndex={0} role="region" aria-label="Kết quả gửi lệnh">
            <table>
              <thead>
                <tr>
                  <th>Thiết bị</th>
                  <th>Yêu cầu</th>
                  <th>Phản hồi API</th>
                  <th>Đối chiếu telemetry</th>
                </tr>
              </thead>
              <tbody>
                {outcomes.map((o) => {
                  const a = assets.find((x) => assetKey(x) === o.key)
                  const matched =
                    o.state === 'accepted' &&
                    a?.source_time &&
                    Date.parse(a.source_time) > o.at &&
                    a.brightness === o.target &&
                    a.status === 'online'
                  return (
                    <tr key={o.key}>
                      <td>{o.name}</td>
                      <td>{o.target}%</td>
                      <td className={o.state === 'error' ? 'bad' : 'good'}>
                        {o.detail}
                        {o.id && <small className="block">{o.id}</small>}
                        {o.id && a && o.state === 'accepted' && <CommandResult asset={a} id={o.id} />}
                      </td>
                      <td>
                        {o.state === 'error'
                          ? 'Không xác nhận'
                          : matched
                            ? 'Telemetry mới khớp mức yêu cầu (không phải ACK)'
                            : 'Chờ telemetry mới khớp mức yêu cầu'}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}
