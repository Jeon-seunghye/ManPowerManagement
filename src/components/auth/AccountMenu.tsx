import { FormEvent, useState } from 'react'
import { WorkspaceUser } from '../../types'
import { api } from '../../lib/api'
import { Modal } from '../Modal'
import { Icon } from '../Icon'
export default function AccountMenu({user,onClose,onLogout,onAccounts}:{user:WorkspaceUser;onClose:()=>void;
  onLogout:(message?:string)=>void;onAccounts:()=>void}) {
  const [changing,setChanging]=useState(false)
  const [current,setCurrent]=useState('')
  const [next,setNext]=useState('')
  const [confirm,setConfirm]=useState('')
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  async function logout(){
    setBusy(true);setError('')
    try{const r=await api('auth/logout',{method:'POST'});if(!r.ok && r.status!==401)throw new Error();onLogout()}
    catch{setError('로그아웃하지 못했습니다. 연결 상태를 확인해 주세요.')}
    finally{setBusy(false)}
  }
  async function changePassword(e:FormEvent){
    e.preventDefault();setError('')
    if(!current || next.length<10){setError('현재 비밀번호와 10자 이상의 새 비밀번호를 입력해 주세요.');return}
    if(next!==confirm){setError('새 비밀번호와 확인 값이 일치하지 않습니다.');return}
    if(next===current){setError('현재 비밀번호와 다른 비밀번호를 입력해 주세요.');return}
    setBusy(true)
    try{const r=await api('auth/password',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({currentPassword:current,newPassword:next})})
      if(!r.ok){const b=await r.json();throw new Error(typeof b.detail==='string'?b.detail:'비밀번호를 변경하지 못했습니다.')}
      onLogout('비밀번호가 변경되었습니다. 새 비밀번호로 로그인해 주세요.')
    }catch(e){setError(e instanceof Error && !(e instanceof TypeError)?e.message:'연결을 확인해 주세요.')}
    finally{setBusy(false)}
  }
  return <Modal title={changing?'비밀번호 변경':'내 계정'} description={`${user.username} · ${user.role==='admin'?'시스템 관리자':user.department+' 계정'}`}
    onClose={()=>{if(!busy)onClose()}}>
    {changing?<form className="filter-form" onSubmit={changePassword}>
      <label>현재 비밀번호<input type="password" autoComplete="current-password" value={current} required
        onChange={e=>setCurrent(e.target.value)}/></label>
      <label>새 비밀번호<input type="password" autoComplete="new-password" value={next} minLength={10} maxLength={128}
        required placeholder="10자 이상" onChange={e=>setNext(e.target.value)}/></label>
      <label>새 비밀번호 확인<input type="password" autoComplete="new-password" value={confirm} required
        onChange={e=>setConfirm(e.target.value)}/></label>
      <div className="modal-actions"><button type="button" className="outline-btn" disabled={busy}
        onClick={()=>{setChanging(false);setError('')}}>돌아가기</button><button className="primary-btn" disabled={busy}>{busy?'변경 중…':'변경 저장'}</button></div>
    </form>:<div className="account-actions">
      {user.role==='admin'&&<button onClick={onAccounts}><Icon name="users"/>부서 계정 관리<Icon name="chevronRight" size={14}/></button>}
      {user.role==='admin'&&<button onClick={()=>{setChanging(true);setError('')}}><Icon name="key"/>관리자 비밀번호 변경<Icon name="chevronRight" size={14}/></button>}
      {user.role==='department'&&<p className="account-help">이 계정은 시스템 관리자가 발급했습니다. 비밀번호 변경이 필요하면 관리자에게 문의해 주세요.</p>}
      <button onClick={logout} disabled={busy}><Icon name="logout"/>{busy?'로그아웃 중…':'로그아웃'}</button>
    </div>}
    {error&&<p role="alert" className="error-msg account-error">{error}</p>}
  </Modal>
}
