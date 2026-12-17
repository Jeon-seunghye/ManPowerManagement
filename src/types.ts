/** 분야: the kind of work. 기관: who it is for. A 연구과제 can be for any agency, as an SI project can. */
export type Category = 'SI' | '연구과제'
export const categories: Category[] = ['SI', '연구과제']
export type Agency = '서울시' | 'NIA' | '기타'
export const agencies: Agency[] = ['서울시', 'NIA', '기타']
export interface Career {
  workplace: string
  role: string
  start: string
  end: string
  ongoing: boolean
  source: string
  verified: boolean
}
export interface Assignment {
  category: Category
  agency: Agency
  project: string
  start: string
  end: string
  monthlyMM: number
  monthCount: number
  overrides?: Record<string, number>
}
export type KosaGrade = '초급' | '중급' | '고급' | '특급'
/** What recognition adds to a row for the review screen; never saved. */
export interface KosaReview { page?: number; confidence?: number; issues?: string[] }
export interface KosaWork extends KosaReview {
  verified: boolean; start: string; end: string; company: string; duty: string; department: string; position: string
}
export interface KosaTech extends KosaReview {
  verified: boolean; project: string; start: string; end: string; client: string; company: string
  position: string; duty: string
}
export interface KosaLicense extends KosaReview { name: string; number: string; acquiredOn: string; issuer: string }
export interface KosaEducation extends KosaReview { school: string; major: string; start: string; end: string; degree: string }
export interface KosaTraining extends KosaReview { period: string; course: string; number: string; institution: string }
export interface KosaAward extends KosaReview { date: string; kind: string; institution: string; basis: string }
export interface KosaSummary { workMonths: number; techMonths: number; careerMonths: number; grade: KosaGrade }
export interface KosaRecord extends Partial<KosaSummary> {
  name: string; birthDate: string; company: string; issueNumber: string; issuedOn: string; pages: number
  work: KosaWork[]; tech: KosaTech[]; licenses: KosaLicense[]; education: KosaEducation[]
  training: KosaTraining[]; awards: KosaAward[]
  recognizedAt?: string; engine?: string
}
export interface Person {
  id: number
  employeeId: string
  name: string
  company: string
  department: string
  position: string
  certificateStatus: string
  careers: Career[]
  assignments: Assignment[]
  isSample?: boolean
  hasOverAllocation?: boolean
  restricted?: boolean
  kosa?: KosaRecord
}
export interface Filters {
  business: string
  search: string
  agency: string
  company: string
  department: string
  month: string
  from: string
  to: string
  chartMonth: string
  chartAgency: string
}
export interface AssignmentRow { p: Person; a: Assignment }
export type ChangeFilter = (next: Partial<Filters>) => void
export interface WorkspaceUser {
  id: number
  username: string
  department: string
  role: 'admin' | 'department'
  active: boolean
}
export type ProjectTab = 'si' | 'research'
/** The dashboard has one tab for each 분야. */
export const tabCategory = (business: string): Category => business === 'research' ? '연구과제' : 'SI'
export const categoryTab = (category: Category): ProjectTab => category === '연구과제' ? 'research' : 'si'
