import { BrandMark, Icon } from './Icon'
import { WorkspaceUser } from '../types'
export default function Header({screen,onDashboard,onForm,onProject,onKosa,onMenu,ready,user,onAccount,onAccounts,canEdit}:{
  screen:'dashboard'|'form'|'project'|'kosa';onDashboard:()=>void;onForm:()=>void;onProject:()=>void;onKosa:()=>void;
  onMenu:()=>void;ready:boolean;
  user:WorkspaceUser;onAccount:()=>void;onAccounts:()=>void;canEdit:boolean
}) {
  return <header className="topbar"><button className="mobile-only icon-btn" aria-label="인력 목록 열기" onClick={onMenu}>
    <Icon name="menu"/></button><button className="brand" onClick={onDashboard} aria-label="WorkBase 대시보드">
    <BrandMark/><b>WorkBase</b><span className="brand-descriptor">인력관리 시스템</span></button>
    <nav aria-label="주요 메뉴"><button className={screen==='dashboard' ? 'active':''} onClick={onDashboard} aria-label="대시보드" title="대시보드">
      <Icon name="grid" size={16}/><span>대시보드</span></button>{canEdit&&<><button className={screen==='form'?'active':''} onClick={onForm} aria-label="인력 등록" title="인력 등록">
      <Icon name="userPlus" size={17}/><span>인력 등록</span></button>
      <button className={screen==='project'?'active':''} onClick={onProject} aria-label="사업 등록" title="사업 등록"><Icon name="briefcase" size={16}/><span>사업 등록</span></button>
      <button className={screen==='kosa'?'active':''} onClick={onKosa} aria-label="KOSA 인식" title="KOSA 인식"><Icon name="file" size={16}/><span>KOSA 인식</span></button></>}
      {user.role==='admin'&&<button className="account-nav" onClick={onAccounts} aria-label="계정 관리" title="계정 관리"><Icon name="shield" size={15}/><span>계정 관리</span></button>}
    </nav><div className="header-right session-tools"><span className="connection"><i className={ready?'online-dot':'waiting-dot'}/>
      {ready?'시스템 정상':'연결 확인 중'}</span><span className="header-separator"/>
      <button className="session-account" aria-label="내 계정 열기" onClick={onAccount}>
        <span className="admin-avatar"><Icon name="user" size={16}/></span>
        <span className="admin-label">{user.role==='admin'?'관리자':user.department}</span><Icon name="down" size={12}/></button></div>
  </header>
}
