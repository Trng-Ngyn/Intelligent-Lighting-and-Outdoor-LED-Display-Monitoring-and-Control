import { memo, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
} from 'recharts'
import { assetKey, errorText, scopesOf, series } from './api'
import type { Asset, Sample } from './api'
import { isDemo, localTime, stepSeconds, timeline } from './observation'
import type { Hours } from './observation'

const shortTime = new Intl.DateTimeFormat('vi-VN', {
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Ho_Chi_Minh',
})
const timeLabel = (value: string) => shortTime.format(Date.parse(value))
const amount = (n?: number | null, unit = '') => (n == null ? '—' : n.toFixed(3) + unit)
const detail = (n: number | null) => (n == null ? 'Thiếu số đo' : String(n))
const tooltip = { background: '#101d30', borderColor: '#526b87', borderRadius: 8 }

// The table below the plots also exposes individual values and missing intervals without hover.
const Plot = memo(function Plot({ data, power }: { data: Sample[]; power: boolean }) {
  const axes = [
    <CartesianGrid key="grid" stroke="#2b405a" vertical={false} strokeDasharray="3 3" />,
    <XAxis key="time" dataKey="bucket" tickFormatter={timeLabel} stroke="#a6bad3" minTickGap={28} />,
    <YAxis key="amount" stroke="#a6bad3" width={54} tickFormatter={(n) => String(+n.toPrecision(3))} />,
    <Tooltip
      key="tip"
      labelFormatter={timeLabel}
      contentStyle={tooltip}
      cursor={{ fill: '#526b8733' }}
      isAnimationActive={false}
    />,
  ]
  return (
    <div className="chart" aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%" debounce={50}>
        {power ? (
          <LineChart data={data} margin={{ top: 12, right: 16, left: 0, bottom: 0 }}>
            {axes}
            <Line
              type="linear"
              dataKey="power_kw"
              name="Công suất (kW)"
              stroke="#71b6ff"
              strokeWidth={2.5}
              dot={{ r: data.length > 80 ? 1 : 2, strokeWidth: 0, fill: '#91caff' }}
              connectNulls={false}
              isAnimationActive={false}
            />
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ top: 12, right: 16, left: 0, bottom: 0 }}>
            {axes}
            <Bar
              dataKey="energy_kwh"
              name="Điện năng (kWh)"
              fill="#36d9ab"
              radius={[3, 3, 0, 0]}
              isAnimationActive={false}
            />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  )
})

function Readings({ points }: { points: Sample[] }) {
  const [expanded, setExpanded] = useState(false)
  return (
    <details className="review-log readings" onToggle={(event) => setExpanded(event.currentTarget.open)}>
      <summary>Xem bảng số liệu ({points.length} khoảng, UTC+7)</summary>
      {expanded && (
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Số đo theo thời gian">
          <table>
            <caption>Công suất và điện năng theo thời điểm bắt đầu khoảng đo</caption>
            <thead>
              <tr>
                <th scope="col">Giờ và ngày</th>
                <th scope="col">Công suất (kW)</th>
                <th scope="col">Số đèn (kW)</th>
                <th scope="col">Điện năng (kWh)</th>
                <th scope="col">Số đèn (kWh)</th>
              </tr>
            </thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.bucket}>
                  <th scope="row">{localTime(p.bucket)}</th>
                  <td>{detail(p.power_kw)}</td>
                  <td>{p.power_assets}</td>
                  <td>{detail(p.energy_kwh)}</td>
                  <td>{p.energy_assets}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  )
}

export default function Energy({ assets }: { assets: Asset[] }) {
  const [hours, setHours] = useState<Hours>(1)
  const [selected, setSelected] = useState('')
  const asset = assets.find((a) => assetKey(a) === selected)
  const scopes = scopesOf(asset ? [asset] : assets)
  const missing = !!selected && !asset
  const enabled = scopes.length > 0 && !missing
  const q = useQuery({
    queryKey: ['series', hours, selected, scopes],
    queryFn: ({ signal }) => series(hours, scopes, asset?.asset_id, signal),
    enabled,
    refetchInterval: 5000,
  })
  const data = useMemo(
    () => (enabled && q.data ? timeline(q.data.samples, hours, q.data.end) : null),
    [enabled, hours, q.data],
  )
  const bucket = stepSeconds(hours) / 60
  const demo = asset ? isDemo(asset) : assets.some(isDemo)

  return (
    <section className="energy">
      <div className="section-title">
        <div>
          <p className="eyebrow">ĐÈN ĐƯỜNG · UTC+7</p>
          <h2>Giám sát năng lượng</h2>
          <p className="muted">
            Mỗi khoảng {bucket} phút · Cập nhật sau 5 giây
            {demo && !missing && <strong className="amber"> · Phạm vi có thiết bị DEMO</strong>}
          </p>
        </div>
        <div className="controls">
          <label className="filter">
            Thiết bị
            <select value={selected} onChange={(e) => setSelected(e.target.value)}>
              <option value="">Tất cả đèn trong phạm vi API</option>
              {missing && <option value={selected}>Thiết bị không còn trong danh sách</option>}
              {assets.map((a) => (
                <option key={assetKey(a)} value={assetKey(a)}>
                  {a.asset_code}
                  {isDemo(a) ? ' · DEMO' : ''}
                </option>
              ))}
            </select>
          </label>
          <label className="filter">
            Khoảng thời gian
            <select value={hours} onChange={(e) => setHours(Number(e.target.value) as Hours)}>
              {[1, 6, 24].map((h) => (
                <option key={h} value={h}>
                  {h} giờ gần nhất
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>
      {enabled && q.isError && (
        <div role="alert" className="notice error">
          <span>
            {errorText(q.error)} {data && '· Đang hiển thị lần đọc cũ lúc ' + localTime(q.dataUpdatedAt)}
          </span>
          <button onClick={() => q.refetch()}>Thử lại</button>
        </div>
      )}
      {!enabled || q.isPending || (data && !data.hasData) ? (
        <p className="panel empty-chart" role="status">
          {missing
            ? 'Thiết bị đã rời phạm vi. Hãy chọn lại đèn.'
            : !enabled
              ? 'Chưa có đèn để truy vấn dữ liệu năng lượng.'
              : q.isPending
                ? 'Đang tải số đo…'
                : 'Chưa có số đo trong khoảng đã chọn. Chưa thể tính công suất và điện năng.'}
        </p>
      ) : null}
      <div className="plot-grid">
        <div className="panel">
          <h3>Công suất ở khoảng mới nhất</h3>
          <strong className="big power-value">{amount(data?.latest.power_kw, ' kW')}</strong>
          {data && (
            <p className="muted">
              {data.powerCount}/{data.points.length} khoảng có số đo · Mốc cuối {localTime(data.latest.bucket)}
            </p>
          )}
          {!!data?.powerCount && <Plot data={data.points} power />}
        </div>
        <div className="panel">
          <h3>Điện năng ghi nhận trong {hours} giờ</h3>
          <strong className="big good">{amount(data?.total, ' kWh')}</strong>
          {data && (
            <p className="muted">
              {data.energyCount}/{data.points.length} khoảng có số đo · Mỗi cột tương ứng {bucket} phút
            </p>
          )}
          {!!data?.energyCount && <Plot data={data.points} power={false} />}
        </div>
      </div>
      <p className="muted mt-3">
        Dấu — biểu thị thiếu số đo. Tổng chỉ cộng điện năng các khoảng có dữ liệu. Hai khoảng ở biên có thể chưa đủ{' '}
        {bucket} phút.
      </p>
      {data?.hasData && <Readings points={data.points} />}
    </section>
  )
}
