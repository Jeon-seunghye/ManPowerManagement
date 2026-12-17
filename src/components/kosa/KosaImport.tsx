import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import type { KosaGrade, KosaRecord, KosaReview, KosaSummary, Person, WorkspaceUser } from '../../types'
import { api } from '../../lib/api'
import { sameName } from '../../lib/nameSearch'
import { displayDate } from '../../model'
import { Icon } from '../Icon'
import Field from '../personnel/Field'
import { isValidDate } from '../personnel/months'
import GradeBadge, { monthsText } from './GradeBadge'
import '../personnel/personForm.css'
import './kosa.css'

interface PageNote { page: number; rotated: number; skew: number; work: number; tech: number; other: number }
interface Recognition {
  record: KosaRecord; warnings: string[]; pages: PageNote[]
  grades: { grade: KosaGrade; months: number }[]; lowConfidence: number
}
/** What reads the pages; `remote` means they are sent to `host` for it. */
interface Engine { engine: string; remote: boolean; host: string }
type Row = KosaReview & { edited?: boolean } & Record<string, any>
interface Column { key: string; label: string; kind?: 'long' | 'date' | 'check'; required?: boolean; width?: number }
type Section = 'work' | 'tech' | 'licenses' | 'education' | 'training' | 'awards'
const MAX_BYTES = 20 * 1024 * 1024
const columns: Record<Section, Column[]> = {
  work: [{key: 'verified', label: '확인', kind: 'check'}, {key: 'start', label: '시작일', kind: 'date', required: true},
    {key: 'end', label: '종료일', kind: 'date', required: true}, {key: 'company', label: '회사명', required: true, width: 170},
    {key: 'duty', label: '담당업무', width: 190}, {key: 'department', label: '부서', width: 110}, {key: 'position', label: '직위', width: 80}],
  tech: [{key: 'verified', label: '확인', kind: 'check'}, {key: 'project', label: '참여사업명', kind: 'long', required: true, width: 250},
    {key: 'start', label: '시작일', kind: 'date', required: true}, {key: 'end', label: '종료일', kind: 'date', required: true},
    {key: 'client', label: '발주자', width: 140}, {key: 'company', label: '소속사', width: 150}, {key: 'position', label: '직위', width: 70},
    {key: 'duty', label: '담당업무', width: 180}],
  licenses: [{key: 'name', label: '종목 및 등급', width: 200}, {key: 'number', label: '등록번호', width: 140},
    {key: 'acquiredOn', label: '취득일', kind: 'date'}, {key: 'issuer', label: '발급기관', width: 160}],
  education: [{key: 'school', label: '학교명', width: 170}, {key: 'major', label: '학과(전공)', width: 150},
    {key: 'start', label: '입학일', kind: 'date'}, {key: 'end', label: '졸업일', kind: 'date'}, {key: 'degree', label: '학위', width: 90}],
  training: [{key: 'period', label: '기간', width: 190}, {key: 'course', label: '과정', width: 200},
    {key: 'number', label: '수료번호', width: 130}, {key: 'institution', label: '교육기관', width: 150}],
  awards: [{key: 'date', label: '수여일', kind: 'date'}, {key: 'kind', label: '종류', width: 150},
    {key: 'institution', label: '상훈기관', width: 150}, {key: 'basis', label: '근거', width: 170}],
}
const titles: Record<Section, string> = {work: '근무경력', tech: '기술경력', licenses: '기술자격', education: '학력', training: '교육', awards: '상훈'}
const sections = Object.keys(columns) as Section[]

/** Is this cell something the server would refuse? */
function invalid(section: Section, row: Row, key: string) {
  const column = columns[section].find(c => c.key === key)!
  const value = row[key]
  if (column.kind === 'check') return false
  if (column.kind === 'date') {
    if (!column.required) return value !== '' && !isValidDate(value)
    return !isValidDate(value) || (key === 'end' && isValidDate(row.start) && value < row.start)
  }
  return !!column.required && !String(value ?? '').trim()
}
const brokenRows = (record: KosaRecord) => sections.reduce((count, section) =>
  count + (record[section] as Row[]).filter(row => columns[section].some(c => invalid(section, row, c.key))).length, 0)

