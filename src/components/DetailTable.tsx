import { useState } from 'react'
import { tabAgencies, AssignmentRow, ChangeFilter, Filters } from '../types'
import { displayDate, daysLeft, mmAt, today } from '../model'
import { Icon } from './Icon'
import { AgencyBadge } from './Sidebar'
import GradeBadge, { gradeTitle } from './kosa/GradeBadge'
const perPage = 5
export default function DetailTable({rows,month,filters,onChange,onSelect}:{rows:AssignmentRow[];
  month:string;filters:Filters;onChange:ChangeFilter;onSelect:(id:number)=>void}) {
  const [page,setPage] = useState(1)
  const [sort,setSort] = useState({key:'',asc:true})
  const sorted = [...rows].sort((x,y)=>{
    const val = (v:AssignmentRow) => sort.key === 'agency' ? v.a.agency : sort.key === 'start' ? v.a.start
      : sort.key === 'end' ? v.a.end : sort.key === 'name' ? v.p.name : ''
    return val(x).localeCompare(val(y),'ko') * (sort.asc ? 1 : -1)
  })
  const pages = Math.max(1,Math.ceil(rows.length/perPage))
  const current = Math.min(page,pages)
  const changeSort = (key:string) => {setSort({key,asc:sort.key === key ? !sort.asc : true});setPage(1)}
  const sortBtn = (key:string,label:string) => <button className={`th-btn ${sort.key===key?'sorted':''}`}
    onClick={()=>changeSort(key)} title={`${label} ${sort.key===key&&sort.asc ? '내림':'오름'}차순 정렬`}>
    {label}<Icon name="sort" size={11}/></button>
  const pageNums = Array.from({length:Math.min(pages,5)},(_,i)=>Math.min(Math.max(1,current-2),Math.max(1,pages-4))+i)
  const exportCSV = () => {
    const cell = (v:string|number) => `"${String(v).replace(/^[=+@-]/,"'$&").replace(/"/g,'""')}"`
    const csv = [['이름','사번','소속','부서','직책','KOSA 등급','기관','과제명','시작일','종료일','기준월','M/M','투입률(%)'],
      ...sorted.map(({p,a})=>[p.name,p.employeeId,p.company,p.department,p.position,p.kosa?.grade??'',a.agency,a.project,a.start,a.end,month,mmAt(a,month),+(mmAt(a,month)*100).toFixed(4)])]
    const url = URL.createObjectURL(new Blob(['\ufeff'+csv.map(r=>r.map(cell).join(',')).join('\r\n')],
      {type:'text/csv;charset=utf-8;'}))
    const link = document.createElement('a');link.href=url;link.download=`인력투입현황_${month}.csv`;link.click()
    window.setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  return <section className="panel data-panel"><div className="table-head"><div className="section-title">
    <Icon name="table" size={18}/><h2>인력 투입 상세</h2><span className="counter">{rows.length}건</span></div>
    <div className="table-tools"><div className="select-wrap"><select aria-label="상세 표 기관 필터" value={filters.agency}
      onChange={e=>{onChange({agency:e.target.value,chartMonth:'',chartAgency:''});setPage(1)}}>
      <option value="">전체 기관</option>{tabAgencies[filters.business==='research'?'research':'si'].map(a=><option key={a}>{a}</option>)}</select><Icon name="down" size={12}/></div>
      <button className="outline-btn export-btn" onClick={exportCSV} disabled={!rows.length}><Icon name="download" size={14}/><span>내보내기</span></button></div></div>
    <div className="table-scroll"><table><thead><tr><th>{sortBtn('name','인력 정보')}</th><th>부서 / 직책</th>
      <th>{sortBtn('agency','투입 기관')}</th><th>{sortBtn('start','투입 기간')}</th><th>월 M/M</th><th>{sortBtn('end','상태')}</th><th/></tr></thead>
      <tbody>{sorted.slice((current-1)*perPage,current*perPage).map(({p,a},i)=>{
        const status = a.start > today ? '투입 예정' : daysLeft(a.end) < 0 ? '종료' : daysLeft(a.end) <= 30 ? '종료 임박' : '투입 중'
        return <tr key={`${p.id}-${i}`} onClick={()=>onSelect(p.id)}><td><button className="table-person" onClick={e=>{
          e.stopPropagation();onSelect(p.id)}}><b>{p.name}<GradeBadge grade={p.kosa?.grade} title={gradeTitle(p)} small/></b><small>{p.restricted?'조회 전용':p.employeeId}</small></button></td>
          <td><span className="td-main">{p.department}</span><small>{p.position}</small></td><td><AgencyBadge agency={a.agency}/></td>
          <td className="period-cell">{displayDate(a.start)} <span>–</span> {displayDate(a.end)}</td>
          <td className="mm-cell">{mmAt(a,month).toFixed(2)}<small>{+(mmAt(a,month)*100).toFixed(4)}%</small></td><td><span className={`row-status ${status==='종료 임박'?'soon':status==='투입 중'?'running':'neutral'}`}>
            <i/>{status}</span></td><td className="row-chevron"><Icon name="chevronRight" size={13}/></td></tr>
      })}</tbody></table>
      {!rows.length && <div className="table-empty"><Icon name="search" size={25}/>
        <b>조건에 맞는 투입 정보가 없습니다.</b><span>조회 기준월이나 필터 조건을 변경해 보세요.</span></div>}
    </div><div className="table-footer"><span>전체 <b>{rows.length}</b>건 중 <b>{rows.length ? (current-1)*perPage+1 : 0}–{Math.min(current*perPage,rows.length)}</b>건</span>
      <div className="pagination"><button disabled={current===1} onClick={()=>setPage(current-1)} aria-label="이전 페이지"><Icon name="chevronLeft" size={13}/></button>
        {pageNums.map(n=><button key={n} aria-current={n===current?'page':undefined} onClick={()=>setPage(n)}>{n}</button>)}
        <button disabled={current===pages} onClick={()=>setPage(current+1)} aria-label="다음 페이지"><Icon name="chevronRight" size={13}/></button></div>
    </div></section>
}
