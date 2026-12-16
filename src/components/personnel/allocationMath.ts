import { agencies, type Agency, type Assignment } from '../../types'
import { isValidDate, monthKeys } from './months'
export function span(start: string, end: string) {
  if (!isValidDate(start) || !isValidDate(end) || start > end) return 0
  return (+end.slice(0, 4) - +start.slice(0, 4)) * 12 + (+end.slice(5, 7) - +start.slice(5, 7)) + 1
}
export function allocationMonths({start, end}: Pick<Assignment, 'start' | 'end'>) {
  const count = span(start, end)
  return count <= 1200 ? monthKeys(start, count) : []
}
export const validMM = (value: number) => Number.isFinite(value) && value >= 0 && value <= 1
// Sum the decimal representations sent in JSON, not binary floating-point values.
type Decimal = { digits: bigint; scale: number }
const zero: Decimal = {digits: 0n, scale: 0}
const one: Decimal = {digits: 1n, scale: 0}
function decimal(value: number): Decimal {
  const [mantissa, exponent = '0'] = String(value).split('e')
  const [whole, fraction = ''] = mantissa.split('.')
  return {digits: BigInt(whole + fraction), scale: fraction.length - Number(exponent)}
}
function combine(a: Decimal, b: Decimal, sign = 1n): Decimal {
  const scale = Math.max(a.scale, b.scale)
  return {scale, digits: a.digits * 10n ** BigInt(scale - a.scale) + sign * b.digits * 10n ** BigInt(scale - b.scale)}
}
function text({digits, scale}: Decimal): string {
  if (digits === 0n) return '0'
  const sign = digits < 0n ? '-' : ''
  const absolute = (digits < 0n ? -digits : digits).toString()
  if (scale <= 0) return sign + absolute + '0'.repeat(-scale)
  const padded = absolute.padStart(scale + 1, '0')
  const fraction = padded.slice(-scale).replace(/0+$/, '')
  return sign + padded.slice(0, -scale) + (fraction ? `.${fraction}` : '')
}
const rateText = (x: Decimal) => text({...x, scale: x.scale - 2})
export const mmToRate = (mm: number) => Number.isFinite(mm) ? Number(rateText(decimal(mm))) : NaN
export const rateToMM = (rate: number) => {
  if (!Number.isFinite(rate)) return NaN
  const x = decimal(rate)
  return Number(text({...x, scale: x.scale + 2}))
}
export type MonthlyAllocation = {
  month: string
  agencies: Record<Agency, { mm: string; rate: string }>
  total: { mm: string; rate: string }
  remainingRate: string
  excessRate: string
  complete: boolean
}
export function monthlyAllocations(rows: Assignment[]): MonthlyAllocation[] {
  const months = new Map<string, {values: Record<Agency, Decimal>; complete: boolean}>()
  for (const a of rows) {
    for (const month of allocationMonths(a)) {
      let entry = months.get(month)
      if (!entry) {
        entry = {values: {'서울시': zero, NIA: zero, '연구과제': zero}, complete: true}
        months.set(month, entry)
      }
      const mm = a.overrides?.[month] ?? a.monthlyMM
      if (Number.isFinite(mm) && mm >= 0) entry.values[a.agency] = combine(entry.values[a.agency], decimal(mm))
      else entry.complete = false
    }
  }
  const measure = (x: Decimal) => ({mm: text(x), rate: rateText(x)})
  return [...months].sort(([a], [b]) => a.localeCompare(b)).map(([month, {values, complete}]) => {
    const total = agencies.reduce((sum, agency) => combine(sum, values[agency]), zero)
    const remaining = combine(one, total, -1n)
    return {
      month,
      agencies: Object.fromEntries(agencies.map(agency => [agency, measure(values[agency])])) as MonthlyAllocation['agencies'],
      total: measure(total),
      remainingRate: remaining.digits >= 0n ? rateText(remaining) : '0',
      excessRate: remaining.digits < 0n ? rateText({...remaining, digits: -remaining.digits}) : '0',
      complete,
    }
  })
}
