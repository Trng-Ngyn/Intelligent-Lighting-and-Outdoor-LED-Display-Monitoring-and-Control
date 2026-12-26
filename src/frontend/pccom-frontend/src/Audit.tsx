import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api, errorText } from './api'
import type { User } from './api'

type EventRow = {
  eventId: string; timestamp: string; action: string; actorUsername: string | null
  actorId: string; target: string; policyOutcome: string; finalState: string; correlationId: string
}
type Verification = { valid: boolean; checked_events: number }

export default function Audit({ user }: { user: User }) {
  const tenants = [...new Set((user.scopes ?? [])
    .filter(site => site.roles.some(r => ['ADMIN', 'AUDITOR'].includes(r)))
    .map(site => site.tenant_id))]
  const [selected, setSelected] = useState('')
  const tenant = tenants.includes(selected) ? selected : tenants[0]
  const headers = { 'X-Tenant-Id': tenant }
  const enabled = !!tenant && !!user.permissions?.includes('audit:read')
  const rows = useQuery({
    queryKey: ['audit', tenant], enabled,
    queryFn: async ({ signal }) => (await api.get<EventRow[]>('/api/v1/audit-events', { headers, signal, params: { limit: 100 } })).data,
  })
  const verify = useQuery({
    queryKey: ['audit-integrity', tenant], enabled: false,
    queryFn: async ({ signal }) => (await api.get<Verification>('/api/v1/audit-events/verify', { headers, signal })).data,
  })
  if (!enabled) return <p>Không có phạm vi được cấp quyền xem nhật ký.</p>
  return <section>
    <div className="section-title">
      <div><p className="eyebrow">SEC 04</p><h2>Nhật ký kiểm toán</h2></div>
      <div className="controls">
        {tenants.length > 1 && <select aria-label="Đơn vị" value={tenant} onChange={e => setSelected(e.target.value)}>
          {tenants.map(t => <option key={t}>{t}</option>)}
        </select>}
        <button disabled={rows.isFetching} onClick={() => rows.refetch()}>Làm mới</button>
        <button className="primary" disabled={verify.isFetching} onClick={() => verify.refetch()}>Kiểm tra toàn vẹn</button>
      </div>
    </div>
    {verify.isSuccess && <p role="status" className={verify.data.valid ? 'good' : 'bad'}>
      {verify.data.valid ? 'Nhật ký hợp lệ' : 'Nhật ký có sai lệch'} · {verify.data.checked_events} sự kiện · {new Date(verify.dataUpdatedAt).toLocaleString('vi-VN')}
    </p>}
    {(rows.isError || verify.isError) && <p className="bad" role="alert">{errorText(rows.error || verify.error)}</p>}
    <div className="panel mt-4"><h3>100 sự kiện gần nhất</h3>
      {rows.isPending ? <p>Đang tải…</p> : rows.data?.length === 0 ? <p>Chưa có sự kiện.</p> :
        <div className="table-wrap" role="region" tabIndex={0} aria-label="Sự kiện kiểm toán"><table>
          <thead><tr><th>Thời gian</th><th>Thao tác</th><th>Người thực hiện</th><th>Đối tượng</th><th>Kết quả</th></tr></thead>
          <tbody>{rows.data?.map(row => <tr key={row.eventId}>
            <td>{new Date(row.timestamp).toLocaleString('vi-VN')}</td>
            <td>{row.action}</td><td>{row.actorUsername ?? row.actorId}</td>
            <td>{row.target}<small className="block muted">ID · {row.correlationId}</small></td>
            <td>{row.policyOutcome} · {row.finalState}</td>
          </tr>)}</tbody>
        </table></div>}
    </div>
  </section>
}
