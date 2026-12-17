import { useEffect, useMemo, useRef } from 'react'
import type { Person } from '../../types'
import { Icon } from '../Icon'
import { totalExperience } from '../../model'
import { monthKeys, periodLabel } from './months'
import { span } from './formModel'
import GradeBadge, { monthsText } from '../kosa/GradeBadge'
import './personDetail.css'
interface Props {
  person: Person
  onClose: () => void
  onEdit: () => void
  onKosa?: () => void
}
export default function PersonDetail({ person, onClose, onEdit, onKosa }: Props) {
  const headingRef = useRef<HTMLHeadingElement | null>(null)
  const drawerRef = useRef<HTMLElement | null>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    const origin = document.activeElement as HTMLElement | null
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    headingRef.current?.focus()
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeRef.current()
      if (e.key !== 'Tab') return
      const buttons = drawerRef.current?.querySelectorAll<HTMLButtonElement>('button:not(:disabled),summary')
      if (!buttons?.length) return
      const first = buttons[0]
      const last = buttons[buttons.length-1]
      if (e.shiftKey && (document.activeElement === first || document.activeElement === headingRef.current)) {
        e.preventDefault();last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();first.focus()
      }
    }
    window.addEventListener('keydown', handler)
    return () => {
      window.removeEventListener('keydown', handler)
      document.body.style.overflow = overflow
      origin?.focus()
    }
  }, [])
  const careers = useMemo(
    () => [...(person.careers ?? [])].sort((a, b) => (a.start < b.start ? 1 : -1)),
    [person],
  )
  const assignments = person.assignments ?? []
  const uniqueMonths = useMemo(() => {
    const set = new Set<string>()
    assignments.forEach(a => monthKeys(a.start, span(a.start, a.end)).forEach(k => set.add(k)))
    return [...set].sort()
  }, [assignments])
  const totalMM = useMemo(() => {
    let sum = 0
    assignments.forEach(a =>
      monthKeys(a.start, span(a.start, a.end)).forEach(k => {
        sum += a.overrides?.[k] ?? a.monthlyMM ?? 0
      }),
    )
    return Math.round(sum * 100) / 100
  }, [assignments])
  const status = person.certificateStatus || '미제출'
  const statusTone = status === '인식 완료' ? 'is-ok' : status === '미제출' ? 'is-muted' : 'is-wait'
  const kosa = person.kosa
  return (
    <div className="pd-overlay" onClick={onClose}>
      <aside
        className="pd-drawer"
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="pd-title"
        onClick={e => e.stopPropagation()}
      >
        <header className="pd-head">
          <div>
            <h2 id="pd-title" className="pd-title" tabIndex={-1} ref={headingRef}>
              <Icon name="user" size={16} />
              {person.name}
            </h2>
            <p className="pd-sub">
              {person.employeeId} · {person.company} {person.department} / {person.position}
            </p>
          </div>
          <div className="pd-head-actions">
            <button type="button" className="pd-btn pd-btn-primary" onClick={onEdit}>
              <Icon name="edit" size={14} />수정
            </button>
            <button type="button" className="pd-btn pd-btn-ghost" onClick={onClose} aria-label="닫기">
              <Icon name="close" size={14} />
            </button>
          </div>
        </header>
        <section className="pd-section">
          <h3 className="pd-section-title"><Icon name="building" size={14} />기본정보</h3>
          <dl className="pd-facts">
            <div><dt>이름</dt><dd>{person.name}</dd></div>
            <div><dt>사번</dt><dd>{person.employeeId}</dd></div>
            <div><dt>소속</dt><dd>{person.company}</dd></div>
            <div><dt>부서</dt><dd>{person.department}</dd></div>
            <div><dt>직책</dt><dd>{person.position}</dd></div>
            <div><dt>총 경력</dt><dd>{totalExperience(person)}</dd></div>
            <div>
              <dt>기술등급 (KOSA)</dt>
              <dd className="pd-grade">{kosa?.grade
                ? <><GradeBadge grade={kosa.grade} /><small>확인 근무경력 {monthsText(kosa.careerMonths)}</small></>
                : <span className="pd-muted">증명서 미반영</span>}</dd>
            </div>
            <div>
              <dt>증명서 상태</dt>
              <dd>
                <span className={`pd-status ${statusTone}`}>
                  <Icon name="file" size={12} />{status}
                </span>
              </dd>
            </div>
          </dl>
        </section>
        <section className="pd-section">
          <h3 className="pd-section-title"><Icon name="file" size={14} />KOSA 경력증명서
            {onKosa && <button type="button" className="pd-btn pd-btn-ghost pd-kosa-btn" onClick={onKosa}>
              <Icon name="upload" size={13} />{kosa ? '새 증명서 인식' : '증명서 인식'}</button>}
          </h3>
          {kosa ? <>
            <dl className="pd-facts">
              <div><dt>확인된 근무경력</dt><dd>{monthsText(kosa.workMonths)}</dd></div>
              <div><dt>기술경력 합계</dt><dd>{monthsText(kosa.techMonths)}</dd></div>
              <div><dt>발급번호</dt><dd className="pd-mono">{kosa.issueNumber || '-'}</dd></div>
              <div><dt>발급일 · 반영일</dt><dd>{kosa.issuedOn || '-'} · {kosa.recognizedAt?.slice(0, 10) || '-'}</dd></div>
            </dl>
            {kosa.tech.length > 0 && <details className="pd-months pd-kosa-list"><summary>기술경력 {kosa.tech.length}건 보기</summary>
              {kosa.tech.map((t, i) => <div key={`${t.project}-${t.start}-${i}`}>
                <span><b>{t.project}</b><small>{t.client}{t.duty && ` · ${t.duty}`}{!t.verified && ' · 미확인'}</small></span>
                <span>{t.start} ~ {t.end}</span></div>)}
            </details>}
            {(kosa.education.length > 0 || kosa.licenses.length > 0) && <p className="pd-hint pd-kosa-extra">
              {kosa.education.map(e => `${e.school} ${e.major} ${e.degree}`.trim()).concat(kosa.licenses.map(l => l.name)).join(' · ')}</p>}
          </> : <p className="pd-empty">반영된 증명서가 없습니다. 스캔한 경력증명서 PDF를 인식하면 경력과 기술등급이 표시됩니다.</p>}
        </section>
        <section className="pd-section">
          <h3 className="pd-section-title"><Icon name="briefcase" size={14} />경력 타임라인</h3>
          {careers.length === 0
            ? <p className="pd-empty">등록된 경력이 없습니다.</p>
            : (
              <ol className="pd-timeline">
                {careers.map((c, i) => (
                  <li className="pd-tl-item" key={`${c.workplace}-${c.start}-${i}`}>
                    <div className="pd-tl-dot" aria-hidden="true" />
                    <div className="pd-tl-body">
                      <p className="pd-tl-title">{c.workplace}</p>
                      <p className="pd-tl-meta">{c.role} · {periodLabel(c.start, c.end, c.ongoing)}</p>
                      <p className="pd-tl-tags">
                        <span className="pd-tag">{c.source || '직접 입력'}</span>
                        <span className={`pd-tag ${c.verified ? 'is-ok' : 'is-muted'}`}>
                          {c.verified ? '확인됨' : '미확인'}
                        </span>
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            )}
        </section>
        <section className="pd-section">
          <h3 className="pd-section-title"><Icon name="layers" size={14} />기관별 투입</h3>
          {person.hasOverAllocation&&<p className="legacy-review"><Icon name="alert" size={15}/>월 투입률 초과 · 기존 배정을 검토해 주세요.</p>}
          {assignments.length === 0
            ? <p className="pd-empty">등록된 투입이 없습니다.</p>
            : (
              <ul className="pd-assign">
                {assignments.map((a, i) => (
                  <li className="pd-assign-item" key={`${a.category}-${a.agency}-${a.project}-${i}`}>
                    <div className="pd-assign-head">
                      <span className="pd-badge pd-badge-agency">{a.category} · {a.agency}</span>
                      <span className="pd-assign-project">{a.project}</span>
                    </div>
                    <dl className="pd-assign-facts">
                      <div><dt>기간</dt><dd>{periodLabel(a.start, a.end, false)}</dd></div>
                      <div><dt>월수</dt><dd>{a.monthCount}개월</dd></div>
                      <div><dt>기본 M/M · 투입률</dt><dd>{a.monthlyMM} · {+(a.monthlyMM*100).toFixed(4)}%</dd></div>
                    </dl>
                    <details className="pd-months"><summary>월별 M/M 보기</summary>
                      {monthKeys(a.start,span(a.start,a.end)).map(m => <div key={m}>
                        <span>{m}</span><b>{(a.overrides?.[m] ?? a.monthlyMM).toFixed(2)} M/M</b></div>)}
                    </details>
                  </li>
                ))}
              </ul>
            )}
          <div className="pd-aggregate">
            <div>
              <span className="pd-agg-num">{uniqueMonths.length}</span>
              <span className="pd-agg-label">투입 월수 (중복 제외)</span>
            </div>
            <div>
              <span className="pd-agg-num">{totalMM}</span>
              <span className="pd-agg-label">합산 M/M</span>
            </div>
          </div>
          <p className="pd-hint">같은 달에 여러 기관 투입되어도 월수는 한 번만 셉니다.</p>
        </section>
        <footer className="pd-foot">
          <button type="button" className="pd-btn pd-btn-ghost" onClick={onClose}>
            <Icon name="arrowLeft" size={14} />목록으로
          </button>
        </footer>
      </aside>
    </div>
  )
}
