import { agencies, Assignment, Filters, Person } from './types'
export function dateString(d: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
export const today = dateString(new Date())
export const currentMonth = today.slice(0, 7)
export const initialFilters: Filters = {
  business: 'si', search: '', agency: '', company: '', department: '', from: '', to: '',
  month: currentMonth, chartMonth: '', chartAgency: '',
}
export const monthLabel = (m: string) => `${m.slice(0,4)}년 ${+m.slice(5)}월`
export const displayDate = (d: string) => d.replace(/-/g, '.')
export function monthsBefore(m: string, n: number) {
  const [year, month] = m.split('-').map(Number)
  return dateString(new Date(year, month - 1 - n, 1)).slice(0, 7)
}
export function daysLeft(d: string) {
  return Math.round((Date.parse(d) - Date.parse(today)) / 86400000)
}
export function monthMatch(a: Assignment, m: string) {
  return a.start.slice(0, 7) <= m && a.end.slice(0, 7) >= m
}
export const mmAt = (a: Assignment, month: string) => a.overrides?.[month] ?? a.monthlyMM
export function totalExperience(p: Person): string {
  const ranges = p.careers.map(c => [c.start, c.ongoing ? today : c.end])
    .filter(([s,e]) => s && e && s <= e)
    .map(pair => pair.map(d => Number(d.slice(0,4))*12 + Number(d.slice(5,7))))
    .sort((a,b) => a[0] - b[0])
  let count = 0
  let last = -1
  for (const [s,e] of ranges) {
    count += Math.max(0, e - Math.max(s, last + 1) + 1)
    last = Math.max(last,e)
  }
  return `${count >= 12 ? `${Math.floor(count / 12)}년 ` : ''}${count % 12}개월`.trim()
}
export function basePeople(people: Person[], f: Filters) {
  const q = f.search.trim().toLowerCase()
  return people.filter(p => `${p.name} ${p.employeeId}`.toLowerCase().includes(q)
    && (!f.company || p.company === f.company)
    && (!f.department || p.department === f.department))
    .map(p => ({ ...p, assignments: p.assignments.filter(a =>
      (!f.agency || a.agency === f.agency) && (!f.from || a.end >= f.from) && (!f.to || a.start <= f.to)) }))
    .filter(p => p.assignments.length || (!f.agency && !f.from && !f.to))
}
export function visiblePeople(people: Person[], f: Filters) {
  const m = f.chartMonth || f.month
  return people.map(p => ({ ...p, assignments: p.assignments.filter(a => monthMatch(a,m)
    && (!f.chartAgency || a.agency === f.chartAgency)) }))
    .filter(p => p.assignments.length || (!f.chartMonth && !f.agency && !f.from && !f.to
      && people.find(x => x.id === p.id)?.assignments.length === 0))
}
export function monthStats(people: Person[], m: string, mode: 'mm' | 'count') {
  return Object.fromEntries(agencies.map(agency => {
    let value = 0
    people.forEach(p => {
      const rows = p.assignments.filter(a => a.agency === agency && monthMatch(a,m))
      value += mode === 'count' ? Number(rows.length > 0) : rows.reduce((sum,a) => sum + mmAt(a,m),0)
    })
    return [agency, Number(value.toFixed(2))]
  }))
}
export const agencyClass = (s: string) => s === '서울시' ? 'seoul' : s === 'NIA' ? 'nia' : 'research'
