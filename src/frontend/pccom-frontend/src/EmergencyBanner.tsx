import { NavLink } from 'react-router-dom'
import { useNow } from './hooks'
import { elapsedFraction, formatCountdown, remainingFrom } from './emergencyModel'
import type { Emergency } from './emergencyModel'

/**
 * Đồng hồ đếm ngược TTL. Số giây còn lại lấy từ server tại lúc nhận (receivedAt), sau đó trừ thời gian trôi qua,
 * nên không phụ thuộc đồng hồ máy. Khi về 0 giao diện chờ lần truy vấn kế tiếp xác nhận backend đã khôi phục.
 */
export function Countdown({ emergency, receivedAt, large }: { emergency: Emergency; receivedAt: number; large?: boolean }) {
  const now = useNow(1000)
  const rem = remainingFrom(emergency, receivedAt, now)
  const done = emergency.status === 'active' && rem.seconds <= 0
  return (
    <div className="countdown-wrap">
      <span className={`countdown ${large ? 'countdown-large' : ''}`} aria-live="off">{done ? 'Đang khôi phục…' : formatCountdown(rem.seconds)}</span>
      <div className="progress" aria-hidden="true"><i style={{ width: `${Math.round(elapsedFraction(emergency, rem.seconds) * 100)}%` }} /></div>
      {rem.source === 'local-clock' && <small className="muted block">Backend không trả thời gian còn lại: đang tính theo đồng hồ máy, có thể lệch.</small>}
    </div>
  )
}

/** Dải cảnh báo cố định trên đầu mọi trang khi có lệnh khẩn cấp đang phát. */
export default function EmergencyBanner({ active, receivedAt }: { active: Emergency[]; receivedAt: number }) {
  if (!active.length) return null
  return (
    <div className="emergency-banner" role="alert">
      {active.map(e => (
        <div className="emergency-banner-row" key={e.emergencyId}>
          <strong>⚠ ĐANG PHÁT KHẨN CẤP</strong>
          <span className="emergency-banner-msg">{e.message ?? e.emergencyReason ?? ''}</span>
          <div>Còn lại: <Countdown emergency={e} receivedAt={receivedAt} /></div>
          <NavLink to="/emergency" className="emergency-banner-link">Chi tiết</NavLink>
        </div>
      ))}
    </div>
  )
}
