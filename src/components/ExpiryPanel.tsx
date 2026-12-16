import { useState } from 'react'
import { AssignmentRow } from '../types'
import { daysLeft, displayDate } from '../model'
import { Icon } from './Icon'
import { AgencyBadge } from './Sidebar'
import { Modal } from './Modal'
export default function ExpiryPanel({rows,onSelect}:{rows:AssignmentRow[];onSelect:(id:number)=>void}) {
  const [all,setAll] = useState(false)
  const line = ({p,a}:AssignmentRow,i:number) => {
    const d = daysLeft(a.end)
    const tone = d <= 7 ? 'red' : d <= 15 ? 'orange' : 'gold'
    return <button key={`${p.id}-${i}`} className={`expiry-item ${tone}`} onClick={()=>{setAll(false);onSelect(p.id)}}
      title={`${p.name} · ${a.project} · ${displayDate(a.end)} 종료 · ${d}일 남음`}>
      <span className="expiry-name"><b>{p.name}</b><AgencyBadge agency={a.agency}/><span className="d-day">D-{d || 'DAY'}</span></span>
      <span className="expiry-sub"><span>{a.project}</span><span>{a.end.slice(5).replace('-','.')} 종료</span></span>
      <span className="expiry-track"><i style={{width:`${Math.max(7,(31-d)/31*100)}%`}}/></span>
      <span className="expiry-tooltip" role="tooltip">{displayDate(a.end)} 종료 · {d}일 남음</span>
    </button>
  }
  return <section className="panel expiry-panel"><div className="panel-head"><div className="section-title">
    <span className="amber"><Icon name="alert" size={18}/></span><h2>종료 임박 인력</h2><span className="warning-counter">{rows.length}</span>
    </div><button className="text-button" onClick={()=>setAll(true)}>전체 보기<Icon name="chevronRight" size={12}/></button></div>
    <p className="panel-description">30일 이내 투입이 종료되는 인력입니다.</p>
    <div className="expiry-list">{rows.slice(0,3).map(line)}{!rows.length&&<div className="small-empty">
      <Icon name="check"/><p>종료가 임박한 투입 건이 없습니다.</p></div>}</div>
    {all && <Modal title="종료 임박 인력" description="조회 조건에 해당하는 투입 건을 종료일이 가까운 순서로 표시합니다."
      onClose={()=>setAll(false)}><div className="expiry-modal-list">{rows.map(line)}
      {!rows.length&&<p className="muted">30일 이내 종료 예정인 투입 건이 없습니다.</p>}</div></Modal>}
  </section>
}
