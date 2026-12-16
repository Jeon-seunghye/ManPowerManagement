import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { Filters, Person, WorkspaceUser, tabAgencies } from '../types'
import { initialFilters } from '../model'
export function useWorkspace(user:WorkspaceUser) {
  const [people,setPeople] = useState<Person[]>([])
  const [departments,setDepartments] = useState<string[]>([])
  const [filters,setFilters] = useState<Filters>(initialFilters)
  const [loading,setLoading] = useState(true)
  const [error,setError] = useState('')
  const [notice,setNotice] = useState('')
  const [ready,setReady] = useState(false)
  const [retry,setRetry] = useState(0)
  const timer = useRef<ReturnType<typeof setTimeout>>()
  const queue = useRef<Promise<void>>(Promise.resolve())
  const filterRef = useRef(filters)
  const enqueue = useCallback((f:Filters) => {
    queue.current=queue.current.then(async()=>{
      try {
        const r = await api('filters',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(f),keepalive:true})
        if (!r.ok) throw new Error()
      } catch {setNotice('필터를 저장하지 못했습니다. 연결을 확인해 주세요.')}
    })
  },[])
  useEffect(()=>{
    let alive = true
    setLoading(true);setError('');setReady(false)
    Promise.all([api('people'),api('filters'),api('departments')]).then(async([pr,fr,dr])=>{
      if(!pr.ok || !fr.ok || !dr.ok)throw new Error()
      const [list,stored,depts] = await Promise.all([pr.json(),fr.json(),dr.json()])
      if(!Array.isArray(list))throw new Error()
      if(!alive)return
      const saved = {...initialFilters}
      for (const key of Object.keys(saved) as (keyof Filters)[]) {
        if(typeof stored?.[key]==='string')saved[key]=stored[key]
      }
      if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(saved.month))saved.month=initialFilters.month
      if(user.role==='department')saved.department=user.department
      saved.business=saved.business==='research'?'research':'si'
      const allowed=tabAgencies[saved.business==='research'?'research':'si']
      if(!allowed.some(a=>a===saved.agency))saved.agency=''
      if(!allowed.some(a=>a===saved.chartAgency)){saved.chartMonth='';saved.chartAgency=''}
      if(user.role==='department' && stored.department!==user.department){
        saved.company='';saved.search='';saved.agency='';saved.from='';saved.to='';saved.chartMonth='';saved.chartAgency=''
      }
      setDepartments(Array.isArray(depts)?depts:[])
      setPeople(list.map((p:Person)=>({...p,careers:p.careers??[],employeeId:p.employeeId??'',
        company:p.company??'',position:p.position??'',certificateStatus:p.certificateStatus??'',
        restricted:user.role!=='admin' && p.department!==user.department})))
      setFilters(saved);filterRef.current=saved;setReady(true)
    }).catch(()=>{if(alive)setError('인력 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.')})
      .finally(()=>{if(alive)setLoading(false)})
    return ()=>{alive=false}
  },[retry,user])
  const change = useCallback((v:Partial<Filters>)=>{
    const next = {...filterRef.current,...v}
    filterRef.current=next;setFilters(next)
    clearTimeout(timer.current)
    timer.current=setTimeout(()=>{enqueue(next);timer.current=undefined},120)
  },[enqueue])
  useEffect(()=>{
    const flush=()=>{
      if(!timer.current)return
      clearTimeout(timer.current);timer.current=undefined
      void api('filters',{method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(filterRef.current),keepalive:true}).catch(()=>{})
    }
    window.addEventListener('pagehide',flush)
    return ()=>{window.removeEventListener('pagehide',flush);clearTimeout(timer.current)}
  },[])
  useEffect(()=>{if(notice){const t=setTimeout(()=>setNotice(''),4600);return ()=>clearTimeout(t)}},[notice])
  async function save(p:Person) {
    if (people.some(x=>x.id!==p.id && x.employeeId.trim().toLowerCase()===p.employeeId.trim().toLowerCase())) {
      throw new Error('이미 사용 중인 사번입니다. 다른 사번을 입력해 주세요.')
    }
    let r:Response
    try {r=await api(p.id ? `people/${p.id}`:'people',{
      method:p.id?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(p),
    })}catch{throw new Error('저장할 수 없습니다. 연결 상태를 확인해 주세요.')}
    let body
    try{body=await r.json()}catch{throw new Error('저장 결과를 확인할 수 없습니다. 새로고침 후 확인해 주세요.')}
    if(!r.ok)throw new Error(typeof body.detail==='string'?body.detail:'입력 내용을 다시 확인해 주세요.')
    const entry = body as Person
    setPeople(old=>p.id?old.map(v=>v.id===p.id?entry:v):[entry,...old])
    setNotice(`${p.name} 님의 인력 정보가 ${p.id ? '수정' : '등록'}되었습니다.`)
    return entry
  }
  // Records the server returned after a project registration or a certificate was applied.
  const absorb=(entries:Person[],message:string)=>{
    setPeople(old=>{
      const known=new Set(old.map(p=>p.id))
      const fresh=new Map(entries.map(p=>[p.id,p]))
      return [...entries.filter(p=>!known.has(p.id)),...old.map(p=>fresh.get(p.id)??p)]
    })
    setNotice(message)
  }
  const refreshDepartments=async()=>{
    try{const r=await api('departments');if(!r.ok)throw new Error();setDepartments(await r.json())}
    catch{setNotice('부서 목록을 갱신하지 못했습니다. 새로고침 후 확인해 주세요.')}
  }
  return {people,departments,refreshDepartments,filters,loading,error,ready,notice,setNotice,change,save,absorb,reload:()=>setRetry(x=>x+1)}
}
