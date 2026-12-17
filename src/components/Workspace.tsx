import { useEffect, useMemo, useState } from 'react'
import { Person, categoryTab, tabCategory, WorkspaceUser } from '../types'
import { basePeople, initialFilters, visiblePeople, monthMatch } from '../model'
import { useWorkspace } from '../lib/useWorkspace'
import Header from './Header'
import Sidebar from './Sidebar'
import Dashboard from './Dashboard'
import { FilterModal } from './Filters'
import { Modal } from './Modal'
import { Icon } from './Icon'
import PersonForm from './personnel/PersonForm'
import PersonDetail from './personnel/PersonDetail'
import AccountMenu from './auth/AccountMenu'
import Accounts from './admin/Accounts'
import SharedAssignments from './SharedAssignments'
import ProjectForm, { type SavedProject } from './projects/ProjectForm'
import KosaImport from './kosa/KosaImport'

type Screen = 'dashboard'|'form'|'project'|'kosa'
const titles: Record<Screen,string> = {dashboard:'인력 운영 대시보드',form:'인력 등록',project:'사업 등록',kosa:'KOSA 경력증명서 인식'}

export default function Workspace({user,onLogout}:{user:WorkspaceUser;onLogout:(s?:string)=>void}) {
  const store=useWorkspace(user)
  const {filters}=store
  const [screen,setScreen]=useState<Screen>('dashboard')
  const [editing,setEditing]=useState<Person|null>(null)
  const [kosaTarget,setKosaTarget]=useState<Person|null>(null)
  const [selected,setSelected]=useState<number|null>(null)
  const [dialog,setDialog]=useState<''|'filter'|'help'|'accounts'|'user'>('')
  const [mobile,setMobile]=useState(false)
  const category=tabCategory(filters.business)   // the 분야 of the open tab
  const canEdit=user.role==='admin' || filters.department===user.department
  const detail=store.people.find(p=>p.id===selected)
  const base=useMemo(()=>{
    const byTab=store.people.filter(p=>!p.assignments.length||p.assignments.some(a=>a.category===category))
      .map(p=>({...p,assignments:p.assignments.filter(a=>a.category===category)}))
    return basePeople(byTab,filters)
  },[store.people,filters,category])
  const visible=useMemo(()=>visiblePeople(base,filters),[base,filters])
  const departments=[...new Set([...store.departments,...store.people.map(p=>p.department)])].filter(Boolean)
  useEffect(()=>{document.title=`${screen==='form'&&editing?'인력 수정':titles[screen]} | WorkBase`},[screen,editing])
  const dashboard=()=>{setScreen('dashboard');setMobile(false);setEditing(null)}
  const form=(p:Person|null=null)=>{
    if(!canEdit || p?.restricted)return
    setEditing(p);setScreen('form');setSelected(null);setMobile(false);window.scrollTo({top:0})
  }
  const select=(id:number)=>{setSelected(id);setMobile(false)}
  const open=(next:Screen)=>{
    if(!canEdit)return
    setScreen(next);setEditing(null);setSelected(null);setMobile(false);window.scrollTo({top:0})
  }
  const kosa=(p:Person|null=null)=>{if(!p?.restricted){setKosaTarget(p);open('kosa')}}
  const projectSaved=(saved:Person[],info:SavedProject)=>{
    store.absorb(saved,`‘${info.project}’ 사업에 ${saved.length}명의 투입이 등록되었습니다.`)
    const inside=info.start.slice(0,7)<=filters.month && info.end.slice(0,7)>=filters.month
    store.change({...initialFilters,month:inside?filters.month:info.start.slice(0,7),
      business:categoryTab(info.category),
      department:saved.every(p=>p.department===filters.department)?filters.department:''})
    dashboard();window.scrollTo({top:0})
  }
  const kosaApplied=(saved:Person,created:boolean)=>{
    store.absorb([saved],`${saved.name} 님의 KOSA 경력증명서를 반영했습니다. 기술등급 ${saved.kosa?.grade??'미확인'}`)
    if(created)void store.refreshDepartments()
    dashboard();setSelected(saved.id);window.scrollTo({top:0})
  }
  const save=async(p:Person)=>{
    const saved=await store.save(p)
    const matches=saved.assignments.filter(a=>a.category===category)
    const a=matches.find(a=>monthMatch(a,filters.month))||matches[0]||saved.assignments[0]
    const month=!a||monthMatch(a,filters.month)?filters.month:a.start.slice(0,7)
    const business=a?categoryTab(a.category):filters.business
    store.change({...initialFilters,month,business,department:filters.department?saved.department:''})
    dashboard();window.scrollTo({top:0})
  }
  return <div className="workspace-app"><a className="skip-link" href="#main-content">본문 바로가기</a>
    <Header screen={screen} onDashboard={dashboard} onForm={()=>form()} onProject={()=>open('project')} onKosa={()=>kosa()}
      onMenu={()=>setMobile(!mobile)}
      ready={store.ready} user={user} onAccount={()=>setDialog('user')} onAccounts={()=>setDialog('accounts')} canEdit={canEdit}/>
    <div className="workspace-body"><Sidebar people={visible} filters={filters} onChange={store.change}
      onFilter={()=>{setDialog('filter');setMobile(false)}} onSelect={select} onHelp={()=>{setDialog('help');setMobile(false)}}
      open={mobile} onClose={()=>setMobile(false)} loading={store.loading}/>
      <main id="main-content" className="main-area">{store.loading?<div className="page-state" role="status">
        <span className="loader"/>인력 정보를 불러오고 있습니다.</div>:store.error?<div className="page-state" role="alert">
        <Icon name="alert" size={28}/><h2>데이터 연결을 확인해 주세요</h2><p>{store.error}</p>
        <button className="outline-btn" onClick={store.reload}>다시 불러오기</button></div>:screen==='form'&&canEdit?
        <PersonForm key={editing?.id||'new'} person={editing} onSave={save} onCancel={dashboard}
          lockedDepartment={user.role==='department'?user.department:undefined} onKosa={()=>kosa(editing)}
          initialCategory={category} defaultDepartment={filters.department}/>:screen==='project'&&canEdit?
        <ProjectForm people={store.people} initialCategory={category} onSaved={projectSaved} onCancel={dashboard}/>:
        screen==='kosa'&&canEdit?<KosaImport key={kosaTarget?.id??'any'} people={store.people} user={user}
          departments={departments} target={kosaTarget} onApplied={kosaApplied} onCancel={dashboard}/>:<Dashboard people={visible} base={base}
          filters={filters} onChange={store.change} onSelect={select} onForm={()=>form()} user={user} departments={departments}
          canEdit={canEdit} hasSample={store.people.some(p=>p.isSample)}/>}</main></div>
    {dialog==='filter'&&<FilterModal people={store.people.filter(p=>!filters.department||p.department===filters.department)}
      filters={filters} onChange={store.change} onClose={()=>setDialog('')}/>}
    {detail&&(detail.restricted?<SharedAssignments person={{...detail,assignments:detail.assignments.filter(a=>a.category===category)}}
      month={filters.chartMonth||filters.month} onClose={()=>setSelected(null)}/>:
      <PersonDetail person={detail} onClose={()=>setSelected(null)} onEdit={()=>form(detail)}
        onKosa={canEdit?()=>kosa(detail):undefined}/>)}
    {dialog==='user'&&<AccountMenu user={user} onClose={()=>setDialog('')} onAccounts={()=>setDialog('accounts')} onLogout={onLogout}/>}
    {dialog==='accounts'&&user.role==='admin'&&<Accounts departments={departments} onClose={()=>{setDialog('');void store.refreshDepartments()}}/>}
    {dialog==='help'&&<Modal title="워크스페이스 가이드" description="인력 정보와 월별 투입량을 한곳에서 관리하세요."
      onClose={()=>setDialog('')}><div className="guide-list">{[
        ['users','인력 조회','이름 또는 사번으로 검색하세요. 내 부서의 인력을 선택하면 직책·사번·전체 경력 이력을 확인할 수 있습니다.'],
        ['chart','월별 투입 현황','분야(SI 사업·연구과제) 탭으로 구분해 기관(서울시·NIA·기타)별로 조회합니다. 차트 막대를 선택하면 해당 월과 기관으로 목록과 표가 좁혀집니다.'],
        ['layers','투입률 관리','인력 한 명의 월간 합계는 모든 분야·기관의 과제를 합해 최대 100%입니다. 월별 조정값은 기본 M/M보다 우선합니다.'],
        ['briefcase','사업 등록','분야와 기관, 사업 기간과 투입 인력을 한 번에 등록합니다. 이름을 입력하면 등록된 인력을 추천하고, 선택하면 M/M을 제외한 인력 정보가 자동으로 채워집니다.'],
        ['file','KOSA 경력증명서','스캔한 경력증명서 PDF를 인식해 경력과 기술등급(초급·중급·고급·특급)을 반영합니다. 인식 결과는 원본과 대조한 뒤 반영되며 원본 PDF는 저장하지 않습니다.'],
      ].map(([icon,title,text])=><div key={title}><span><Icon name={icon}/></span><section><h3>{title}</h3><p>{text}</p></section></div>)}</div>
      <button className="primary-btn guide-done" onClick={()=>setDialog('')}>확인</button></Modal>}
    {store.notice&&<div className="toast" role="status"><Icon name="check" size={17}/>{store.notice}
      <button aria-label="알림 닫기" onClick={()=>store.setNotice('')}><Icon name="close" size={14}/></button></div>}
  </div>
}
