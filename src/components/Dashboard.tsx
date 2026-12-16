import { useMemo } from 'react'
import { ChangeFilter, Filters, Person, WorkspaceUser } from '../types'
import { daysLeft, displayDate, initialFilters, today } from '../model'
import { Icon } from './Icon'
import { MonthPicker } from './Filters'
import Metrics from './Metrics'
import AllocationChart from './AllocationChart'
import ExpiryPanel from './ExpiryPanel'
import DetailTable from './DetailTable'
import ScopeBar from './ScopeBar'
export default function Dashboard({people,base,filters,onChange,onSelect,onForm,hasSample,user,departments,canEdit}:{
  people:Person[];base:Person[];filters:Filters;onChange:ChangeFilter;onSelect:(id:number)=>void;onForm:()=>void;hasSample:boolean
  user:WorkspaceUser;departments:string[];canEdit:boolean
}) {
  const month = filters.chartMonth || filters.month
  const rows = useMemo(()=>people.flatMap(p=>p.assignments.map(a=>({p,a}))),[people])
  const expiring = rows.filter(({a})=>daysLeft(a.end)>=0 && daysLeft(a.end)<=30)
    .sort((x,y)=>x.a.end.localeCompare(y.a.end))
  const chartBase = filters.chartAgency ? base.map(p=>({...p,
    assignments:p.assignments.filter(a=>a.agency===filters.chartAgency)})) : base
  const active = [filters.search&&`검색: ${filters.search}`,filters.company,filters.agency,
    filters.from&&`${displayDate(filters.from)}부터`,filters.to&&`${displayDate(filters.to)}까지`,
    filters.chartMonth&&`${filters.chartMonth} · ${filters.chartAgency}`].filter(Boolean)
  return <><div className="page-heading"><div className="heading-copy"><div className="eyebrow"><i/>WORKFORCE OVERVIEW</div>
    <h1>인력 운영 대시보드</h1><p>기관별 인력 투입 현황과 근무 일정을 한눈에 확인하세요.</p></div>
    <div className="heading-actions"><MonthPicker value={filters.month} onChange={month=>onChange({month,chartMonth:'',chartAgency:''})}/>
      {canEdit&&<button className="primary-btn" onClick={onForm}><Icon name="plus" size={17}/>인력 등록</button>}</div></div>
    <ScopeBar filters={filters} change={onChange} user={user} departments={departments}/>
    {active.length>0 && <div className="active-filters"><Icon name="filter" size={13}/>
      {active.map((s,i)=><span key={i}>{s}</span>)}<button onClick={()=>onChange({...initialFilters,month:filters.month,department:filters.department,business:filters.business})}>모두 해제<Icon name="close" size={11}/></button></div>}
    <Metrics people={people} base={chartBase} month={month} rows={rows} expiring={expiring}/>
    <div className="dashboard-data"><div className="analytics-grid"><AllocationChart people={base} filters={filters} onChange={onChange}/>
      <ExpiryPanel rows={expiring} onSelect={onSelect}/></div>
    <DetailTable key={`${filters.business}-${filters.department}-${filters.search}-${filters.agency}-${filters.month}-${filters.chartMonth}`} rows={rows}
      month={month} filters={filters} onChange={onChange} onSelect={onSelect}/></div>
    <footer className="dashboard-footer"><span><i className="online-dot"/>데이터베이스 연결됨</span>
      <span>{hasSample && '예시 데이터 포함 · '}{displayDate(today)} 기준</span></footer>
  </>
}
