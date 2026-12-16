import { ChangeFilter, Filters, ProjectTab, WorkspaceUser } from '../types'
import { Icon } from './Icon'
export default function ScopeBar({filters,change,user,departments}:{filters:Filters;change:ChangeFilter;
  user:WorkspaceUser;departments:string[]}) {
  const readOnly=user.role!=='admin'&&user.department!==filters.department
  function choose(business:ProjectTab) { change({business,agency:'',chartMonth:'',chartAgency:''}) }
  return <section className="scope-bar" aria-label="사업 및 부서 선택">
    <div className="scope-projects" role="group" aria-label="사업 선택">
      <button aria-pressed={filters.business!=='research'} onClick={()=>choose('si')}>
        <Icon name="briefcase" size={16}/>SI 사업</button>
      <button aria-pressed={filters.business==='research'} onClick={()=>choose('research')}>
        <Icon name="flask" size={16}/>연구과제</button></div>
    <div className="scope-department">{readOnly&&<span className="readonly-label"><Icon name="lock" size={11}/>타 부서 조회 전용</span>}
      <Icon name="building" size={15}/><select aria-label="조회 부서 선택" value={filters.department}
        onChange={e=>change({department:e.target.value,company:'',search:'',chartMonth:'',chartAgency:''})}>
        {user.role==='admin'&&<option value="">전체 부서</option>}
        {[...new Set([...departments,user.department,filters.department].filter(Boolean))].sort().map(d=><option key={d} value={d}>
          {d}{user.role!=='admin'&&d===user.department?' (내 부서)':''}</option>)}
      </select><Icon name="down" size={12}/></div>
  </section>
}
