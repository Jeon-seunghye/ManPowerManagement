import type { Assignment, Career, Category, Person } from '../../types'
import { today } from '../../model'
import { monthlyAllocations, span, validMM } from './allocationMath'
import { isValidDate } from './months'
export { span } from './allocationMath'
export type Tab = 'basic' | 'careers' | 'assignments' | 'certificate'
export type Errors = Record<string, string>
export const basicFields = [
  ['name', '이름', '이름을 입력하세요'],
  ['employeeId', '사번', '예: EMP-0025'],
  ['company', '소속', '기관 또는 회사명'],
  ['department', '부서', '예: 데이터분석팀'],
  ['position', '직책', '예: 선임연구원'],
] as const
export const blank: Person = {
  id: 0, name: '', employeeId: '', company: '', department: '', position: '',
  certificateStatus: '업로드 대기', careers: [], assignments: [],
}
export const newCareer = (): Career => ({workplace:'',role:'',start:'',end:'',ongoing:false,
  source:'직접 입력',verified:false})
export const newAssignment = (category: Category = 'SI'): Assignment => ({category,agency:'서울시',project:'',start:'',end:'',
  monthlyMM:1,monthCount:1,overrides:{}})
export function validate(p: Person, monthly = monthlyAllocations(p.assignments)): Errors {
  const issues: Errors = {}
  for (const [key,title] of basicFields) {
    if (!p[key].trim()) issues[`basic.${key}`] = `${title} 항목을 입력해 주세요.`
  }
  p.careers.forEach((c,i) => {
    const k = `careers.${i}.`
    if (!c.workplace.trim()) issues[k+'workplace'] = '근무처 또는 프로젝트명을 입력해 주세요.'
    if (!c.role.trim()) issues[k+'role'] = '담당 역할을 입력해 주세요.'
    if (!isValidDate(c.start)) issues[k+'start'] = '유효한 시작일을 입력해 주세요.'
    if (c.ongoing && c.start > today) issues[k+'start'] = '재직 중인 경력은 오늘 이후에 시작할 수 없습니다.'
    if (!c.ongoing && (!isValidDate(c.end) || c.end < c.start)) {
      issues[k+'end'] = '시작일과 같거나 이후인 종료일을 입력해 주세요.'
    }
  })
  p.assignments.forEach((a,i) => {
    const k = `assignments.${i}.`
    if (!a.project.trim()) issues[k+'project'] = '과제명을 입력해 주세요.'
    if (!isValidDate(a.start)) issues[k+'start'] = '유효한 투입 시작일을 입력해 주세요.'
    if (!isValidDate(a.end) || a.end < a.start) issues[k+'end'] = '시작일과 같거나 이후인 종료일을 입력해 주세요.'
    if (span(a.start,a.end)>1200) issues[k+'end'] = '투입 기간은 1200개월 이내로 입력해 주세요.'
    if (!Number.isInteger(a.monthCount) || a.monthCount < 1 || a.monthCount > 1200) {
      issues[k+'monthCount'] = '1~1200개월 사이의 정수를 입력해 주세요.'
    }
    if (!validMM(a.monthlyMM)) issues[k+'monthlyMM'] = '0~1 사이의 투입량을 입력해 주세요.'
    for (const [m,v] of Object.entries(a.overrides ?? {})) {
      if (!validMM(v)) issues[k+m] = '0~1 사이의 투입량을 입력해 주세요.'
    }
  })
  if (monthly.some(m => m.excessRate !== '0')) issues['assignments.total'] = '월별 투입률 합계를 100% 이하로 조정해 주세요.'
  return issues
}
