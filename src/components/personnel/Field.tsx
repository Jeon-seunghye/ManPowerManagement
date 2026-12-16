import { useId } from 'react'
export default function Field({label,value,onChange,type='text',hint='',error,disabled=false,required=false,min,max,step}: {
  label: string; value: string | number; onChange: (v:string)=>void; type?: string; hint?: string;
  error?: string; disabled?: boolean; required?: boolean; min?: string|number; max?: string|number; step?: number
}) {
  const id=useId()
  return <label className={`pf-field ${disabled?'is-off':''}`} htmlFor={id}>
    <span className="pf-label">{label} {required && <em>*</em>}</span>
    <input id={id} className="pf-input" value={Number.isNaN(value) ? '' : value} type={type}
      onChange={e=>onChange(e.target.value)} placeholder={hint} disabled={disabled} maxLength={200}
      min={min} max={max} step={step} aria-required={required} aria-invalid={!!error}
      aria-describedby={error?`${id}-error`:undefined}/>
    {error&&<small id={`${id}-error`} className="pf-inline-error">{error}</small>}
  </label>
}
