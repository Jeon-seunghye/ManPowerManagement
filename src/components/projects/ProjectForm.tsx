import { useId, useMemo, useRef, useState } from 'react'
import type { FormEvent, KeyboardEvent } from 'react'
import { agencies, categories, type Agency, type Assignment, type Category, type Person } from '../../types'
import { api } from '../../lib/api'
import { sameName, suggestPeople } from '../../lib/nameSearch'
import { displayDate } from '../../model'
import { Icon } from '../Icon'
import { AgencyBadge } from '../Sidebar'
import Field from '../personnel/Field'
import { mmToRate, monthlyAllocations, rateToMM, span, validMM } from '../personnel/allocationMath'
import { isValidDate, monthLabel } from '../personnel/months'
import GradeBadge, { gradeTitle } from '../kosa/GradeBadge'
import '../personnel/personForm.css'
import './projectForm.css'

interface Member { key: number; query: string; personId: number | null; mm?: number }
export interface SavedProject { category: Category; agency: Agency; project: string; start: string; end: string }
const number = (s: string) => s === '' ? undefined : Number(s)
const trim = (n: number) => +n.toFixed(4)

/** Name box that recommends registered people as the name is typed. */
function NamePicker({member, people, taken, error, label, onType, onPick}: {
  member: Member; people: Person[]; taken: Set<number>; error?: string; label: string
  onType: (text: string) => void; onPick: (p: Person) => void
}) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const id = useId()
  const options = useMemo(() => suggestPeople(people, member.query), [people, member.query])
  const usable = (p: Person) => !p.restricted && !taken.has(p.id)
  const same = options.filter(p => sameName(p.name, member.query))
  const pick = (p?: Person) => { if (p && usable(p)) { onPick(p); setOpen(false) } }
  const keyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.nativeEvent.isComposing) return   // the Korean syllable is still being composed
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive(i => Math.min(i + 1, options.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(i => Math.max(i - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); if (open) pick(options[active]) }
    else if (e.key === 'Escape') setOpen(false)
  }
  const blur = () => {
    setOpen(false)
    const candidates = same.filter(usable)   // typed a full name that only one person has
    if (member.personId === null && candidates.length === 1) onPick(candidates[0])
  }
  const showList = open && member.personId === null && member.query.trim() !== ''
  return <div className="prj-picker">
    <input className="pf-input" role="combobox" aria-label={label} aria-expanded={showList} aria-controls={`${id}-list`}
      aria-autocomplete="list" aria-activedescendant={showList && options[active] ? `${id}-${options[active].id}` : undefined}
      aria-invalid={!!error} autoComplete="off" maxLength={200} placeholder="이름 입력 → 추천에서 선택" value={member.query}
      onChange={e => { onType(e.target.value); setOpen(true); setActive(0) }} onFocus={() => setOpen(true)}
      onBlur={blur} onKeyDown={keyDown}/>
    {member.personId !== null && <Icon name="check" size={14} className="prj-picked"/>}
    {showList && <div className="prj-suggest" id={`${id}-list`} role="listbox" aria-label="추천 인력">
      {same.length > 1 && <p className="prj-suggest-note"><Icon name="info" size={12}/>같은 이름 {same.length}명 · 사번과 부서로 구분해 선택하세요.</p>}
      {options.map((p, i) => {
        const off = !usable(p)
        return <button type="button" role="option" key={p.id} id={`${id}-${p.id}`} aria-selected={i === active} disabled={off}
          className={`prj-option${i === active ? ' is-active' : ''}`} onMouseDown={e => e.preventDefault()}
          onMouseEnter={() => setActive(i)} onClick={() => pick(p)}>
          <span className="prj-option-main"><b>{p.name}</b>{!p.restricted && <small>{p.employeeId}</small>}
            <GradeBadge grade={p.kosa?.grade} title={gradeTitle(p)} small/>
            {sameName(p.name, member.query) && <em>이름 일치</em>}</span>
          <span className="prj-option-sub">{p.restricted ? `${p.department} · 타 부서 인력은 선택할 수 없습니다`
            : taken.has(p.id) ? '이미 이 사업에 추가했습니다' : `${p.company} · ${p.department} / ${p.position}`}</span>
        </button>
      })}
      {!options.length && <p className="prj-suggest-empty">등록된 인력 중 일치하는 이름이 없습니다.<br/>먼저 ‘인력 등록’에서 인력을 등록해 주세요.</p>}
    </div>}
  </div>
}

