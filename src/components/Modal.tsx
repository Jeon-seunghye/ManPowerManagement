import { useEffect, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { Icon } from './Icon'

export function Modal({ title, description, onClose, children, className = '' }: {
  title: string; description?: string; onClose: () => void; children: ReactNode; className?: string
}) {
  const id = useId()
  const ref = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    const prev = document.activeElement as HTMLElement
    const old = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    ref.current?.focus()
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeRef.current()
      if (e.key !== 'Tab') return
      const items = ref.current?.querySelectorAll<HTMLElement>(
        'button:not(:disabled),input,select,textarea,[tabindex="0"]')
      if (!items?.length) return
      const first = items[0]
      const last = items[items.length - 1]
      if (e.shiftKey && (document.activeElement === first || document.activeElement === ref.current)) {
        e.preventDefault(); last.focus()
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault(); first.focus()
      }
    }
    window.addEventListener('keydown', key)
    return () => {
      window.removeEventListener('keydown',key)
      document.body.style.overflow = old
      prev?.focus()
    }
  }, [])
  return <div className="modal-scrim" onMouseDown={e => { if (e.target === e.currentTarget) onClose() }}>
    <div role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} ref={ref} className={`modal ${className}`}>
      <div className="modal-heading"><div><div className="eyebrow">WORKSPACE</div><h2 id={id}>{title}</h2></div>
        <button className="icon-btn" aria-label="닫기" onClick={onClose}><Icon name="close"/></button></div>
      {description && <p className="modal-description">{description}</p>}
      {children}
    </div>
  </div>
}
