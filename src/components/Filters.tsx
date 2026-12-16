import { useState } from 'react'
import { tabAgencies, Filters, Person, ChangeFilter } from '../types'
import { currentMonth, monthLabel } from '../model'
import { Icon } from './Icon'
import { Modal } from './Modal'
export function FilterModal({people,filters,onChange,onClose}:{people:Person[];filters:Filters;
  onChange:ChangeFilter;onClose:()=>void}) {
  const [f,setF] = useState(filters)
  const [error,setError] = useState('')
  const apply = (e: React.FormEvent) => {
    e.preventDefault()
    if (f.from && f.to && f.from > f.to) {setError('종료일은 시작일 이후로 선택해 주세요.');return}
    onChange({...f,chartMonth:'',chartAgency:''})
    onClose()
  }
  return <Modal title="인력 필터" description="선택한 조건을 인력 목록, 차트, 상세 표에 함께 적용합니다." onClose={onClose}>
    <form onSubmit={apply} className="filter-form">
      <fieldset><legend>투입 기관</legend><div className="filter-chips">
        {['',...tabAgencies[f.business==='research'?'research':'si']].map(a => <button key={a} type="button" className={f.agency === a ? 'selected' : ''}
          aria-pressed={f.agency === a} onClick={()=>setF({...f,agency:a})}>{a || '전체 기관'}</button>)}
      </div></fieldset>
      <label>소속<select value={f.company} onChange={e=>setF({...f,company:e.target.value})}>
        <option value="">전체 소속</option>
        {[...new Set(people.map(p=>p.company).filter(Boolean))].sort().map(t=><option key={t}>{t}</option>)}
      </select></label>
      <fieldset><legend>투입 기간</legend><div className="field-pair">
        <label className="muted small">시작일<input type="date" value={f.from} onChange={e=>setF({...f,from:e.target.value})}/></label>
        <label className="muted small">종료일<input type="date" value={f.to} onChange={e=>setF({...f,to:e.target.value})}/></label>
      </div></fieldset>
      {error && <p role="alert" className="error-msg">{error}</p>}
      <div className="modal-actions"><button type="button" className="outline-btn"
        onClick={()=>setF({...f,company:'',agency:'',from:'',to:''})}>조건 초기화</button>
        <button className="primary-btn" type="submit"><Icon name="check" size={16}/>필터 적용</button></div>
    </form>
  </Modal>
}
export function MonthPicker({value,onChange}:{value:string;onChange:(m:string)=>void}) {
  const [open,setOpen] = useState(false)
  const [year,setYear] = useState(+value.substring(0,4))
  const choose = (m:string) => {onChange(m);setOpen(false)}
  return <><button className="outline-btn month-btn" onClick={()=>{setYear(+value.slice(0,4));setOpen(true)}}>
    <Icon name="calendar" size={16}/><span>{monthLabel(value)}</span><Icon name="down" size={14}/></button>
    {open && <Modal title="조회 기준월" description="확인할 월을 선택하면 투입 현황이 갱신됩니다." onClose={()=>setOpen(false)}>
      <div className="year-select"><button className="icon-btn" aria-label="이전 연도" onClick={()=>setYear(y=>y-1)}>
        <Icon name="chevronLeft"/></button><b>{year}년</b><button className="icon-btn" aria-label="다음 연도"
        onClick={()=>setYear(y=>y+1)}><Icon name="chevronRight"/></button></div>
      <div className="month-grid">{Array.from({length:12},(_,i)=>{
        const m = `${year}-${String(i+1).padStart(2,'0')}`
        return <button key={m} className={m === value ? 'selected' : ''} onClick={()=>choose(m)}>{i+1}월</button>
      })}</div><button className="outline-btn month-current" onClick={()=>choose(currentMonth)}>이번 달로 이동</button>
    </Modal>}</>
}
