import { useState } from 'react'
import { ChangeFilter, Filters, Person } from '../types'
import { agencyClass, totalExperience } from '../model'
import { Icon } from './Icon'
import GradeBadge, { gradeTitle } from './kosa/GradeBadge'
export function AgencyBadge({agency}:{agency:string}) {
  return <span className={`agency-badge ${agencyClass(agency)}`}><i/>{agency}</span>
}
export default function Sidebar({people,filters,onChange,onFilter,onSelect,onHelp,open,onClose,loading}:{
  people:Person[];filters:Filters;onChange:ChangeFilter;onFilter:()=>void;onSelect:(id:number)=>void;
  onHelp:()=>void;open:boolean;onClose:()=>void;loading:boolean
}) {
  const [alpha,setAlpha] = useState(false)
  const list = alpha ? [...people].sort((a,b)=>a.name.localeCompare(b.name,'ko')) : people
  const n = [filters.agency,filters.company,filters.from || filters.to].filter(Boolean).length
  return <>{open && <button aria-label="인력 목록 닫기" className="sidebar-backdrop" onClick={onClose}/>}
    <aside className={`directory ${open ? 'mobile-open' : ''}`} aria-label="인력 목록">
      <div className="directory-top"><div className="directory-heading"><div className="section-title">
        <Icon name="users" size={19}/><h2>인력 목록</h2><span className="counter">{people.length}</span></div>
        <button aria-label="인력 목록 닫기" className="mobile-only icon-btn" onClick={onClose}><Icon name="close"/></button>
      </div><div className="search-field"><Icon name="search" size={16}/>
        <input aria-label="이름 또는 사번 검색" placeholder="이름 또는 사번 검색" value={filters.search}
          onChange={e=>onChange({search:e.target.value})}/>
        {filters.search && <button aria-label="검색어 지우기" onClick={()=>onChange({search:''})}><Icon name="close" size={13}/></button>}
      </div><button className={`filter-trigger ${n ? 'is-filtered':''}`} onClick={onFilter}>
        <span><Icon name="sliders" size={15}/>상세 필터{n > 0 && ` · ${n}`}</span><Icon name="down" size={13}/></button></div>
      <div className="directory-list-header"><span className="micro-label">PERSONNEL DIRECTORY</span>
        <button onClick={()=>setAlpha(!alpha)} aria-label="인력 목록 순서 변경">{alpha ? '이름순' : '등록순'}<Icon name="sort" size={11}/></button></div>
      <div className="people-list">
        {list.map((p,i)=><button className="person-item" key={p.id} onClick={()=>onSelect(p.id)}
          title={p.restricted?`${p.name} · ${p.department} · 조회 전용`:`${p.name} · ${p.employeeId} · ${p.company} · ${p.department} · ${p.position} · 경력 ${totalExperience(p)}${p.kosa?.grade?` · ${gradeTitle(p)}`:''}`}>
          <span className={`avatar avatar-${i%6}`}>{p.name.slice(0,1)}</span>
          <span className="person-copy"><span className="person-firstline"><span className="person-name"><b>{p.name}</b>
            <GradeBadge grade={p.kosa?.grade} title={gradeTitle(p)} small/></span>
            {p.assignments[0] && <AgencyBadge agency={p.assignments[0].agency}/>}</span>
            <span className="person-sub">{p.department} {p.position&&<><span>·</span> {p.position}</>}</span>
            <span className="person-meta">{p.restricted?<><Icon name="lock" size={10}/>투입 현황 조회 전용</>:<>{p.employeeId}<i/>{p.hasOverAllocation?<span className="amber">투입률 검토 필요</span>:`경력 ${totalExperience(p)}`}</>}</span></span>
        </button>)}
        {!list.length && <p className="directory-empty">{loading ? '인력 정보를 불러오는 중…' : '조건에 맞는 인력이 없습니다.'}</p>}
      </div>
      <div className="directory-bottom"><button onClick={onHelp} className="help-card"><span className="help-icon">
        <Icon name="book" size={17}/></span><span><b>워크스페이스 가이드</b><small>인력 관리 사용 안내</small></span>
        <Icon name="chevronRight" size={14}/></button><div className="workspace-version"><i className="online-dot"/>WorkBase Workspace <span>v1.0</span></div>
      </div>
    </aside></>
}
