import { useLayoutEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { Siren } from 'lucide-react'
import { useNow } from './hooks'
import { elapsedFraction, formatCountdown, remainingFrom } from './emergencyModel'
import type { Emergency } from './emergencyModel'

export function Countdown({
  emergency,
  receivedAt,
  large,
}: {
  emergency: Emergency
  receivedAt: number
  large?: boolean
}) {
  const now = useNow()
  const rem = remainingFrom(emergency, receivedAt, now)
  const unknown = emergency.remainingSeconds == null && !Number.isFinite(Date.parse(emergency.expiresAt ?? ''))
  return (
    <div className="countdown-wrap">
      <span
        className={'countdown' + (large ? ' countdown-large' : '')}
        role="timer"
        aria-label="Thời gian còn lại"
        aria-live="off"
      >
        {unknown ? 'Chưa rõ thời hạn' : rem.seconds <= 0 ? 'Chờ máy chủ xác nhận' : formatCountdown(rem.seconds)}
      </span>
      {!unknown && (
        <div className="progress" aria-hidden="true">
          <i style={{ width: elapsedFraction(emergency, rem.seconds) * 100 + '%' }} />
        </div>
      )}
      {!unknown && rem.source === 'local-clock' && <small className="block">Ước tính theo đồng hồ máy</small>}
    </div>
  )
}

export default function EmergencyBanner({
  active,
  receivedAt,
  failed,
}: {
  active: Emergency[]
  receivedAt: number
  failed: boolean
}) {
  const banner = useRef<HTMLElement>(null)
  const visible = !!active.length || failed
  useLayoutEffect(() => {
    const el = banner.current
    if (!el) return
    const root = document.documentElement
    const observer = new ResizeObserver(() => {
      root.style.setProperty('--banner-height', el.offsetHeight + 'px')
    })
    observer.observe(el)
    return () => {
      observer.disconnect()
      root.style.removeProperty('--banner-height')
    }
  }, [visible])

  return (
    <>
      {/* Announce changes to the message once. The ticking clock stays outside this region. */}
      <div className="sr-only" role="alert" aria-atomic="true">
        {failed ? 'Chưa cập nhật được trạng thái khẩn cấp. ' : ''}
        {active.map((e) => 'Lệnh khẩn cấp ' + (e.title ?? '') + ' ' + (e.message ?? '')).join('. ')}
      </div>
      {visible && (
        <section ref={banner} className="emergency-banner" tabIndex={0} aria-label="Thông báo khẩn cấp">
          {failed && (
            <p>Chưa cập nhật được trạng thái khẩn cấp. {active.length > 0 && 'Đang hiển thị dữ liệu cũ.'}</p>
          )}
          {active.map((e) => {
            const severity =
              e.severityLevel === 'warning'
                ? 'Cảnh báo'
                : e.severityLevel === 'high'
                  ? 'Mức cao'
                  : e.severityLevel === 'critical'
                    ? 'Nghiêm trọng'
                    : 'Khẩn cấp'
            const params = new URLSearchParams({ site: e.tenantId + '/' + e.siteId, broadcast: e.emergencyId })
            return (
              <div className="emergency-banner-row" key={e.emergencyId}>
                <div>
                  <strong className="banner-label">
                    <Siren size={18} aria-hidden /> KHẨN CẤP
                  </strong>
                  <small>
                    {severity} · {e.targets.length} màn hình
                  </small>
                </div>
                <div className="emergency-banner-msg">
                  <strong>{e.title}</strong>
                  <p>{e.message || e.emergencyReason}</p>
                </div>
                <Countdown emergency={e} receivedAt={receivedAt} />
                <Link to={'/emergency?' + params} className="emergency-banner-link">
                  Chi tiết
                  <span className="sr-only">
                    {' '}
                    {e.title} · {e.siteId?.slice(0, 8)}
                  </span>
                </Link>
              </div>
            )
          })}
        </section>
      )}
    </>
  )
}
