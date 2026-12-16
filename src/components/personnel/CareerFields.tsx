import { Career } from '../../types'
import { Icon } from '../Icon'
import { Errors, newCareer } from './formModel'
import Field from './Field'
export default function CareerFields({rows,onChange,errors}:{rows:Career[];onChange:(v:Career[])=>void;errors:Errors}) {
  const edit=(i:number,v:Partial<Career>)=>onChange(rows.map((c,j)=>i===j?{...c,...v}:c))
  return <div className="pf-panel"><div className="pf-section-heading"><div><h3>경력 이력</h3>
    <p>근무처와 담당 역할을 기록하세요. 겹치는 기간은 총경력에 한 번만 반영합니다.</p></div>
    <button type="button" className="outline-btn" onClick={()=>onChange([...rows,newCareer()])}>
      <Icon name="plus" size={14}/>경력 추가</button></div>
    {rows.length===0 && <div className="pf-empty"><Icon name="briefcase" size={26}/>
      <b>등록된 경력이 없습니다.</b><span>‘경력 추가’를 눌러 첫 번째 근무 이력을 입력하세요.</span></div>}
    {rows.map((c,i)=>{
      const err=(k:string)=>errors[`careers.${i}.${k}`]
      return <section className="pf-card" key={i} aria-label={`경력 ${i+1}`}>
        <div className="pf-card-head"><b>경력 {String(i+1).padStart(2,'0')}</b>
          <span className="pf-badge">{c.source} · {c.verified ? '확인됨':'미확인'}</span>
          <button type="button" className="pf-icon-btn" aria-label={`${i+1}번째 경력 제외`}
            onClick={()=>onChange(rows.filter((_,j)=>i!==j))}><Icon name="trash" size={14}/></button></div>
        <div className="pf-grid"><Field label="근무처 / 프로젝트" value={c.workplace} required error={err('workplace')}
          hint="회사 또는 프로젝트명" onChange={workplace=>edit(i,{workplace})}/>
          <Field label="담당 역할" value={c.role} required error={err('role')} hint="예: 데이터 모델링"
            onChange={role=>edit(i,{role})}/></div>
        <div className="pf-grid"><Field label="근무 시작일" type="date" value={c.start} required error={err('start')}
          onChange={start=>edit(i,{start})}/>
          <Field label="근무 종료일" type="date" value={c.end} required={!c.ongoing} disabled={c.ongoing}
            min={c.start} error={err('end')} onChange={end=>edit(i,{end})}/></div>
        <label className="pf-check"><input type="checkbox" checked={c.ongoing}
          onChange={e=>edit(i,{ongoing:e.target.checked,end:e.target.checked?'':c.end})}/>현재 재직 중</label>
      </section>
    })}</div>
}