function ReviewTable({section, rows, low, onChange}: { section: Section; rows: Row[]; low: number; onChange: (rows: Row[]) => void }) {
  const cols = columns[section]
  const edit = (index: number, key: string, value: string | boolean) => onChange(rows.map((row, i) =>
    i === index ? {...row, [key]: value, issues: [], confidence: undefined, edited: true} : row))
  const add = () => onChange([...rows, Object.fromEntries(cols.map(c => [c.key, c.kind === 'check' ? false : '']))])
  return <div className="ks-table-wrap"><table className="ks-table"><thead><tr><th className="ks-no">#</th>
    {cols.map(c => <th key={c.key} style={c.width ? {minWidth: c.width} : undefined}>{c.label}{c.required && ' *'}</th>)}
    <th>인식</th><th/></tr></thead>
    <tbody>{rows.map((row, i) => {
      const flagged = !row.edited && ((row.issues?.length ?? 0) > 0 || (row.confidence !== undefined && row.confidence < low))
      return <Fragment key={i}><tr className={flagged ? 'is-flagged' : ''}><td className="ks-no">{i + 1}</td>
        {cols.map(c => {
          const label = `${titles[section]} ${i + 1}행 ${c.label}`
          const bad = invalid(section, row, c.key)
          return <td key={c.key}>{c.kind === 'check'
            ? <input type="checkbox" className="ks-check" aria-label={label} checked={!!row[c.key]} onChange={e => edit(i, c.key, e.target.checked)}/>
            : c.kind === 'long'
              ? <textarea className="pf-input ks-long" rows={2} maxLength={200} aria-label={label} aria-invalid={bad} value={row[c.key] ?? ''}
                  onChange={e => edit(i, c.key, e.target.value)}/>
              : <input className="pf-input" type={c.kind === 'date' ? 'date' : 'text'} maxLength={200} aria-label={label} aria-invalid={bad}
                  value={row[c.key] ?? ''} onChange={e => edit(i, c.key, e.target.value)}/>}</td>
        })}
        <td className="ks-state">{row.edited ? <span className="ks-tag is-edited">수정함</span> : row.page
          ? <>{row.page}쪽{row.confidence !== undefined && <small>{Math.round(row.confidence * 100)}%</small>}
            {flagged && <span className="ks-tag is-warn">확인 필요</span>}</> : <span className="ks-tag">직접 추가</span>}</td>
        <td><button type="button" className="pf-icon-btn" aria-label={`${titles[section]} ${i + 1}행 삭제`}
          onClick={() => onChange(rows.filter((_, j) => j !== i))}><Icon name="trash" size={13}/></button></td></tr>
        {flagged && !!row.issues?.length && <tr className="ks-issue"><td/><td colSpan={cols.length + 2}>
          <Icon name="alert" size={12}/>{row.issues.join(' · ')}</td></tr>}
      </Fragment>
    })}</tbody></table>
    {!rows.length && <p className="ks-empty">증명서에서 읽은 {titles[section]} 내역이 없습니다.</p>}
    <button type="button" className="text-button ks-add" onClick={add}><Icon name="plus" size={12}/>행 추가</button></div>
}

