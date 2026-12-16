import { useCallback, useEffect, useState } from 'react'
import { WorkspaceUser } from './types'
import { api } from './lib/api'
import Login from './components/auth/Login'
import Workspace from './components/Workspace'
import './index.css'
import './dashboard.css'
import './responsive.css'
import './access.css'
export default function App() {
  const [user,setUser]=useState<WorkspaceUser|null>(null)
  const [loading,setLoading]=useState(true)
  const [notice,setNotice]=useState('')
  const logout=useCallback((message='')=>{setUser(null);setNotice(message)},[])
  useEffect(()=>{
    const ctrl=new AbortController()
    api('auth/session',{signal:ctrl.signal}).then(async r=>{
      if(r.ok){const {user:u}=await r.json();if(!ctrl.signal.aborted && u?.id)setUser(u)}
    }).catch(()=>{}).finally(()=>{if(!ctrl.signal.aborted)setLoading(false)})
    return ()=>ctrl.abort()
  },[])
  useEffect(()=>{
    if(!user)return
    const expired=()=>logout('로그인 세션이 종료되었습니다. 다시 로그인해 주세요.')
    let alive=true
    const verify=async()=>{
      if(document.visibilityState!=='visible')return
      try{const r=await api('auth/me');if(!alive)return
        if(r.status===401){expired();return}
        if(r.ok){const u=await r.json();if(alive && u.id!==user.id)location.reload()}
      }catch{/* Transient connectivity loss does not discard a draft. */}
    }
    const timer=setInterval(verify,45000)
    window.addEventListener('workspace-session-ended',expired)
    document.addEventListener('visibilitychange',verify)
    return ()=>{alive=false;clearInterval(timer);window.removeEventListener('workspace-session-ended',expired)
      document.removeEventListener('visibilitychange',verify)}
  },[user,logout])
  if(loading)return <main className="page-state" role="status"><span className="loader"/>로그인 상태를 확인하고 있습니다.</main>
  if(!user)return <Login notice={notice} onLogin={u=>{setNotice('');setUser(u)}}/>
  return <Workspace key={user.id} user={user} onLogout={logout}/>
}