export default function ProjectForm({people, initialCategory, onSaved, onCancel}: {
  people: Person[]; initialCategory?: Category
  onSaved: (saved: Person[], project: SavedProject) => void; onCancel: () => void
}) {
  const keys = useRef(1)
  const formRef = useRef<HTMLFormElement>(null)
  const listId = useId()
  const [category, setCategory] = useState<Category>(initialCategory ?? 'SI')
  const [agency, setAgency] = useState<Agency>('서울시')
  const [project, setProject] = useState('')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [members, setMembers] = useState<Member[]>([{key: 0, query: '', personId: null}])
  const [attempted, setAttempted] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const byId = useMemo(() => new Map(people.map(p => [p.id, p])), [people])
  const name = project.trim()
  const months = span(start, end)
  const periodOk = months > 0 && months <= 1200
  const registered = useMemo(() => {
    const groups = new Map<string, SavedProject & {ids: Set<number>; mm: number}>()
    for (const p of people) for (const a of p.assignments) {
      const key = `${a.category}\n${a.agency}\n${a.project}`
      const g = groups.get(key) ?? {category: a.category, agency: a.agency, project: a.project, start: a.start, end: a.end, ids: new Set<number>(), mm: 0}
      if (a.start < g.start) g.start = a.start
      if (a.end > g.end) g.end = a.end
      g.ids.add(p.id); g.mm += a.monthlyMM
      groups.set(key, g)
    }
    return [...groups.values()].sort((a, b) => b.start.localeCompare(a.start) || a.project.localeCompare(b.project, 'ko'))
  }, [people])

  const empty = (m: Member) => !m.query.trim() && m.mm === undefined
  /** What is wrong with a row. Missing values are reported only once saving was tried. */
  const check = (m: Member, strict: boolean) => {
    const person = m.personId === null ? undefined : byId.get(m.personId)
    let nameError: string | undefined, mmError: string | undefined, note = ''
    const mmOk = m.mm !== undefined && validMM(m.mm) && m.mm > 0
    if (strict && !empty(m)) {
      if (!person) nameError = m.query.trim() ? '추천 목록에서 등록된 인력을 선택해 주세요.' : '투입할 인력의 이름을 입력해 주세요.'
      if (m.mm === undefined) mmError = 'M/M을 입력해 주세요.'
    }
    if (m.mm !== undefined && !mmOk) mmError = '0보다 크고 100% (1 M/M) 이하로 입력해 주세요.'
    if (person && periodOk) {
      const from = start.slice(0, 7), to = end.slice(0, 7)
      const peak = monthlyAllocations(person.assignments).filter(x => x.month >= from && x.month <= to)
        .reduce((max, x) => Math.max(max, Number(x.total.rate)), 0)
      note = `사업 기간 중 기존 투입 최대 ${trim(peak)}% · 여유 ${trim(Math.max(0, 100 - peak))}%`
      if (name && person.assignments.some(a => a.category === category && a.agency === agency && a.project === name && a.start <= end && a.end >= start)) {
        nameError = '이미 같은 기간에 이 사업에 투입되어 있습니다.'
      } else if (mmOk) {
        const added: Assignment = {category, agency, project: name || '신규 사업', start, end, monthlyMM: m.mm!, monthCount: months, overrides: {}}
        const over = monthlyAllocations([...person.assignments, added]).find(x => x.excessRate !== '0')
        if (over) mmError = `${monthLabel(over.month)} 투입률 합계가 ${over.total.rate}%가 되어 100%를 넘습니다.`
      }
    }
    return {person, nameError, mmError, note, mmOk}
  }
  const rows = members.map(m => ({m, ...check(m, attempted)}))
  const counted = rows.filter(r => r.person && r.mmOk)
  const monthly = counted.reduce((sum, r) => sum + r.m.mm!, 0)
  const taken = new Set(members.flatMap(m => m.personId === null ? [] : [m.personId]))
  const edit = (key: number, patch: Partial<Member>) => {
    setMembers(list => list.map(m => m.key === key ? {...m, ...patch} : m)); setError('')
  }
  const fieldError = {
    project: attempted && !name ? '사업명을 입력해 주세요.' : undefined,
    start: attempted && !isValidDate(start) ? '유효한 시작일을 입력해 주세요.' : undefined,
    end: attempted && (!isValidDate(end) || end < start) ? '시작일과 같거나 이후인 종료일을 입력해 주세요.'
      : months > 1200 ? '사업 기간은 1200개월 이내로 입력해 주세요.' : undefined,
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (saving) return
    setAttempted(true); setError('')
    const filled = members.filter(m => !empty(m))
    const broken = filled.some(m => { const c = check(m, true); return c.nameError || c.mmError })
    if (!name || !periodOk || !filled.length || broken) {
      if (name && periodOk && !filled.length) setError('투입 인력을 1명 이상 입력해 주세요.')
      setTimeout(() => formRef.current?.querySelector<HTMLElement>('[aria-invalid=true]')?.focus(), 0)
      return
    }
    setSaving(true)
    try {
      let response: Response
      try {
        response = await api('projects', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({category, agency, project: name, start, end,
            members: filled.map(m => ({personId: m.personId, monthlyMM: m.mm}))})})
      } catch { throw new Error('저장할 수 없습니다. 연결 상태를 확인해 주세요.') }
      let body
      try { body = await response.json() } catch { throw new Error('저장 결과를 확인할 수 없습니다. 새로고침 후 확인해 주세요.') }
      if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : '입력 내용을 다시 확인해 주세요.')
      onSaved(body as Person[], {category, agency, project: name, start, end})
    } catch (e) {
      setError(e instanceof Error ? e.message : '사업을 등록하지 못했습니다.')
      setSaving(false)
    }
  }

  return <div className="pf-view prj-view"><div className="page-heading"><div className="heading-copy">
    <div className="eyebrow"><i/>PROJECT REGISTRATION</div><h1>사업 등록</h1>
    <p>분야와 기관, 사업 기간과 투입 인력, 인력별 M/M을 한 번에 등록합니다. 등록한 내용은 각 인력의 기관별 투입에 반영됩니다.</p></div>
    <button type="button" className="outline-btn" onClick={onCancel}><Icon name="arrowLeft" size={15}/>대시보드로</button></div>
    <form className="prj-root" ref={formRef} onSubmit={submit} noValidate>
      <section className="prj-section"><div className="pf-section-heading"><div><h3>사업 정보</h3>
        <p>모든 투입 인력에게 같은 사업 기간이 적용됩니다. 인력별로 기간이 다르면 등록 후 인력 수정에서 조정하세요.</p></div>
        <span className="pf-required-note">* 필수 입력</span></div>
        <div className="pf-grid"><label className="pf-field"><span className="pf-label">분야 <em>*</em></span>
          <select className="pf-input" value={category} onChange={e => { setCategory(e.target.value as Category); setError('') }}>
            {categories.map(v => <option key={v}>{v}</option>)}</select></label>
          <label className="pf-field"><span className="pf-label">기관 <em>*</em></span>
            <select className="pf-input" value={agency} onChange={e => { setAgency(e.target.value as Agency); setError('') }}>
              {agencies.map(v => <option key={v}>{v}</option>)}</select></label></div>
        <label className="pf-field"><span className="pf-label">사업명 <em>*</em></span>
          <input className="pf-input" value={project} maxLength={200} list={listId} placeholder="예: 2027년 통합시스템 운영 및 유지관리"
            aria-required aria-invalid={!!fieldError.project} onChange={e => { setProject(e.target.value); setError('') }}/>
          <datalist id={listId}>{registered.filter(g => g.category === category && g.agency === agency).map(g => <option key={g.project} value={g.project}/>)}</datalist>
          {fieldError.project && <small className="pf-inline-error">{fieldError.project}</small>}</label>
        <div className="pf-grid"><Field label="사업 시작일" type="date" value={start} required error={fieldError.start}
          onChange={v => { setStart(v); setError('') }}/>
          <Field label="사업 종료일" type="date" value={end} required min={start} error={fieldError.end}
            onChange={v => { setEnd(v); setError('') }}/></div>
        {periodOk && <p className="pf-hint">사업 기간 {months}개월 · {displayDate(start)} – {displayDate(end)}</p>}
      </section>
      <section className="prj-section"><div className="pf-section-heading"><div><h3>투입 인력</h3>
        <p>이름을 입력하면 등록된 인력에서 같은 이름을 찾아 추천합니다. 추천을 선택하면 M/M을 제외한 인력 정보가 자동으로 채워집니다.</p></div>
        <button type="button" className="outline-btn" onClick={() => setMembers([...members, {key: keys.current++, query: '', personId: null}])}>
          <Icon name="plus" size={14}/>인력 추가</button></div>
        <div className="prj-members"><div className="prj-head" aria-hidden="true"><span>이름 *</span><span>사번</span><span>소속</span>
          <span>부서</span><span>직책</span><span>등급</span><span>투입률(%) *</span><span>M/M *</span><span/></div>
          {rows.map(({m, person, nameError, mmError, note}, i) => {
            const info = (label: string, value?: string) => <label className="prj-cell"><span className="prj-cell-label">{label}</span>
              <input className="pf-input" readOnly tabIndex={-1} value={value ?? ''} placeholder="자동 입력" aria-label={`${i + 1}번째 인력 ${label}`}/></label>
            return <div className={`prj-row${person ? ' is-filled' : ''}`} key={m.key}>
              <div className="prj-cell prj-name"><span className="prj-cell-label">이름 *</span>
                <NamePicker member={m} people={people} taken={taken} error={nameError} label={`${i + 1}번째 인력 이름`}
                  onType={query => edit(m.key, {query, personId: null})}
                  onPick={p => edit(m.key, {query: p.name, personId: p.id})}/></div>
              {info('사번', person?.employeeId)}{info('소속', person?.company)}{info('부서', person?.department)}{info('직책', person?.position)}
              <div className="prj-cell prj-grade"><span className="prj-cell-label">등급</span>
                {person?.kosa?.grade ? <GradeBadge grade={person.kosa.grade} title={gradeTitle(person)}/>
                  : <span className="prj-none" title={person ? 'KOSA 경력증명서를 반영하면 등급이 표시됩니다.' : undefined}>{person ? '미반영' : '–'}</span>}</div>
              <label className="prj-cell"><span className="prj-cell-label">투입률(%) *</span>
                <input className="pf-input" type="number" min={0} max={100} step={0.01} placeholder="예: 50" aria-label={`${i + 1}번째 인력 투입률`}
                  aria-invalid={!!mmError} value={m.mm === undefined || Number.isNaN(m.mm) ? '' : mmToRate(m.mm)}
                  onChange={e => { const v = number(e.target.value); edit(m.key, {mm: v === undefined ? undefined : rateToMM(v)}) }}/></label>
              <label className="prj-cell"><span className="prj-cell-label">M/M *</span>
                <input className="pf-input" type="number" min={0} max={1} step={0.0001} placeholder="예: 0.5" aria-label={`${i + 1}번째 인력 M/M`}
                  aria-invalid={!!mmError} value={m.mm === undefined || Number.isNaN(m.mm) ? '' : m.mm}
                  onChange={e => edit(m.key, {mm: number(e.target.value)})}/></label>
              <button type="button" className="pf-icon-btn" aria-label={`${i + 1}번째 인력 제외`} disabled={members.length === 1 && empty(m)}
                onClick={() => setMembers(members.length === 1 ? [{key: keys.current++, query: '', personId: null}] : members.filter(x => x.key !== m.key))}>
                <Icon name="trash" size={14}/></button>
              {(nameError || mmError || note) && <p className="prj-row-note">
                {(nameError || mmError) && <span className="pf-inline-error"><Icon name="alert" size={12}/>{nameError || mmError}</span>}
                {note && <span>{note}</span>}</p>}
            </div>
          })}</div>
        {error && <div role="alert" className="pf-errors"><Icon name="alert" size={16}/>{error}</div>}
      </section>
      <footer className="pf-form-foot"><span><Icon name="layers" size={14}/>투입 인력 <b>{counted.length}명</b> · 월 합계 <b>{trim(monthly)} M/M</b>
        {periodOk && <> · {months}개월 총 <b>{trim(monthly * months)} M/M</b></>}</span>
        <div><button type="button" className="outline-btn" disabled={saving} onClick={onCancel}>취소</button>
          <button className="primary-btn" type="submit" disabled={saving}><Icon name="check" size={15}/>{saving ? '등록 중…' : '사업 등록'}</button></div></footer>
    </form>
    <section className="prj-registered" aria-label="등록된 사업"><div className="section-title"><Icon name="briefcase" size={17}/><h2>등록된 사업</h2>
      <span className="counter">{registered.length}</span></div>
      {registered.length ? <ul>{registered.map(g => <li key={`${g.category}-${g.agency}-${g.project}`}>
        <span className="prj-kind"><em>{g.category}</em><AgencyBadge agency={g.agency}/></span>
        <b title={g.project}>{g.project}</b><span>{displayDate(g.start)} – {displayDate(g.end)}</span>
        <span>{g.ids.size}명 · 월 {trim(g.mm)} M/M</span>
        <button type="button" className="text-button" onClick={() => {
          setCategory(g.category); setAgency(g.agency); setProject(g.project); setStart(g.start); setEnd(g.end); setError(''); window.scrollTo({top: 0, behavior: 'smooth'})
        }}><Icon name="userPlus" size={13}/>이 사업에 인력 추가</button></li>)}</ul>
        : <p className="pf-hint">아직 등록된 사업이 없습니다.</p>}</section>
  </div>
}
