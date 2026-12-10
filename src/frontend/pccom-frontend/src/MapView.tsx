import { Fragment, useEffect, useMemo } from 'react'
import { Link } from 'react-router-dom'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet'
import { assetKey } from './api'
import type { Asset } from './api'
import type { AlertItem } from './alertModel'

export const labels = { online: 'Online', fault: 'Lỗi', offline: 'Mất kết nối' }
const colors = { online: '#36d9ab', fault: '#ff6475', offline: '#8795aa' }
const ALERT_RING = '#ffb454'

export const hasPosition = (a: Asset) =>
  typeof a.latitude === 'number' && typeof a.longitude === 'number' &&
  Number.isFinite(a.latitude) && Number.isFinite(a.longitude) &&
  Math.abs(a.latitude) <= 90 && Math.abs(a.longitude) <= 180

function Fit({ coords }: { coords: [number, number][] }) {
  const map = useMap()
  const signature = JSON.stringify(coords)
  useEffect(() => {
    const points = JSON.parse(signature) as [number, number][]
    if (points.length) map.fitBounds(points, { padding: [35, 35], maxZoom: 16 })
  }, [map, signature])
  return null
}

export function Status({ asset }: { asset: Asset }) {
  return <span className={`status ${asset.status}`}><i />{labels[asset.status] || 'Chưa rõ'}</span>
}

type Props = {
  assets: Asset[]
  /** Cảnh báo AI còn hiệu lực theo asset_id; có thì marker được vẽ thêm vòng màu cam. */
  alertsByAsset?: Map<string, AlertItem[]>
}

export default function MapView({ assets, alertsByAsset }: Props) {
  const located = useMemo(() => assets.filter(hasPosition), [assets])
  const coords = located.map(a => [a.latitude!, a.longitude!] as [number, number])
  const alertedCount = located.filter(a => alertsByAsset?.has(a.asset_id)).length

  return (
    <>
      <div className="map-frame">
        <MapContainer center={[16.0678, 108.22]} zoom={12} scrollWheelZoom style={{ height: '100%', width: '100%' }}>
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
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
                  pathOptions={{ color: '#13233d', weight: 2, fillColor: colors[a.status] || colors.offline, fillOpacity: 1 }}>
                  <Popup>
                    <b>{a.asset_code}</b><br />
                    {a.location_name || 'Chưa có tên vị trí'}<br />
                    {labels[a.status]}<br />
                    Dimming thực tế: {a.brightness == null ? '—' : `${a.brightness}%`}<br />
                    Telemetry: {a.last_seen ? new Date(a.last_seen).toLocaleString('vi-VN') : 'Chưa có'}<br />
                    {alerts && <>Cảnh báo AI: {alerts.map(x => x.fault_code ?? x.raw_fault).join(', ')}<br /></>}
                    <Link to={`/dimming?asset=${encodeURIComponent(assetKey(a))}`}>Điều khiển độ sáng →</Link>
                  </Popup>
                </CircleMarker>
              </Fragment>
            )
          })}
        </MapContainer>
      </div>
      <div className="legend">
        <span><i style={{ background: colors.online }} /> Online</span>
        <span><i style={{ background: colors.fault }} /> Lỗi</span>
        <span><i style={{ background: colors.offline }} /> Mất kết nối</span>
        {alertsByAsset && <span><i style={{ background: 'transparent', border: `2px solid ${ALERT_RING}` }} /> Có cảnh báo AI ({alertedCount})</span>}
        <span>{located.length}/{assets.length} có tọa độ</span>
      </div>
      {!located.length && <p className="muted">Chưa có tọa độ Pilot từ API; không tạo marker giả.</p>}
    </>
  )
}
