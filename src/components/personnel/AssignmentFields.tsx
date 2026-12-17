import { agencies, Agency, Assignment, categories, Category } from '../../types'
import { Icon } from '../Icon'
import Field from './Field'
import { Errors, newAssignment } from './formModel'
import { allocationMonths, mmToRate, rateToMM, span, validMM } from './allocationMath'
import AllocationSummary from './AllocationSummary'
import type { MonthlyAllocation } from './allocationMath'
import { monthLabel } from './months'

const number = (s: string) => s === '' ? NaN : Number(s)

function AmountFields({prefix, value, fallback, onChange, error}: {
  prefix: string; value?: number; fallback?: number; onChange: (v: number | undefined) => void; error?: string
}) {
  const required = fallback === undefined
  return <div className="pf-amount-fields">
    <Field label={`${prefix} 투입률 (%)`} type="number" min={0} max={100} step={0.01} required={required}
      value={value === undefined ? '' : mmToRate(value)} hint={validMM(fallback) ? String(mmToRate(fallback)) : ''}
      error={error} onChange={s => onChange(s === '' ? undefined : rateToMM(number(s)))}/>
    <Field label={`${prefix} 투입량 (M/M)`} type="number" min={0} max={1} step={0.0001} required={required}
      value={value ?? ''} hint={validMM(fallback) ? String(fallback) : ''}
      error={error} onChange={s => onChange(s === '' ? undefined : number(s))}/>
  </div>
}

export default function AssignmentFields({rows,onChange,errors,monthly,initialCategory}:{
  rows:Assignment[];onChange:(v:Assignment[])=>void;errors:Errors;monthly:MonthlyAllocation[];initialCategory?:Category
}) {
  const edit = (i:number,patch:Partial<Assignment>) => {
    const a = {...rows[i],...patch}
    if(patch.start!==undefined || patch.end!==undefined) {
      const count=span(a.start,a.end)
      if(count>0 && count<=1200) {
        a.monthCount=count
        a.overrides=Object.fromEntries(Object.entries(a.overrides??{}).filter(([m])=>
          m>=a.start.slice(0,7) && m<=a.end.slice(0,7)))
      }
    }
    onChange(rows.map((v,j)=>i===j?a:v))
  }
  return <div className="pf-panel"><div className="pf-section-heading"><div><h3>기관별 투입</h3>
    <p>투입률과 M/M 중 하나를 입력하면 나머지가 자동으로 계산됩니다. 100%는 1 M/M입니다.</p></div>
    <button type="button" className="outline-btn" onClick={()=>onChange([...rows,newAssignment(initialCategory)])}>
      <Icon name="plus" size={14}/>투입 추가</button></div>
    <AllocationSummary months={monthly}/>
    {!rows.length&&<div className="pf-empty"><Icon name="layers" size={26}/><b>등록된 투입 정보가 없습니다.</b>
      <span>‘투입 추가’에서 분야·기관별 투입 기간과 M/M을 입력하세요.</span></div>}
    {rows.map((a,i)=>{
      const err=(k:string)=>errors[`assignments.${i}.${k}`]
      const months=allocationMonths(a)
      return <section className="pf-card" key={i} aria-label={`투입 ${i+1}`}>
        <div className="pf-card-head"><b>투입 {String(i+1).padStart(2,'0')}</b><span className="pf-badge">{a.category} · {a.agency}</span>
          <button type="button" className="pf-icon-btn" aria-label={`${i+1}번째 투입 제외`}
            onClick={()=>onChange(rows.filter((_,j)=>i!==j))}><Icon name="trash" size={14}/></button></div>
        <div className="pf-grid"><label className="pf-field"><span className="pf-label">분야 <em>*</em></span>
          <select className="pf-input" value={a.category} onChange={e=>edit(i,{category:e.target.value as Category})}>
            {categories.map(v=><option key={v}>{v}</option>)}</select></label>
          <label className="pf-field"><span className="pf-label">기관 <em>*</em></span>
            <select className="pf-input" value={a.agency} onChange={e=>edit(i,{agency:e.target.value as Agency})}>
              {agencies.map(v=><option key={v}>{v}</option>)}</select></label></div>
        <div className="pf-grid"><Field label="과제명" value={a.project} required hint="투입 과제명" error={err('project')}
          onChange={project=>edit(i,{project})}/>
          <Field label="계약 월수" type="number" min={1} max={1200} step={1}
            value={a.monthCount} required error={err('monthCount')} onChange={s=>edit(i,{monthCount:number(s)})}/></div>
        <div className="pf-grid"><Field label="투입 시작일" type="date" value={a.start} required error={err('start')}
          onChange={start=>edit(i,{start})}/>
          <Field label="투입 종료일" type="date" value={a.end} required min={a.start} error={err('end')}
            onChange={end=>edit(i,{end})}/></div>
        <AmountFields prefix="기본 월" value={a.monthlyMM} error={err('monthlyMM') ?? (!validMM(a.monthlyMM) && Number.isFinite(a.monthlyMM) ? '0~100% 또는 0~1 M/M을 입력해 주세요.' : undefined)}
          onChange={monthlyMM=>edit(i,{monthlyMM:monthlyMM??NaN})}/>
        <p className="pf-hint">계약 월수와 별도로, 시작월부터 종료월까지 각 월에 투입량이 반영됩니다.</p>
        {months.length>0&&<details className="pf-overrides"><summary>월별 투입률 조정 <span>{months.length}개월 · {Object.keys(a.overrides??{}).length}개월 조정</span></summary>
          <p className="pf-hint">비워 두면 기본값이 적용됩니다. 입력한 월은 조정값을 우선 적용합니다.</p>
          <div className="pf-overrides-grid">{months.map(m=>{
            const value=a.overrides?.[m]
            const update=(mm: number|undefined)=>{
              const overrides={...a.overrides}
              if(mm===undefined) delete overrides[m]
              else overrides[m]=mm
              edit(i,{overrides})
            }
            return <div key={m} className="pf-override-row"><div className="pf-override-title"><b>{monthLabel(m)}</b>
              {value!==undefined ? <button type="button" className="text-button" aria-label={`${monthLabel(m)} 기본 투입량 적용`}
                onClick={()=>update(undefined)}>기본값 사용</button> : <span>기본값 적용 중</span>}</div>
              <AmountFields prefix={monthLabel(m)} value={value} fallback={a.monthlyMM}
                error={err(m) ?? (value!==undefined && !validMM(value) ? '0~100% 또는 0~1 M/M을 입력해 주세요.' : undefined)} onChange={update}/>
            </div>
          })}</div></details>}
      </section>
    })}</div>
}
