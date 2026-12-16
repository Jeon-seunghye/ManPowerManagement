// yyyy-mm-dd 문자열과 'yyyy-mm' 월 키만 다룬다.
export function isValidDate(s: unknown): boolean {
  if (typeof s !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(s)) return false
  const y = Number(s.slice(0, 4)), m = Number(s.slice(5, 7)), d = Number(s.slice(8, 10))
  if (y < 1900 || y > 2999 || m < 1 || m > 12 || d < 1) return false
  return d <= new Date(Date.UTC(y, m, 0)).getUTCDate()
}
export function monthKeys(start: string, monthCount: number): string[] {
  const head = /^(\d{4})-(\d{2})/.exec(String(start ?? ''))
  if (!head) return []
  let y = Number(head[1]), m = Number(head[2])
  if (m < 1 || m > 12) return []
  const n = Math.max(0, Math.min(1200, Math.floor(Number(monthCount) || 0)))
  const keys: string[] = []
  for (let i = 0; i < n; i++) {
    keys.push(`${y}-${String(m).padStart(2, '0')}`)
    if (++m > 12) { m = 1; y++ }
  }
  return keys
}
export function monthLabel(key: string): string {
  const [y, m] = String(key).split('-')
  return `${y}.${m}`
}
export function periodLabel(start: string, end: string, ongoing: boolean): string {
  const s = isValidDate(start) ? start : '미입력'
  if (ongoing) return `${s} ~ 재직 중`
  return `${s} ~ ${isValidDate(end) ? end : '미입력'}`
}
export function toNumberOr(v: string, fallback: number): number {
  const n = Number(v)
  return Number.isFinite(n) ? n : fallback
}
