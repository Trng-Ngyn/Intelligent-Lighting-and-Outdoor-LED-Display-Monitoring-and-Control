/** Tiện ích đọc JSON không tin cậy từ backend (không ném lỗi, trả null khi sai kiểu). */
export const asRecord = (v: unknown): Record<string, unknown> | null =>
  v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null
export const asString = (v: unknown): string | null => (typeof v === 'string' && v.trim() ? v.trim() : null)
export const asNumber = (v: unknown): number | null =>
  v == null || v === '' || typeof v === 'boolean' || !Number.isFinite(Number(v)) ? null : Number(v)
export const asArray = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])
/** Đọc trường theo snake_case, chấp nhận camelCase nếu backend dùng kiểu khác. */
export const pick = (r: Record<string, unknown>, snake: string, camel: string): unknown => (snake in r ? r[snake] : r[camel])
