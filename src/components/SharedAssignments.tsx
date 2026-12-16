import { Person } from '../types'
import { displayDate, mmAt, monthMatch, monthLabel } from '../model'
import { Modal } from './Modal'
import { Icon } from './Icon'
import { AgencyBadge } from './Sidebar'
export default function SharedAssignments({person,onClose,month}:{person:Person;onClose:()=>void;month:string}) {
  const rows=person.assignments.filter(a=>monthMatch(a,month))
  return <Modal title={`${person.name} · 투입 현황`} description={`${person.department} · ${monthLabel(month)} · 조회 전용`} onClose={onClose}>
    <p className="readonly-explain"><Icon name="lock" size={15}/>타 부서의 사번과 개인 경력은 공개되지 않습니다.</p>
    <div className="shared-assignments">{rows.map((a,i)=><article key={i}>
      <AgencyBadge agency={a.agency}/><h3>{a.project}</h3><p>{displayDate(a.start)} — {displayDate(a.end)}</p>
      <div>월 투입률 <b>{+(mmAt(a,month)*100).toFixed(4)}%</b><small>{mmAt(a,month).toFixed(2)} M/M</small></div>
    </article>)}{!rows.length&&<p className="muted">이 달에는 등록된 투입이 없습니다.</p>}</div>
  </Modal>
}
