import type { KosaGrade, Person } from '../../types'
import './grade.css'

const tones: Record<KosaGrade, string> = { '초급': 'g1', '중급': 'g2', '고급': 'g3', '특급': 'g4' }

/** 12개월 단위로 읽기 쉽게: 231 → "19년 3개월" */
export function monthsText(months?: number) {
  if (!Number.isFinite(months)) return '-'
  const years = Math.floor((months as number) / 12)
  const rest = (months as number) % 12
  return years ? `${years}년${rest ? ` ${rest}개월` : ''}` : `${rest}개월`
}

export function gradeTitle(person: Pick<Person, 'kosa'>) {
  const kosa = person.kosa
  return kosa?.grade ? `KOSA 확인 근무경력 ${monthsText(kosa.careerMonths)} 기준 ${kosa.grade}` : 'KOSA 경력증명서 미반영'
}

export default function GradeBadge({ grade, title, small = false }: { grade?: KosaGrade; title?: string; small?: boolean }) {
  if (!grade) return null
  return <span className={`grade-badge ${tones[grade] ?? 'g1'}${small ? ' is-small' : ''}`} title={title}>{grade}</span>
}
