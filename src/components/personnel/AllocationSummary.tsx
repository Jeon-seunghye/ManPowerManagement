import { useId } from 'react'
import { agencies } from '../../types'
import { Icon } from '../Icon'
import { monthLabel } from './months'
import type { MonthlyAllocation } from './allocationMath'

export default function AllocationSummary({months}: {months: MonthlyAllocation[]}) {
  const title = useId()
  const over = months.filter(m => m.excessRate !== '0')
  return <section className="pf-allocation-summary" aria-labelledby={title}>
    <div className="pf-allocation-heading"><span className="pf-allocation-icon"><Icon name="chart" size={17}/></span>
      <div><h4 id={title}>월별 투입률 합계</h4><p>SI와 연구과제를 모두 합산해 기관별로 보여 줍니다. 월 100%까지 저장할 수 있습니다.</p></div>
    </div>
    <div aria-live="polite">
      {over.length > 0 && <div className="pf-cap-warning" data-allocation-error tabIndex={-1}>
        <Icon name="alert" size={16}/><div><strong>{over.length}개월이 100%를 초과했습니다.</strong>
          <p>저장하려면 해당 월의 투입률을 조정해 주세요.</p>
          <ul aria-label="초과 월과 초과분">{over.map(m => <li key={m.month}>{monthLabel(m.month)} · {m.excessRate}%p 초과</li>)}</ul>
        </div>
      </div>}
    </div>
    {months.length ? <div className="pf-allocation-table" tabIndex={0} role="region" aria-label="월별 기관 소계와 전체 투입률 표">
      <table><thead><tr><th scope="col">월</th>{agencies.map(a => <th key={a} scope="col">{a}</th>)}
        <th scope="col">전체 합계</th><th scope="col">잔여 투입률</th></tr></thead>
        <tbody>{months.map(m => <tr key={m.month} className={m.excessRate !== '0' ? 'is-over' : ''}>
          <th scope="row">{monthLabel(m.month)}</th>
          {agencies.map(a => <td key={a}>{m.agencies[a].rate}%<small>{m.agencies[a].mm} M/M</small></td>)}
          <td><strong>{m.complete ? `${m.total.rate}%` : '입력 확인'}</strong>
            {m.complete && <small>{m.total.mm} M/M</small>}</td>
          <td>{!m.complete ? '—' : m.excessRate !== '0' ? <strong className="pf-over-value">{m.excessRate}%p 초과</strong> : `${m.remainingRate}%`}</td>
        </tr>)}</tbody>
      </table></div> : <p className="pf-allocation-empty">투입 시작일과 종료일을 입력하면 월별 합계가 표시됩니다.</p>}
  </section>
}
