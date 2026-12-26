export function normalizeStatus(value: unknown) {
  switch (String(value ?? '').toLowerCase()) {
    case 'online': return 'online'
    case 'offline': return 'offline'
    case 'degraded':
    case 'fault': return 'degraded'
    default: return 'unknown'
  }
}
