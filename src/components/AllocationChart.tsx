import { useState } from 'react'
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from 'recharts'
import { Agency, agencies, Filters, Person, ChangeFilter, tabAgencies } from '../types'
import { monthStats, monthsBefore, monthLabel } from '../model'
import { Icon } from './Icon'
const css = (v:string) => getComputedStyle(document.documentElement).getPropertyValue(v).trim()
export default function AllocationChart({people,filters,onChange}:{people:Person[];filters:Filters;onChange:ChangeFilter}) {
  const [mode,setMode] = useState<'mm'|'count'>('count')
  const shown=tabAgencies[filters.business==='research'?'research':'si']
  const data = Array.from({length:6},(_,i)=>{
    const month = monthsBefore(filters.month,5-i)
    return { month, label:`${+month.slice(5)}월`,...monthStats(people,month,mode) }
  })
  const pick = (m:string,a:Agency) => {
    const same = m === filters.chartMonth && a === filters.chartAgency
    onChange({chartMonth:same?'':m,chartAgency:same?'':a})
  }
  const colors = shown.map(a=>css(`--chart-${agencies.indexOf(a)+1}`))
  return <section className="panel chart-panel" aria-label="기관별 월간 투입 현황">
    <div className="panel-head"><div className="section-title"><Icon name="bars" size={18}/><h2>기관별 투입 현황</h2></div>
      <div className="segmented" aria-label="차트 표시 단위">
        <button className={mode === 'count' ? 'chosen':''} aria-pressed={mode==='count'} onClick={()=>setMode('count')}>인원</button>
        <button className={mode === 'mm' ? 'chosen':''} aria-pressed={mode==='mm'} onClick={()=>setMode('mm')}>M/M</button>
      </div></div>
    <div className="chart-context"><p>최근 6개월 기관별 월간 투입 {mode === 'mm' ? '규모' : '인원'}</p>
      <div className="legend">{shown.map((a,i)=><span key={a}><i style={{background:colors[i]}}/>{a}</span>)}</div></div>
    <div className="axis-unit">{mode === 'mm' ? 'M/M' : '명'}</div>
    <div className="bar-chart" role="group" aria-label="월별 기관 차트. 막대를 클릭하거나 엔터 키로 선택하세요.">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={data} barCategoryGap="17%" barGap={4} margin={{top:5,right:8,bottom:0,left:-22}}>
          <defs>{colors.map((c,i)=><linearGradient key={c} id={`bar-fill-${i}`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor={c} stopOpacity=".96"/><stop offset="100%" stopColor={c} stopOpacity=".62"/>
          </linearGradient>)}</defs>
          <CartesianGrid vertical={false} stroke={css('--color-border-strong')} strokeOpacity={.6} strokeDasharray="3 5"/>
          <XAxis dataKey="label" tickLine={false} axisLine={{stroke:css('--color-border')}}
            tick={{fill:css('--color-muted'),fontSize:11}} tickMargin={9} height={28}/>
          <YAxis tickLine={false} axisLine={false} allowDecimals={mode==='mm'} tickCount={5}
            tick={{fill:css('--color-muted'),fontSize:10,fontFamily:'var(--font-mono)'}}/>
          <Tooltip cursor={{fill:css('--color-surface-2'),opacity:.65}}
            content={({active,payload})=>active && payload?.length ? <div className="chart-tip">
              <b>{monthLabel(payload[0].payload.month)}</b>{payload.map((x,i)=><div key={i}>
                <span><i style={{background:colors[i]}}/>{x.name}</span><strong>{x.value} {mode==='mm'?'M/M':'명'}</strong>
              </div>)}</div>:null}/>
          {shown.map((a,i)=><Bar key={a} name={a} dataKey={a} fill={`url(#bar-fill-${i})`} maxBarSize={24}
            radius={[3,3,0,0]} isAnimationActive={false} onClick={d=>pick(d.month,a)}>
            {data.map(d=><Cell key={d.month} opacity={!filters.chartMonth ||
              (filters.chartMonth===d.month && filters.chartAgency===a) ? 1 : .34}
              tabIndex={0} role="button" aria-label={`${monthLabel(d.month)} ${a} 투입 현황 선택`}
              onKeyDown={e=>{if(e.key==='Enter' || e.key===' '){e.preventDefault();pick(d.month,a)}}}
              style={{cursor:'pointer'}}/>)}
          </Bar>)}
        </BarChart>
      </ResponsiveContainer>
    </div>
    <div className="chart-foot"><Icon name="info" size={12}/>{filters.chartMonth ?
      <><span>{monthLabel(filters.chartMonth)} · {filters.chartAgency} 선택됨</span>
        <button onClick={()=>onChange({chartMonth:'',chartAgency:''})}>선택 해제 <Icon name="close" size={11}/></button></>
      :'막대를 선택하면 해당 월·기관의 인력만 표시됩니다.'}</div>
  </section>
}
