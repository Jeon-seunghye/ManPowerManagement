import { agencies, AssignmentRow, Person } from '../types'
import { monthStats, monthsBefore, monthMatch } from '../model'
import { Icon } from './Icon'
function Sparkline({values,tone}:{values:number[];tone:string}) {
  const max = Math.max(...values,1)
  const min = Math.min(...values,0)
  const pts = values.map((v,i)=>`${i * 78 / Math.max(1,values.length-1)},${30 - (v-min)/(max-min || 1)*25}`)
  return <svg className={`sparkline ${tone}`} viewBox="0 0 80 34" aria-hidden="true">
    <defs><linearGradient id={`spark-${tone}`} x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stopColor="currentColor" stopOpacity=".18"/>
      <stop offset="100%" stopColor="currentColor" stopOpacity="0"/>
    </linearGradient></defs><polygon points={`0,34 ${pts.join(' ')} 78,34`} fill={`url(#spark-${tone})`}/>
    <polyline points={pts.join(' ')} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/>
    <circle cx="78" cy={pts[pts.length-1].split(',')[1]} r="2" fill="currentColor"/>
  </svg>
}
function MiniBars({values,tone}:{values:number[];tone:string}) {
  const max = Math.max(1,...values)
  return <div className={`mini-bars ${tone}`} aria-hidden="true">{values.map((v,i)=><i key={i}
    style={{height:`${Math.max(5,v/max*100)}%`,opacity:0.4+0.6*i/values.length}}/>)}</div>
}
export default function Metrics({people,base,month,rows,expiring}:{people:Person[];base:Person[];month:string;
  rows:AssignmentRow[];expiring:AssignmentRow[]}) {
  const months = Array.from({length:8},(_,i)=>monthsBefore(month,7-i))
  const mm = months.map(m=>Object.values(monthStats(base,m,'mm')).reduce((sum,n)=>sum+n,0))
  const hc = months.map(m=>base.filter(p=>p.assignments.some(a=>monthMatch(a,m))).length)
  const staff = people.filter(p=>p.assignments.length).length
  const count = new Set(rows.map(r=>r.a.agency)).size
  const exp = new Set(expiring.map(r=>r.p.id)).size
  const change = staff - hc[6]
  const agencyStats = monthStats(base,month,'count')
  return <section className="kpi-grid" aria-label="주요 현황">
    <article className="kpi"><div className="kpi-label"><span className="kpi-icon cyan"><Icon name="users" size={17}/></span>전체 투입 인력</div>
      <div className="kpi-value">{staff}<small>명</small></div><Sparkline values={hc} tone="cyan"/>
      <div className="kpi-foot"><span className="delta cyan">{change >= 0 ? '↗':'↘'} {Math.abs(change)}명</span>전월 대비</div></article>
    <article className="kpi"><div className="kpi-label"><span className="kpi-icon blue"><Icon name="layers" size={17}/></span>월간 총 투입량</div>
      <div className="kpi-value">{mm[7].toFixed(1)}<small>M/M</small></div><MiniBars values={mm} tone="blue"/>
      <div className="kpi-foot"><span className="delta blue">{mm[7]>=mm[6] ? '↗':'↘'} {Math.abs(mm[7]-mm[6]).toFixed(1)}</span>전월 대비</div></article>
    <article className="kpi"><div className="kpi-label"><span className="kpi-icon violet"><Icon name="building" size={17}/></span>참여 기관</div>
      <div className="kpi-value">{count}<small>개</small></div><div className="agency-mini" aria-hidden="true">{agencies.map(a=>
        <i key={a} style={{height:`${Math.max(8,agencyStats[a]/Math.max(...Object.values(agencyStats),1)*100)}%`}}/>)}</div>
      <div className="kpi-foot">{agencies.filter(a=>rows.some(r=>r.a.agency===a)).join(' · ') || '투입 기관 없음'}</div></article>
    <article className="kpi warning-kpi"><div className="kpi-label"><span className="kpi-icon amber"><Icon name="clock" size={17}/></span>종료 임박 인력</div>
      <div className="kpi-value">{exp}<small>명</small></div><span className="warning-kpi-art" aria-hidden="true"><Icon name="alert" size={37}/></span>
      <div className="kpi-foot"><span className="amber small-dot"/>30일 이내 종료 예정</div></article>
  </section>
}
