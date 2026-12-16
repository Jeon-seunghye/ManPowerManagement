import { useEffect, useId, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../../lib/api'
import { Icon } from '../Icon'
import { Modal } from '../Modal'
import './accounts.css'
type User = {id: number; username: string; role: 'admin' | 'department'; department: string; active: boolean}
type Action = {kind: 'status' | 'reset'; user: User}
const json = (method: 'POST' | 'PATCH', body: object): RequestInit => ({
  method, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
})
async function checked(response: Response, fallback: string) {
  if (response.ok) return response
  if (response.status === 401) throw new Error('로그인 세션이 만료되었습니다. 다시 로그인해 주세요.')
  if (response.status === 403) throw new Error('관리자만 부서 계정을 관리할 수 있습니다.')
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === 'string') throw new Error(body.detail)
  if (Array.isArray(body?.detail)) {
    const location = body.detail[0]?.loc
    const field = Array.isArray(location) ? location[location.length - 1] : undefined
    const labels: Record<string, string> = {username: '아이디', department: '부서', password: '비밀번호'}
    if (typeof field === 'string' && Object.prototype.hasOwnProperty.call(labels, field)) {
      throw new Error(`${labels[field]} 입력 조건을 확인해 주세요.`)
    }
  }
  throw new Error(fallback)
}
async function getAccounts(signal?: AbortSignal): Promise<User[]> {
  const response = await checked(await api('accounts', {signal}), '부서 계정 목록을 불러오지 못했습니다.')
  const users: User[] = await response.json()
  return users.filter(u => u.role === 'department')
    .sort((a, b) => a.department.localeCompare(b.department, 'ko') || a.username.localeCompare(b.username, 'ko'))
}
const message = (err: unknown, fallback: string) => err instanceof Error && !(err instanceof TypeError) ? err.message : fallback
export default function Accounts({departments, onClose}: {departments: string[]; onClose: () => void}) {
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [version, setVersion] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [username, setUsername] = useState('')
  const [department, setDepartment] = useState('')
  const [password, setPassword] = useState('')
  const [action, setAction] = useState<Action | null>(null)
  const [newPassword, setNewPassword] = useState('')
  const pending = useRef(false)
  const actionTitle = useRef<HTMLHeadingElement>(null)
  const returnFocus = useRef<HTMLButtonElement>(null)
  const accountListHeading = useRef<HTMLHeadingElement>(null)
  const formId = useId()
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setLoadError('')
    getAccounts(controller.signal).then(result => {
      if (!controller.signal.aborted) setUsers(result)
    }).catch(err => {
      if (!controller.signal.aborted) setLoadError(message(err, '부서 계정 목록을 불러오지 못했습니다.'))
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [version])
  useEffect(() => { if (action) actionTitle.current?.focus() }, [action])
  async function submit(request: () => Promise<Response>, success: string, after: () => void) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await checked(await request(), '변경 사항을 저장하지 못했습니다.')
      after()
      setNotice(success)
      setLoading(true)
      setVersion(v => v + 1)
      accountListHeading.current?.focus()
    } catch (err) {
      setError(message(err, '서버에 연결하지 못했습니다. 다시 시도해 주세요.'))
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  function create(e: FormEvent) {
    e.preventDefault()
    if (loading || loadError || pending.current) return
    if (!username.trim() || !department.trim()) {
      setError('공백이 아닌 아이디와 부서명을 입력해 주세요.')
      return
    }
    void submit(() => api('accounts', json('POST', {username: username.trim(), department: department.trim(), password})),
      '부서 계정을 발급했습니다.', () => { setUsername(''); setDepartment(''); setPassword('') })
  }
  function startAction(next: Action, trigger: HTMLButtonElement) {
    returnFocus.current = trigger
    setAction(next)
    setNewPassword('')
    setError('')
    setNotice('')
  }
  function closeAction() {
    setAction(null)
    setNewPassword('')
    setError('')
    requestAnimationFrame(() => returnFocus.current?.focus())
  }
  function update(e: FormEvent) {
    e.preventDefault()
    if (!action) return
    const {kind, user} = action
    const body = kind === 'reset' ? {password: newPassword} : {active: !user.active}
    const success = kind === 'reset' ? '비밀번호를 재설정했습니다.' : user.active ? '계정을 비활성화했습니다.' : '계정을 활성화했습니다.'
    void submit(() => api(`accounts/${user.id}`, json('PATCH', body)), success, () => {
      setAction(null)
      setNewPassword('')
    })
  }
  const options = [...new Set([...departments, ...users.map(u => u.department)].filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ko'))
  const passwordHint = '10자 이상의 비밀번호를 설정해 주세요.'
  return <Modal className="accounts-modal" title="부서 계정 관리" onClose={() => { if (!pending.current) onClose() }}
    description="부서 계정은 소속 부서의 인력만 관리하며, 다른 부서의 투입 현황은 읽기 전용으로 확인할 수 있습니다.">
    {action ? <form className="accounts-box" onSubmit={update}>
      <h3 ref={actionTitle} tabIndex={-1}>
        {action.kind === 'reset' ? '비밀번호 재설정' : action.user.active ? '계정 비활성화 확인' : '계정 활성화 확인'}
      </h3>
      <p className="accounts-copy"><b>{action.user.username}</b> · {action.user.department}</p>
      {action.kind === 'reset' ? <label className="accounts-field">새 비밀번호
        <input type="password" value={newPassword} autoComplete="new-password" required minLength={10} maxLength={256}
          readOnly={busy} aria-describedby={`${formId}-password-note`} onChange={e => setNewPassword(e.target.value)}/>
        <small id={`${formId}-password-note`}>{passwordHint}</small>
      </label> : <p className="accounts-copy">{action.user.active ? '이 계정으로 더 이상 로그인할 수 없습니다.' : '이 계정으로 다시 로그인할 수 있습니다.'}</p>}
      {error && <p className="error-msg" role="alert">{error}</p>}
      <div className="accounts-actions"><button type="button" className="outline-btn" disabled={busy} onClick={closeAction}>취소</button>
        <button className={action.kind === 'status' && action.user.active ? 'outline-btn accounts-danger' : 'primary-btn'} disabled={busy}>
          {busy ? '저장 중…' : action.kind === 'reset' ? '비밀번호 저장' : action.user.active ? '비활성화' : '활성화'}</button></div>
    </form> : <form className="accounts-box" onSubmit={create}>
      <div className="accounts-section-title"><Icon name="userPlus" size={16}/><h3>부서 계정 발급</h3></div>
      <div className="accounts-grid">
        <label className="accounts-field">아이디<input type="text" value={username} autoComplete="off" autoCapitalize="none" spellCheck={false}
          required readOnly={busy} minLength={2} maxLength={64} placeholder="부서 계정 아이디" onChange={e => setUsername(e.target.value)}/></label>
        <label className="accounts-field">부서<input type="text" value={department} list={`${formId}-departments`} autoComplete="off"
          required readOnly={busy} maxLength={100} placeholder="부서 선택 또는 입력" onChange={e => setDepartment(e.target.value)}/>
          <datalist id={`${formId}-departments`}>{options.map(d => <option value={d} key={d}/>)}</datalist>
        </label>
        <label className="accounts-field accounts-password">초기 비밀번호
          <input type="password" value={password} autoComplete="new-password" required minLength={10} maxLength={256} readOnly={busy}
            aria-describedby={`${formId}-password-note`} onChange={e => setPassword(e.target.value)}/>
          <small id={`${formId}-password-note`}>{passwordHint}</small></label>
      </div>
      {error && <p className="error-msg" role="alert">{error}</p>}
      <div className="accounts-actions"><button className="primary-btn" disabled={busy || loading || !!loadError}>
        <Icon name="plus" size={15}/>{busy ? '발급 중…' : '계정 발급'}</button></div>
    </form>}
    <div role="status">{notice && <p className="accounts-notice"><Icon name="check" size={15}/>{notice}</p>}</div>
    <section className="accounts-directory" aria-labelledby={`${formId}-title`} aria-busy={loading}>
      <div className="accounts-section-title"><Icon name="users" size={16}/><h3 id={`${formId}-title`} tabIndex={-1} ref={accountListHeading}>등록된 부서 계정</h3>
        {!loading && !loadError && <span className="counter">{users.length}</span>}</div>
      {loading ? <p className="accounts-empty" role="status">계정 목록을 불러오는 중…</p> : loadError ?
        <div className="accounts-empty"><p className="error-msg" role="alert">{loadError}</p>
          <button type="button" className="outline-btn" onClick={() => setVersion(v => v + 1)}>다시 불러오기</button></div> :
        users.length === 0 ? <p className="accounts-empty">등록된 부서 계정이 없습니다.</p> :
        <ul className="accounts-list">{users.map(user => <li key={user.id} className="accounts-row">
          <div className="accounts-identity"><strong>{user.username}</strong><span>{user.department}</span></div>
          <span className={`accounts-status ${user.active ? 'is-active' : ''}`}><i/>{user.active ? '활성' : '비활성'}</span>
          <div className="accounts-row-actions">
            <button type="button" className="outline-btn" disabled={busy || !!action} aria-label={`${user.username} 비밀번호 재설정`}
              onClick={e => startAction({kind: 'reset', user}, e.currentTarget)}>비밀번호 재설정</button>
            <button type="button" className="outline-btn" disabled={busy || !!action} aria-label={`${user.username} ${user.active ? '비활성화' : '활성화'}`}
              onClick={e => startAction({kind: 'status', user}, e.currentTarget)}>{user.active ? '비활성화' : '활성화'}</button>
          </div>
        </li>)}</ul>}
    </section>
  </Modal>
}