export default function KosaImport({people, user, departments, target, onApplied, onCancel}: {
  people: Person[]; user: WorkspaceUser; departments: string[]; target?: Person | null
  onApplied: (saved: Person, created: boolean) => void; onCancel: () => void
}) {
  const [stage, setStage] = useState<'pick' | 'reading' | 'review'>('pick')
  const [file, setFile] = useState<File | null>(null)
  const [fileUrl, setFileUrl] = useState('')
  const [dragging, setDragging] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Recognition | null>(null)
  const [record, setRecord] = useState<KosaRecord | null>(null)
  const [summary, setSummary] = useState<KosaSummary | null>(null)
  const [mode, setMode] = useState<'existing' | 'new'>('existing')
  const [personId, setPersonId] = useState<number | null>(target?.id ?? null)
  const [fresh, setFresh] = useState({employeeId: '', department: user.role === 'department' ? user.department : '', position: '', company: ''})
  const [compared, setCompared] = useState(false)
  const [mismatchOk, setMismatchOk] = useState(false)
  const [original, setOriginal] = useState(false)
  const [saving, setSaving] = useState(false)
  const [engine, setEngine] = useState<Engine>({engine: 'PP-OCRv5', remote: false, host: ''})
  const inputRef = useRef<HTMLInputElement>(null)
  const request = useRef<AbortController>()
  const editable = useMemo(() => people.filter(p => !p.restricted), [people])

  useEffect(() => () => { request.current?.abort() }, [])
  useEffect(() => {
    let current = true
    api('kosa/engine').then(r => r.ok ? r.json() : null).then(body => { if (current && body?.engine) setEngine(body) }).catch(() => {})
    return () => { current = false }
  }, [])
  useEffect(() => { if (fileUrl) return () => URL.revokeObjectURL(fileUrl) }, [fileUrl])
  useEffect(() => {
    if (stage !== 'reading') return
    const started = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 500)
    return () => clearInterval(timer)
  }, [stage])
  // Career months and grade follow every correction made on this screen.
  const periods = useMemo(() => record && JSON.stringify({
    work: record.work.map(({verified, start, end}) => ({verified, start, end})),
    tech: record.tech.map(({verified, start, end}) => ({verified, start, end})),
  }), [record?.work, record?.tech])
  useEffect(() => {
    if (!periods) return
    let alive = true
    const timer = setTimeout(async () => {
      try {
        const r = await api('kosa/summary', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: periods})
        if (r.ok && alive) setSummary(await r.json())
      } catch { /* the last known summary stays on screen */ }
    }, 300)
    return () => { alive = false; clearTimeout(timer) }
  }, [periods])

  async function recognise(chosen?: File | null) {
    if (!chosen) return
    setError('')
    if (chosen.type !== 'application/pdf' && !/\.pdf$/i.test(chosen.name)) return setError('PDF 파일만 인식할 수 있습니다. 스캔한 경력증명서 PDF를 선택해 주세요.')
    if (chosen.size > MAX_BYTES) return setError('PDF 파일은 20MB 이하만 인식할 수 있습니다.')
    setFile(chosen); setFileUrl(URL.createObjectURL(chosen)); setSeconds(0); setStage('reading')
    const controller = new AbortController()
    request.current = controller
    try {
      const response = await api('kosa/recognize', {method: 'POST', headers: {'Content-Type': 'application/pdf'},
        body: chosen, signal: controller.signal})
      const body = await response.json().catch(() => null)
      if (!response.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : '증명서를 인식하지 못했습니다. 파일을 확인해 주세요.')
      const found = body as Recognition
      const {workMonths, techMonths, careerMonths, grade} = found.record
      setResult(found); setRecord(found.record)
      setSummary({workMonths: workMonths ?? 0, techMonths: techMonths ?? 0, careerMonths: careerMonths ?? 0, grade: grade ?? '초급'})
      setCompared(false); setMismatchOk(false)
      const named = editable.filter(p => sameName(p.name, found.record.name))
      if (target) { setMode('existing'); setPersonId(target.id) }
      else if (named.length) { setMode('existing'); setPersonId(named.length === 1 ? named[0].id : null) }
      else { setMode('new'); setPersonId(null) }
      const latest = [...found.record.work].sort((a, b) => b.end.localeCompare(a.end))[0]
      setFresh(old => ({...old, company: found.record.company, position: latest?.position ?? '',
        department: user.role === 'department' ? user.department : latest?.department ?? ''}))
      setStage('review'); window.scrollTo({top: 0})
    } catch (e) {
      if (controller.signal.aborted) return
      setError(e instanceof TypeError ? '서버에 연결할 수 없습니다. 연결 상태를 확인해 주세요.'
        : e instanceof Error ? e.message : '증명서를 인식하지 못했습니다.')
      setStage('pick')
    }
  }
  const restart = () => {
    request.current?.abort(); setStage('pick'); setFile(null); setFileUrl(''); setResult(null); setRecord(null)
    setError(''); setOriginal(false)
  }
  const drop = (e: DragEvent) => { e.preventDefault(); setDragging(false); void recognise(e.dataTransfer.files?.[0]) }

  const heading = <div className="page-heading"><div className="heading-copy">
    <div className="eyebrow"><i/>KOSA CERTIFICATE · {engine.engine}</div><h1>KOSA 경력증명서 인식</h1>
    <p>스캔한 소프트웨어기술자 경력증명서 PDF에서 경력을 읽어, 확인을 거친 뒤 인력 정보에 반영합니다.</p></div>
    <button type="button" className="outline-btn" onClick={onCancel}><Icon name="arrowLeft" size={15}/>대시보드로</button></div>
  const steps = <ol className="pf-steps ks-steps">{[['pick', '1 PDF 선택'], ['reading', '2 인식'], ['review', '3 확인 · 반영']].map(([key, text]) =>
    <li key={key} className={key === stage ? 'is-current' : ''}>{text}</li>)}</ol>

  if (stage !== 'review' || !record || !result) return <div className="pf-view ks-view">{heading}{steps}
    <section className="ks-panel">{stage === 'reading' ? <div className="pf-upload ks-drop" role="status">
      <span className="loader"/><b>{file?.name}</b><p>{engine.engine} 엔진으로 모든 쪽을 인식하고 있습니다 · {seconds}초 경과</p>
      <p className="pf-hint">{engine.remote ? '쪽 이미지를 NVIDIA 서버로 보내 인식합니다. 네트워크와 서버 상태에 따라 한 쪽에 몇 초에서 수십 초가 걸립니다.'
        : '한 쪽에 약 3초가 걸립니다. 처음 실행할 때는 인식 모델을 준비하느라 더 걸릴 수 있습니다.'}</p>
      <button type="button" className="outline-btn" onClick={restart}>인식 취소</button></div>
      : <div className={`pf-upload ks-drop${dragging ? ' is-over' : ''}`} onDragOver={e => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)} onDrop={drop}>
        <span className="pf-upload-icon"><Icon name="file" size={32}/></span><b>경력증명서 PDF를 여기에 끌어다 놓거나 선택하세요</b>
        <p>여러 장을 스캔한 PDF를 한 파일 그대로 올리면 모든 쪽을 이어서 읽습니다. (최대 20쪽 · 20MB)</p>
        <input ref={inputRef} type="file" accept="application/pdf,.pdf" hidden onChange={e => { void recognise(e.target.files?.[0]); e.target.value = '' }}/>
        <button type="button" className="primary-btn" onClick={() => inputRef.current?.click()}><Icon name="upload" size={15}/>PDF 선택</button>
        {target && <p className="pf-hint">반영 대상: <b>{target.name}</b> ({target.employeeId})</p>}</div>}
      {error && <div role="alert" className="pf-errors"><Icon name="alert" size={16}/>{error}</div>}
      <ul className="ks-notes"><li><Icon name="shield" size={13}/>{engine.remote
          ? <>인식을 위해 증명서의 쪽 이미지를 <b>NVIDIA API({engine.host})</b>로 전송합니다. 이 서버에는 원본 PDF를 저장하지 않습니다.</>
          : '인식은 이 서버 안에서만 처리하며, 원본 PDF는 저장하지 않습니다.'}</li>
        <li><Icon name="eye" size={13}/>스캔본은 글자를 잘못 읽을 수 있습니다. 인식 결과를 원본과 대조해 확인한 뒤에만 인력 정보에 반영됩니다.{engine.remote
          && ' NVIDIA 모델은 날짜의 숫자를 드물게 다르게 읽으며 경고 없이 지나갈 수 있으니, 근무·기술경력의 기간을 특히 확인해 주세요.'}</li>
        <li><Icon name="layers" size={13}/>등급은 KOSA에서 ‘확인’된 근무경력 기간의 합계로 계산합니다.</li></ul>
    </section></div>

  const low = result.lowConfidence
  const person = personId === null ? undefined : editable.find(p => p.id === personId)
  const named = editable.filter(p => sameName(p.name, record.name))
  const others = editable.filter(p => !named.includes(p)).sort((a, b) => a.name.localeCompare(b.name, 'ko'))
  const mismatch = mode === 'existing' && !!person && !sameName(person.name, record.name)
  const broken = brokenRows(record)
  const flagged = sections.reduce((count, key) => count + (record[key] as Row[]).filter(row =>
    !row.edited && ((row.issues?.length ?? 0) > 0 || (row.confidence !== undefined && row.confidence < low))).length, 0)
  const newReady = !!fresh.employeeId.trim() && !!fresh.department.trim() && !!fresh.position.trim()
  const duplicateId = mode === 'new' && people.some(p => (p.employeeId ?? '').trim().toLowerCase() === fresh.employeeId.trim().toLowerCase() && fresh.employeeId.trim() !== '')
  const blockers = [
    !record.name.trim() && '증명서의 성명을 입력해 주세요.',
    (record.birthDate !== '' && !isValidDate(record.birthDate) || record.issuedOn !== '' && !isValidDate(record.issuedOn)) && '생년월일과 발급일 날짜를 확인해 주세요.',
    broken > 0 && `필수 항목이 비었거나 기간이 잘못된 행이 ${broken}건 있습니다.`,
    mode === 'existing' && !person && '반영할 인력을 선택해 주세요.',
    mode === 'new' && !newReady && '새 인력의 사번, 부서, 직책을 입력해 주세요.',
    duplicateId && '이미 사용 중인 사번입니다.',
    mismatch && !mismatchOk && '성명이 다른 인력에 반영하려면 확인란에 체크해 주세요.',
    !compared && '인식 결과를 원본과 대조했는지 확인란에 체크해 주세요.',
  ].filter(Boolean) as string[]
  const kept = person?.careers.filter(c => c.source !== 'KOSA 경력증명서').length ?? 0
  const replaced = (person?.careers.length ?? 0) - kept
  const rule = [...result.grades].sort((a, b) => a.months - b.months).map((g, i, all) =>
    i === 0 ? `${(all[1]?.months ?? 0) / 12}년 미만 ${g.grade}` : `${g.months / 12}년 이상 ${g.grade}`).join(' · ')
  const change = (patch: Partial<KosaRecord>) => setRecord({...record, ...patch})

  async function apply() {
    if (saving || blockers.length) return
    setSaving(true); setError('')
    const plain = (rows: Row[]) => rows.map(({page, confidence, issues, edited, ...rest}) => rest)
    const {name, birthDate, company, issueNumber, issuedOn, pages} = record!
    const body = {
      record: {name: name.trim(), birthDate, company, issueNumber, issuedOn, pages,
        ...Object.fromEntries(sections.map(key => [key, plain(record![key] as Row[])]))},
      ...(mode === 'existing' ? {personId, confirmNameMismatch: mismatch && mismatchOk} : {newPerson: fresh}),
    }
    try {
      let response: Response
      try { response = await api('kosa/apply', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)}) }
      catch { throw new Error('저장할 수 없습니다. 연결 상태를 확인해 주세요.') }
      const saved = await response.json().catch(() => null)
      if (!response.ok || !saved) throw new Error(typeof saved?.detail === 'string' ? saved.detail : '입력 내용을 다시 확인해 주세요.')
      onApplied(saved as Person, mode === 'new')
    } catch (e) {
      setError(e instanceof Error ? e.message : '증명서를 반영하지 못했습니다.')
      setSaving(false)
    }
  }

  return <div className="pf-view ks-view">{heading}{steps}
    <div className={`ks-review${original ? ' with-original' : ''}`}><div className="ks-main">
      <section className="ks-panel ks-overview"><div className="ks-file"><Icon name="file" size={16}/><b>{file?.name}</b>
        <span>{result.pages.length}쪽 인식 · {seconds}초</span>
        <button type="button" className="outline-btn" onClick={() => setOriginal(!original)}><Icon name="eye" size={14}/>{original ? '원본 닫기' : '원본 나란히 보기'}</button>
        <a className="outline-btn" href={fileUrl} target="_blank" rel="noreferrer"><Icon name="arrowUpRight" size={14}/>새 창에서 원본</a>
        <button type="button" className="outline-btn" onClick={restart}><Icon name="upload" size={14}/>다른 파일</button></div>
        <ul className="ks-pages">{result.pages.map(note => <li key={note.page}><b>{note.page}쪽</b>
          {note.work + note.tech + note.other ? <>{note.work > 0 && <span>근무경력 {note.work}</span>}{note.tech > 0 && <span>기술경력 {note.tech}</span>}
            {note.other > 0 && <span>기타 {note.other}</span>}</> : <span>표 내역 없음</span>}
          {note.rotated > 0 && <em>{note.rotated}° 회전 보정</em>}{Math.abs(note.skew) >= 0.15 && <em>기울기 {Math.abs(note.skew)}° 보정</em>}</li>)}</ul>
        {result.warnings.length > 0 && <div className="pf-cap-warning ks-warnings"><Icon name="alert" size={16}/><div>
          <strong>확인이 필요한 내용 {result.warnings.length}건</strong><ul>{result.warnings.map(text => <li key={text}>{text}</li>)}</ul></div></div>}
        <div className="ks-grade"><GradeBadge grade={summary?.grade}/><div><b>확인된 근무경력 {monthsText(summary?.workMonths)}</b>
          <span>기술경력 합계 {monthsText(summary?.techMonths)} (참고) · {rule}</span>
          <small>‘확인’으로 표시된 근무경력 기간만 더하며, 겹치는 기간은 한 번만 셉니다. 아래 표를 고치면 다시 계산됩니다.</small></div></div>
      </section>
      <section className="ks-panel"><div className="pf-section-heading"><div><h3>인적사항</h3><p>증명서 머리 부분에서 읽은 내용입니다.</p></div></div>
        <div className="ks-facts"><Field label="성명" value={record.name} required onChange={name => change({name})}
          error={record.name.trim() ? undefined : '성명을 입력해 주세요.'}/>
          <Field label="생년월일" type="date" value={record.birthDate} onChange={birthDate => change({birthDate})}/>
          <Field label="현 근무처" value={record.company} onChange={company => change({company})}/>
          <Field label="발급번호" value={record.issueNumber} onChange={issueNumber => change({issueNumber})}/>
          <Field label="발급일" type="date" value={record.issuedOn} onChange={issuedOn => change({issuedOn})}/></div></section>
      {(['work', 'tech'] as Section[]).map(key => <section className="ks-panel" key={key}><div className="pf-section-heading"><div>
        <h3>{titles[key]} <span className="counter">{record[key].length}건</span></h3>
        <p>{key === 'work' ? '등급을 정하는 표입니다. 기간과 확인여부를 원본과 한 줄씩 대조해 주세요. 반영하면 인력의 경력 이력이 됩니다.'
          : '참여한 사업 내역입니다. 여러 쪽에 걸친 표를 이어서 읽었습니다. 쪽마다 건수가 맞는지 확인해 주세요.'}</p></div></div>
        <ReviewTable section={key} rows={record[key] as Row[]} low={low} onChange={rows => change({[key]: rows} as Partial<KosaRecord>)}/></section>)}
      <details className="ks-panel ks-more"><summary>기술자격 · 학력 · 교육 · 상훈
        <span>{(['licenses', 'education', 'training', 'awards'] as Section[]).map(key => `${titles[key]} ${record[key].length}`).join(' · ')}</span></summary>
        {(['licenses', 'education', 'training', 'awards'] as Section[]).map(key => <div key={key} className="ks-sub"><h4>{titles[key]}</h4>
          <ReviewTable section={key} rows={record[key] as Row[]} low={low} onChange={rows => change({[key]: rows} as Partial<KosaRecord>)}/></div>)}</details>
      <section className="ks-panel"><div className="pf-section-heading"><div><h3>반영할 인력</h3>
        <p>증명서의 성명과 같은 이름의 인력을 먼저 찾아 드립니다. 소속 · 부서 · 직책은 바꾸지 않고 경력과 등급만 반영합니다.</p></div></div>
        <div className="ks-modes"><label className="pf-check"><input type="radio" name="ks-mode" checked={mode === 'existing'} onChange={() => setMode('existing')}/>기존 인력에 반영</label>
          <label className="pf-check"><input type="radio" name="ks-mode" checked={mode === 'new'} onChange={() => setMode('new')}/>새 인력으로 등록</label></div>
        {mode === 'existing' ? <><label className="pf-field ks-target"><span className="pf-label">대상 인력 <em>*</em></span>
          <select className="pf-input" value={personId ?? ''} aria-invalid={!person} onChange={e => { setPersonId(e.target.value ? Number(e.target.value) : null); setMismatchOk(false) }}>
            <option value="">인력을 선택하세요</option>
            {named.length > 0 && <optgroup label={`성명이 같은 인력 (${named.length}명)`}>{named.map(p =>
              <option key={p.id} value={p.id}>{p.name} · {p.employeeId} · {p.department} / {p.position}</option>)}</optgroup>}
            <optgroup label="다른 인력">{others.map(p => <option key={p.id} value={p.id}>{p.name} · {p.employeeId} · {p.department} / {p.position}</option>)}</optgroup>
          </select></label>
          {!named.length && <p className="pf-hint">‘{record.name}’ 이름으로 등록된 인력이 없습니다. 새 인력으로 등록하거나 대상을 직접 선택하세요.</p>}
          {named.length > 1 && !person && <p className="pf-hint ks-accent">같은 이름의 인력이 {named.length}명 있습니다. 사번과 부서를 확인해 선택하세요.</p>}
          {person && <p className="pf-hint">근무경력 {record.work.length}건이 경력 이력에 들어갑니다. 직접 입력한 경력 {kept}건은 그대로 두고
            {replaced ? `, 이전 증명서에서 온 경력 ${replaced}건은 새 내용으로 바꿉니다.` : '.'}
            {person.kosa?.grade && <> 현재 등급 <GradeBadge grade={person.kosa.grade} small/> → 반영 후 <GradeBadge grade={summary?.grade} small/></>}</p>}
          {mismatch && <label className="pf-check ks-confirm is-warn"><input type="checkbox" checked={mismatchOk} onChange={e => setMismatchOk(e.target.checked)}/>
            증명서 성명(‘{record.name}’)과 선택한 인력(‘{person!.name}’)의 이름이 다릅니다. 같은 사람이 맞으며 이 인력에 반영합니다.</label>}</>
          : <div className="pf-grid"><Field label="이름 (증명서 성명)" value={record.name} disabled onChange={() => {}}/>
            <Field label="사번" value={fresh.employeeId} required hint="예: EMP-0025" error={duplicateId ? '이미 사용 중인 사번입니다.' : undefined}
              onChange={employeeId => setFresh({...fresh, employeeId})}/>
            {user.role === 'department' ? <Field label="부서" value={fresh.department} disabled onChange={() => {}}/>
              : <label className="pf-field"><span className="pf-label">부서 <em>*</em></span><input className="pf-input" list="ks-departments" maxLength={200}
                  value={fresh.department} onChange={e => setFresh({...fresh, department: e.target.value})}/>
                <datalist id="ks-departments">{departments.map(d => <option key={d} value={d}/>)}</datalist></label>}
            <Field label="직책" value={fresh.position} required onChange={position => setFresh({...fresh, position})}/>
            <Field label="소속" value={fresh.company} hint="비우면 증명서의 현 근무처" onChange={company => setFresh({...fresh, company})}/></div>}
      </section>
      <section className="ks-panel ks-apply"><label className="pf-check ks-confirm"><input type="checkbox" checked={compared} onChange={e => setCompared(e.target.checked)}/>
        인식 결과를 원본 증명서와 대조해 확인했습니다. {flagged > 0 && <b>(‘확인 필요’ 표시 {flagged}건 포함)</b>}</label>
        {error && <div role="alert" className="pf-errors"><Icon name="alert" size={16}/>{error}</div>}
        <div className="ks-apply-foot"><span title={blockers.join('\n')}>{blockers[0] ?? `${mode === 'new' ? '새 인력으로 등록하고 ' : ''}경력 ${record.work.length}건과 ${summary?.grade ?? ''} 등급을 반영합니다.`}</span>
          <button type="button" className="outline-btn" disabled={saving} onClick={onCancel}>취소</button>
          <button type="button" className="primary-btn" disabled={saving || blockers.length > 0} onClick={apply}><Icon name="check" size={15}/>
            {saving ? '반영 중…' : '인력 정보에 반영'}</button></div></section>
    </div>
    {original && <aside className="ks-original" aria-label="원본 증명서"><div><b>원본 증명서</b><span>{displayDate(record.issuedOn) || '발급일 미확인'}</span>
      <button type="button" className="icon-btn" aria-label="원본 닫기" onClick={() => setOriginal(false)}><Icon name="close" size={14}/></button></div>
      <iframe title="원본 경력증명서 PDF" src={fileUrl}/></aside>}
    </div></div>
}
