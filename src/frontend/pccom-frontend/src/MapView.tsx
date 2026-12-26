import { Fragment, useState, useEffect, useMemo } from 'react'
import { Link } from 'react-router-dom'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet'
import { assetKey } from './api'
import type { Asset } from './api'
import type { AlertItem } from './alertModel'

import { stateLabels as labels, displayState, localTime } from './observation'
export { labels }
const colors = { online: '#36d9ab', degraded: '#ff6475', offline: '#8795aa', unknown: '#c2adff', never: '#ffcc75' }
const ALERT_RING = '#ffb454'

export const hasPosition = (a: Asset) =>
  typeof a.latitude === 'number' && typeof a.longitude === 'number' &&
  Number.isFinite(a.latitude) && Number.isFinite(a.longitude) &&
  Math.abs(a.latitude) <= 90 && Math.abs(a.longitude) <= 180

function Fit({ coords }: { coords: [number, number][] }) {
  const map = useMap()
  const signature = JSON.stringify(coords)
  useEffect(() => {
    const container = map.getContainer()
    container.setAttribute('aria-label', 'Bản đồ vị trí cột đèn')
    container.setAttribute('role', 'group')
    const points = JSON.parse(signature) as [number, number][]
    if (points.length) map.fitBounds(points, { padding: [35, 35], maxZoom: 16, animate: false })
  }, [map, signature])
  return null
}

export function Status({ asset }: { asset: Asset }) {
  const state = displayState(asset)
  return <span className={'status ' + (state === 'never' ? 'offline never' : state)}><i />{labels[state] || 'Chưa rõ'}</span>
}

type Props = {
  assets: Asset[]
  /** Cảnh báo AI còn hiệu lực theo asset_id; có thì marker được vẽ thêm vòng màu cam. */
  alertsByAsset?: Map<string, AlertItem[]>
}

export default function MapView({ assets, alertsByAsset }: Props) {
  const [tileFailed, setTileFailed] = useState(false)
  const located = useMemo(() => assets.filter(hasPosition), [assets])
  const coords = located.map(a => [a.latitude!, a.longitude!] as [number, number])
  const alertedCount = located.filter(a => alertsByAsset?.has(a.asset_id)).length

  return (
    <>
      {located.length > 0 && <div className="map-frame" role="region" aria-label="Bản đồ đèn. Dùng phím mũi tên để di chuyển và phím cộng hoặc trừ để thu phóng.">
        <MapContainer zoomAnimation={false} center={coords[0]} zoom={12} scrollWheelZoom={false} style={{ height: '100%', width: '100%' }}>
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url={import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'}
            eventHandlers={{ tileerror: () => setTileFailed(true) }}
          />
          <Fit coords={coords} />
          {located.map(a => {
            const alerts = alertsByAsset?.get(a.asset_id)
            return (
              <Fragment key={assetKey(a)}>
                {alerts && (
                  <CircleMarker center={[a.latitude!, a.longitude!]} radius={14} interactive={false}
                    pathOptions={{ color: ALERT_RING, weight: 3, fill: false }} />
                )}
                <CircleMarker center={[a.latitude!, a.longitude!]} radius={8}
                  pathOptions={{ color: '#13233d', weight: 2, fillColor: colors[displayState(a)] || colors.offline, fillOpacity: 1 }}>
                  <Popup>
                    <b>{a.asset_code}</b><br />
                    {a.location_name || 'Chưa có tên vị trí'}<br />
                    {labels[displayState(a)]}<br />
                    Dimming thực tế: {a.brightness == null ? '—' : `${a.brightness}%`}<br />
                    Nhận lúc (UTC+7) · {localTime(a.last_seen)}<br />
                    {alerts && <>Cảnh báo AI: {alerts.map(x => x.fault_code ?? x.raw_fault).join(', ')}<br /></>}
                    <Link to={`/dimming?asset=${encodeURIComponent(assetKey(a))}`}>Điều khiển độ sáng →</Link>
                  </Popup>
                </CircleMarker>
              </Fragment>
            )
          })}
        </MapContainer>
      </div>}
      <div className="legend">
        <span><i style={{ background: colors.online }} /> Online</span>
        <span><i style={{ background: colors.degraded }} /> Degraded · Có lỗi</span>
        <span><i style={{ background: colors.offline }} /> Offline · Mất kết nối</span>
        {(['never','unknown'] as const).map(key => located.some(a => displayState(a) === key) &&
          <span key={key}><i style={{ background: colors[key] }} /> {labels[key]}</span>)}
        {alertsByAsset && <span><i style={{ background: 'transparent', border: `2px solid ${ALERT_RING}` }} /> Có cảnh báo AI ({alertedCount})</span>}
        <span>{located.length}/{assets.length} có tọa độ</span>
      </div>
      {tileFailed && <p className="muted">Không tải được một số ô nền bản đồ. Vị trí thiết bị vẫn lấy từ API.</p>}
      {!located.length && <p className="muted">Chưa có tọa độ cho các đèn trong phạm vi này.</p>}
    </>
  )
}
