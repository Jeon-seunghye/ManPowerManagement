import { FormEvent, useState } from 'react'
import { api } from '../../lib/api'
import { WorkspaceUser } from '../../types'
import { Icon } from '../Icon'
function savedId() {
  try { return decodeURIComponent(document.cookie.match(/(?:^|; )wb_user_hint=([^;]*)/)?.[1] || '') }
  catch { return '' }
}
export default function LoginCard({onLogin,onHelp,notice}:{
  onLogin:(user:WorkspaceUser)=>void;onHelp:()=>void;notice:string
}) {
  const [username,setUsername]=useState(savedId)
  const [password,setPassword]=useState('')
  const [remember,setRemember]=useState(()=>Boolean(savedId()))
  const [show,setShow]=useState(false)
  const [busy,setBusy]=useState(false)
  const [error,setError]=useState('')
  async function submit(e:FormEvent) {
    e.preventDefault()
    if(busy)return
    if(!username.trim() || !password){setError('아이디와 비밀번호를 모두 입력해 주세요.');return}
    setBusy(true);setError('')
    try {
      const res=await api('auth/login',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({username:username.trim(),password})})
      const body=await res.json()
      if(!res.ok)throw new Error(typeof body.detail==='string'?body.detail:'로그인할 수 없습니다. 입력 정보를 확인해 주세요.')
      if(!body.id || !['admin','department'].includes(body.role))throw new Error('계정 정보를 확인할 수 없습니다.')
      document.cookie=`wb_user_hint=${remember?encodeURIComponent(username.trim()):''}; Path=${import.meta.env.BASE_URL}; Max-Age=${remember?2592000:0}; SameSite=Lax`
      onLogin(body)
    }catch(e){setError(e instanceof Error && !(e instanceof SyntaxError || e instanceof TypeError)?e.message:'서버에 연결할 수 없습니다. 잠시 후 다시 시도해 주세요.')}
    finally{setBusy(false)}
  }
  return <section className="access-card" aria-labelledby="access-title">
    <div className="access-card-top"><span className="access-glyph"><Icon name="lock" size={22}/></span>
      <span className="secure-label"><i/>SECURE ACCESS</span></div>
    <h2 id="access-title">워크스페이스 로그인</h2>
    <p className="access-description">관리자가 발급한 계정으로 로그인해 주세요.</p>
    <form onSubmit={submit} className="access-form" noValidate>
      <label htmlFor="login-user">아이디</label>
      <div className="access-field"><Icon name="user" size={17}/>
        <input id="login-user" name="username" autoComplete="username" required maxLength={128}
          placeholder="아이디를 입력하세요" value={username} onChange={e=>{setUsername(e.target.value);setError('')}}/></div>
      <label htmlFor="login-password">비밀번호</label>
      <div className="access-field"><Icon name="lock" size={17}/>
        <input id="login-password" name="password" type={show?'text':'password'} autoComplete="current-password"
          required value={password} placeholder="비밀번호를 입력하세요" maxLength={256}
          onChange={e=>{setPassword(e.target.value);setError('')}}/>
        <button type="button" onClick={()=>setShow(!show)} aria-label={show?'비밀번호 숨기기':'비밀번호 보기'}
          aria-pressed={show}><Icon name={show?'eyeOff':'eye'} size={17}/></button></div>
      <div className="access-options"><label><input type="checkbox" checked={remember}
        onChange={e=>{setRemember(e.target.checked);if(!e.target.checked)document.cookie=`wb_user_hint=; Max-Age=0; Path=${import.meta.env.BASE_URL}; SameSite=Lax`}}/>아이디 기억하기</label>
        <button type="button" onClick={onHelp}>계정 도움말<Icon name="chevronRight" size={12}/></button></div>
      {(error||notice)&&<p className="access-error" role="alert"><Icon name="info" size={14}/>{error||notice}</p>}
      <button type="submit" className="access-submit" disabled={busy}>{busy?'로그인 중…':'로그인'}<Icon name="arrowRight" size={17}/></button>
    </form>
    <div className="access-notice"><Icon name="shield" size={17}/><p>승인된 사용자만 접근할 수 있습니다.<br/>
      <span>부서 계정 발급은 시스템 관리자에게 문의하세요.</span></p></div>
  </section>
}
