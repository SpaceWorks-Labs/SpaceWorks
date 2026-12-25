import { t } from "@lingui/core/macro";
import { useEffect, useState, type ReactNode } from 'react'
import { EventTimeInput } from '../../events/EventTimeInput'
import { Field } from '../../../components/ui'

export function SetupText({ label, value, onChange, type = 'text', required = false }: {
  label: string; value: string; onChange: (value: string) => void; type?: string; required?: boolean
}) {
  if (type === 'datetime-local') return <SetupTime label={label} value={value} onChange={onChange} required={required} />
  return <Field label={label}><input className="desk-input min-h-11" type={type} required={required}
    value={value} onChange={event => onChange(event.target.value)} /></Field>
}
/** A time typed on the event's clock; the value going in and out is the instant, so an untouched one stays as saved. */
export function SetupTime({ label, value, onChange, required = false }: { label: string; value: string; onChange: (value: string) => void; required?: boolean }) {
  return <EventTimeInput label={label} required={required} value={value || null} onChange={next => onChange(next ?? '')} />
}
export function Toggle({ children, checked, onChange }: { children: ReactNode; checked: boolean; onChange: (value: boolean) => void }) {
  return <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={checked} onChange={event => onChange(event.target.checked)} />{children}</label>
}
export function ids(value: string) {
  if (!value.trim()) return []
  const result = value.split(',').map(x => Number(x.trim()))
  if (result.some(x => !Number.isSafeInteger(x) || x < 1) || new Set(result).size !== result.length) throw new Error(t`Use distinct positive IDs separated by commas.`)
  return result
}
export function tags(value: string) { return value.split(',').map(x => x.trim()).filter(Boolean) }
export function iso(value: string) {
  const date = new Date(value)
  if (!Number.isFinite(date.getTime())) throw new Error(t`Choose a valid date and time.`)
  return date.toISOString()
}
/** Times stay instants while they are edited; EventTimeInput shows them on the event clock. */
export function localDate(value?: string) {
  return value ?? ''
}

export function edited(initial: object | undefined, fields: Record<string, unknown>) {
  if (!initial) return fields
  const canonical = (value: unknown): unknown => {
    if (typeof value === 'string' && /^\d{4}-\d\d-\d\dT/.test(value) && Number.isFinite(Date.parse(value))) return new Date(value).toISOString()
    if (Array.isArray(value)) return value.map(canonical)
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).sort(([a], [b]) => a.localeCompare(b)).map(([key, item]) => [key, canonical(item)]))
    return value
  }
  const source = initial as Record<string, unknown>
  return Object.fromEntries(Object.entries(fields).filter(([key, value]) => JSON.stringify(canonical(value)) !== JSON.stringify(canonical(source[key]))))
}

/**
 * The saved row an edit started from. A colleague's newer row never replaces it while the form is open, so the
 * save carries the version the person saw and is refused instead of overwriting. After our own save it moves on.
 */
export function useStartingRow<T extends { version: number }>(row: T) {
  const [start, setStart] = useState(row)
  // State, not a ref: the saved row usually arrives before this is called, and must still be taken over.
  const [saved, setSaved] = useState(false)
  useEffect(() => { if (saved && row.version > start.version) { setSaved(false); setStart(row) } }, [saved, row, start])
  return [start, () => setSaved(true)] as const
}
