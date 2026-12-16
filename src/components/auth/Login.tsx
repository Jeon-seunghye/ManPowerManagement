import { useEffect, useState } from 'react'
import { WorkspaceUser } from '../../types'
import { api } from '../../lib/api'
import { BrandMark, Icon } from '../Icon'
import { Modal } from '../Modal'
import SystemArt from './SystemArt'
import LoginCard from './LoginCard'
import './login.css'
const modules=[
  ['users','01','인력 통합 관리','소속·경력·배정 정보를 한곳에서 관리합니다.'],
  ['layers','02','사업별 워크스페이스','SI 사업과 연구과제 현황을 구분해 살펴봅니다.'],
  ['chart','03','월별 투입률 분석','기관별 M/M과 잔여 투입률을 확인합니다.'],
]
export default function Login({onLogin,notice}:{onLogin:(u:WorkspaceUser)=>void;notice:string}){
  const [help,setHelp]=useState<'account'|'guide'|null>(null)
  const [status,setStatus]=useState<'loading'|'ok'|'offline'>('loading')
  useEffect(()=>{
    document.title='워크스페이스 로그인 | WorkBase'
    let alive=true
    api('health').then(r=>r.ok?r.json():null).then(b=>{if(alive)setStatus(b?.ok?'ok':'offline')})
      .catch(()=>{if(alive)setStatus('offline')})
    return ()=>{alive=false}
  },[])
  return <div className="portal"><header className="portal-header"><div className="portal-header-inner">
    <div className="brand portal-brand"><BrandMark/><b>WorkBase</b><span className="brand-descriptor">인력관리 시스템</span></div>
    <div className="portal-header-right"><span className="portal-health"><i className={status==='ok'?'online-dot':'waiting-dot'}/>
      {status==='ok'?'시스템 정상':status==='loading'?'연결 확인 중':'연결 확인 필요'}</span>
      <span className="header-separator"/><button onClick={()=>setHelp('guide')}><Icon name="book" size={15}/>이용 가이드</button></div>
  </div></header>
  <main className="portal-main"><div className="portal-stage">
    <section className="portal-hero" aria-labelledby="portal-title">
      <div className="portal-kicker"><span/>WORKFORCE MANAGEMENT</div>
      <h1 id="portal-title">인력 운영의 중심,<br/><strong>WorkBase<span>.</span></strong></h1>
      <p className="portal-lede">부서별 인력과 사업별 투입 현황을 한눈에.<br/>체계적인 인력 운영을 위한 통합 워크스페이스입니다.</p>
      <div className="art-frame"><SystemArt/><div className="diagram-caption"><i/>WORKSPACE ARCHITECTURE<span>FIG. 01</span></div></div>
    </section>
    <LoginCard onLogin={onLogin} onHelp={()=>setHelp('account')} notice={notice}/>
  </div>
  <section className="portal-modules" aria-label="워크스페이스 기능"><div className="module-rule"><span>WORKSPACE MODULES</span><i/></div>
    <div className="module-grid">{modules.map(([icon,n,label,desc])=><article className="module-card" key={n}>
      <span className={`module-icon module-${n}`}><Icon name={icon} size={20}/></span>
      <div><h3>{label}</h3><p>{desc}</p></div><span className="module-id">{n}</span>
    </article>)}</div>
  </section></main>
  <footer className="portal-footer"><div><span>© {new Date().getFullYear()} WorkBase</span><i/>Workforce Management System</div>
    <span><Icon name="shield" size={12}/>보안 워크스페이스</span></footer>
  {help&&<Modal title={help==='account'?'계정 도움말':'워크스페이스 이용 가이드'}
    description={help==='account'?'부서 계정의 발급과 비밀번호 관리는 시스템 관리자가 담당합니다.':'발급받은 계정으로 로그인한 뒤 부서와 사업을 선택하세요.'}
    onClose={()=>setHelp(null)}><div className="guide-list">
    {(help==='account'?[
      ['key','계정 발급','소속 부서명과 사용할 아이디를 시스템 관리자에게 알려 주세요. 관리자가 계정 관리에서 부서 계정을 발급합니다.'],
      ['lock','비밀번호를 잊으셨나요?','시스템 관리자에게 새 비밀번호 설정을 요청하세요. 기존 비밀번호를 조회하거나 복구하는 기능은 제공하지 않습니다.']
    ]:[['layers','사업별 조회','SI 사업 탭에서 서울시·NIA 투입을, 연구과제 탭에서 연구 인력의 배정을 확인합니다.'],
      ['users','부서별 권한','소속 부서의 인력을 등록·수정할 수 있습니다. 다른 부서의 투입 현황은 읽기 전용으로 제공됩니다.'],
      ['chart','월별 투입률','1 M/M은 한 달 100% 투입입니다. 한 사람의 모든 사업을 합한 월별 투입률은 100% 이내여야 합니다.']])
      .map(([icon,title,text])=><div key={title}><span><Icon name={icon}/></span><section><h3>{title}</h3><p>{text}</p></section></div>)}</div>
    <button className="primary-btn guide-done" onClick={()=>setHelp(null)}>확인</button></Modal>}
  </div>
}
