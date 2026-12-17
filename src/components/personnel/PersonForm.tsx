import { useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import type { Category, Person } from '../../types'
import { totalExperience } from '../../model'
import { Icon } from '../Icon'
import CareerFields from './CareerFields'
import AssignmentFields from './AssignmentFields'
import Field from './Field'
import { basicFields, blank, Errors, Tab, validate } from './formModel'
import { monthlyAllocations } from './allocationMath'
import GradeBadge, { monthsText } from '../kosa/GradeBadge'
import './personForm.css'
const tabs: {key:Tab;title:string;icon:string}[] = [
  {key:'basic',title:'기본정보',icon:'user'},
  {key:'careers',title:'경력 이력',icon:'briefcase'},
  {key:'assignments',title:'기관별 투입',icon:'layers'},
  {key:'certificate',title:'경력증명서',icon:'file'},
]
export default function PersonForm({person,onSave,onCancel,onKosa,lockedDepartment,initialCategory,defaultDepartment}:{
  person:Person|null;onSave:(p:Person)=>Promise<void>;onCancel:()=>void;onKosa?:()=>void;
  lockedDepartment?:string;initialCategory?:Category;defaultDepartment?:string
}) {
  const [draft,setDraft]=useState<Person>(()=>{
    const initial=structuredClone(person??blank)
    initial.department=lockedDepartment??(person?initial.department:defaultDepartment??'')
    return initial
  })
  const [tab,setTab]=useState<Tab>('basic')
  const [attempted,setAttempted]=useState(false)
  const [saving,setSaving]=useState(false)
  const [error,setError]=useState('')
  const formRef=useRef<HTMLFormElement>(null)
  const monthly=useMemo(()=>monthlyAllocations(draft.assignments),[draft.assignments])
  const legacyOverLimit=useMemo(()=>!!person && monthlyAllocations(person.assignments).some(m=>m.excessRate!=='0'),[person])
  const hasOverLimit=monthly.some(m=>m.excessRate!=='0')
  const errors:Errors=attempted?validate(draft,monthly):{}
  async function submit(e:FormEvent) {
    e.preventDefault()
    if(saving)return
    setAttempted(true);setError('')
    const invalid=Object.keys(validate(draft,monthly))
    if(invalid.length){
      setTab(invalid[0].split('.')[0] as Tab)
      setTimeout(()=>{
        const target=formRef.current?.querySelector<HTMLElement>('[aria-invalid=true]') ?? formRef.current?.querySelector<HTMLElement>('[data-allocation-error]')
        const details=target?.closest('details')
        if(details) details.open=true
        target?.focus()
      },0)
      return
    }
    setSaving(true)
    try{await onSave(draft)}catch(e){
      const msg=e instanceof Error?e.message:'인력 정보를 저장하지 못했습니다.'
      setError(msg)
      if(msg.includes('사번'))setTab('basic')
      else if(msg.includes('투입률')||msg.includes('M/M'))setTab('assignments')
      setSaving(false)
    }
  }
  const next=tabs[tabs.findIndex(t=>t.key===tab)+1]
  return <div className="pf-view"><div className="page-heading"><div className="heading-copy">
    <div className="eyebrow"><i/>PERSONNEL MANAGEMENT</div><h1>{person?'인력 정보 수정':'새 인력 등록'}</h1>
    <p>인력의 기본정보와 경력, 기관별 투입 내역을 관리하세요.</p></div>
    <button type="button" className="outline-btn" onClick={onCancel}><Icon name="arrowLeft" size={15}/>대시보드로</button></div>
    <form className="pf-root" ref={formRef} onSubmit={submit} noValidate>
      <div className="pf-tabs" aria-label="입력 항목">{tabs.map(t=><button type="button" key={t.key}
        className={`pf-tab ${tab===t.key?'is-active':''}`} aria-pressed={t.key===tab} onClick={()=>setTab(t.key)}>
        <Icon name={t.icon} size={15}/>{t.title}
        {(t.key==='careers' || t.key==='assignments') && <small>{draft[t.key].length}</small>}</button>)}</div>
      <div className="pf-content">
        {legacyOverLimit&&hasOverLimit&&<div className="pf-cap-warning pf-legacy-warning"><Icon name="alert" size={16}/>
          <div><strong>기존 투입 내역에 검토가 필요한 월이 있습니다.</strong>
            <p>기존 기록은 자동으로 변경하지 않습니다. 저장 전에 월별 투입률을 확인해 주세요.</p></div>
          {tab!=='assignments'&&<button type="button" className="outline-btn" onClick={()=>setTab('assignments')}>초과 월 확인</button>}
        </div>}
        {tab==='basic'&&<section className="pf-panel"><div className="pf-section-heading"><div><h3>기본정보</h3>
          <p>동명이인은 사번으로 구분합니다. 필수 항목을 모두 입력해 주세요.</p></div>
          <span className="pf-required-note">* 필수 입력</span></div>
          <div className="pf-grid">{basicFields.map(([key,title,placeholder])=>key==='department' && lockedDepartment!==undefined ? <label key={key} className="pf-field">
            <span className="pf-label">부서</span><input className="pf-input" value={lockedDepartment} readOnly/>
            <small className="pf-locked-note">로그인한 계정의 소속 부서입니다.</small></label> : <Field key={key} label={title}
            value={draft[key]} required hint={placeholder} error={errors[`basic.${key}`]}
            onChange={v=>{setDraft({...draft,[key]:v});setError('')}}/>)}</div></section>}
        {tab==='careers'&&<CareerFields rows={draft.careers} errors={errors}
          onChange={careers=>setDraft({...draft,careers})}/>}
        {tab==='assignments'&&<AssignmentFields rows={draft.assignments} errors={errors} monthly={monthly} initialCategory={initialCategory}
          onChange={assignments=>setDraft({...draft,assignments})}/>}
        {tab==='certificate'&&<section className="pf-panel"><div className="pf-section-heading"><div>
          <h3>KOSA 경력증명서</h3><p>스캔한 경력증명서 PDF를 인식해 경력 이력과 기술등급에 반영합니다.</p></div></div>
          {draft.kosa&&<div className="pf-kosa"><GradeBadge grade={draft.kosa.grade}/>
            <span>확인된 근무경력 <b>{monthsText(draft.kosa.workMonths)}</b></span><span>기술경력 <b>{draft.kosa.tech.length}건</b></span>
            <span>발급 <b>{draft.kosa.issuedOn||'-'}</b></span><span>반영 <b>{draft.kosa.recognizedAt?.slice(0,10)||'-'}</b></span></div>}
          <div className="pf-upload"><span className="pf-upload-icon"><Icon name="file" size={30}/></span>
            <b>경력증명서 자동 인식</b>
            <p>{person?'KOSA 인식 화면에서 PDF를 올리고, 인식 결과를 원본과 대조한 뒤 이 인력에 반영합니다.'
              :'KOSA 인식 화면에서 증명서를 인식하면 새 인력으로 바로 등록할 수 있습니다.'}</p>
            <button className="outline-btn" type="button" onClick={onKosa} disabled={!onKosa}><Icon name="upload" size={15}/>KOSA 인식 화면으로 이동</button>
          </div><div className="pf-certificate"><span>처리 상태</span><ol className="pf-steps">
            {['업로드 대기','처리 중','인식 완료'].map(s=><li key={s}
              className={s===draft.certificateStatus?'is-current':''}>{s}</li>)}
          </ol></div><p className="pf-hint">인식 화면으로 이동하면 이 화면에서 저장하지 않은 변경은 사라집니다. 증명서 원본 PDF는 저장하지 않습니다.</p></section>}
        {error&&<div role="alert" className="pf-errors"><Icon name="alert" size={16}/>{error}</div>}
      </div><footer className="pf-form-foot"><span><Icon name="shield" size={14}/>저장 후 대시보드에 반영됩니다.</span>
        <div><button type="button" className="outline-btn" disabled={saving} onClick={onCancel}>취소</button>
          {next&&<button type="button" className="outline-btn" onClick={()=>setTab(next.key)}>다음<Icon name="chevronRight" size={13}/></button>}
          <button className="primary-btn" type="submit" disabled={saving}><Icon name="check" size={15}/>
            {saving?'저장 중…':person?'수정 저장':'인력 저장'}</button></div></footer>
    </form><div className="pf-summary"><span><Icon name="user" size={16}/><b>{draft.name||'신규 인력'}</b></span>
      <span>총 경력 <b>{totalExperience(draft)}</b></span><span>경력 이력 <b>{draft.careers.length}건</b></span>
      <span>기관별 투입 <b>{draft.assignments.length}건</b></span></div></div>
}
