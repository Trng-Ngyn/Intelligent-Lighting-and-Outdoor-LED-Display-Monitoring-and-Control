import { displayState } from './observation'
import { assetKey } from './api'
import type { Asset } from './api'

export type StatusEvent = {
  key: string
  name: string
  from: ReturnType<typeof displayState>
  to: ReturnType<typeof displayState>
  at: number
}

/**
 * So sánh hai lần polling /assets và trả về các đèn đổi trạng thái (Online/Lỗi/Mất kết nối).
 * Lần tải đầu tiên (prev = undefined) không tạo sự kiện; đèn mới xuất hiện hoặc biến mất cũng không.
 * Dữ liệu hoàn toàn đến từ API, không sinh sự kiện giả.
 */
export function diffStatuses(prev: Asset[] | undefined, next: Asset[], at: number): StatusEvent[] {
  if (!prev) return []
  const before = new Map(prev.map((a) => [assetKey(a), displayState(a)] as const))
  return next.flatMap((a) => {
    const from = before.get(assetKey(a))
    const to = displayState(a)
    return from && from !== to ? [{ key: assetKey(a), name: a.asset_code, from, to, at }] : []
  })
}
