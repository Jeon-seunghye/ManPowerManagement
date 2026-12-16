import type { Person } from '../types'

const CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'
const JONG = ['', 'ㄱ', 'ㄲ', 'ㄳ', 'ㄴ', 'ㄵ', 'ㄶ', 'ㄷ', 'ㄹ', 'ㄺ', 'ㄻ', 'ㄼ', 'ㄽ', 'ㄾ', 'ㄿ', 'ㅀ', 'ㅁ', 'ㅂ', 'ㅄ',
  'ㅅ', 'ㅆ', 'ㅇ', 'ㅈ', 'ㅊ', 'ㅋ', 'ㅌ', 'ㅍ', 'ㅎ']
const syllable = (c: string) => {
  const code = (c ?? '').charCodeAt(0) - 0xAC00
  return code >= 0 && code <= 11171 ? code : -1
}

/** Does the name begin with what has been typed so far, counting a Korean syllable still being composed?
 *  "홍ㄱ", "홍기" and "홍길" all begin 홍길동; "간" begins 가나다 (the ㄴ moves on to the next syllable). */
export function startsLike(name: string, typed: string) {
  if (!typed) return false
  const head = typed.slice(0, -1)
  const last = typed.slice(-1)
  if (!name.startsWith(head)) return false
  const rest = name.slice(head.length)
  if (!rest) return false
  if (rest[0] === last) return true
  const full = syllable(rest[0])
  if (full < 0) return false
  const initial = CHO.indexOf(last)
  if (initial >= 0) return Math.floor(full / 588) === initial
  const part = syllable(last)
  if (part < 0) return false
  const final = part % 28
  if (final === 0) return Math.floor(part / 28) === Math.floor(full / 28)
  const next = syllable(rest[1])
  return part - final === full && next >= 0 && CHO.indexOf(JONG[final]) === Math.floor(next / 588)
}

/** The first consonant of every syllable: 홍길동 → ㅎㄱㄷ. */
const initials = (name: string) => [...name].map(c => {
  const code = syllable(c)
  return code < 0 ? c : CHO[Math.floor(code / 588)]
}).join('')
const onlyInitials = (text: string) => text.length > 1 && [...text].every(c => CHO.includes(c))

/** People to suggest for a typed name: the same name first, then names that begin with it. */
export function suggestPeople(people: Person[], query: string, limit = 8) {
  const q = query.trim().toLowerCase()
  if (!q) return []
  const consonants = onlyInitials(q)
  const rank = (p: Person) => {
    const name = p.name.trim().toLowerCase()
    if (name === q) return 0
    if (startsLike(name, q)) return 1
    if (consonants && initials(name).startsWith(q)) return 2
    if (name.includes(q)) return 3
    return (p.employeeId ?? '').toLowerCase().includes(q) ? 4 : -1
  }
  return people.map(p => ({ p, r: rank(p) })).filter(x => x.r >= 0)
    .sort((a, b) => a.r - b.r || a.p.name.localeCompare(b.p.name, 'ko')
      || (a.p.employeeId ?? '').localeCompare(b.p.employeeId ?? ''))
    .slice(0, limit).map(x => x.p)
}

export const sameName = (a: string, b: string) => a.replace(/\s+/g, '').toLowerCase() === b.replace(/\s+/g, '').toLowerCase()
