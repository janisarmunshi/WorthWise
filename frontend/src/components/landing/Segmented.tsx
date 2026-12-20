import { useRef, type KeyboardEvent } from 'react'

/** A radio group drawn as pills: one tab stop, arrow keys move and choose. */
export function Segmented<T extends string>({ label, value, options, onChange, tone = 'paper' }: {
  label: string
  value: T
  options: { value: T; label: string }[]
  onChange: (v: T) => void
  /** cocoa: pills on the dark cocoa background; paper: on the light paper background */
  tone?: 'cocoa' | 'paper'
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([])
  const onKey = (e: KeyboardEvent, i: number) => {
    const last = options.length - 1
    const next = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? (i === last ? 0 : i + 1)
      : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? (i === 0 ? last : i - 1)
      : e.key === 'Home' ? 0 : e.key === 'End' ? last : -1
    if (next < 0) return
    e.preventDefault()
    onChange(options[next].value)
    refs.current[next]?.focus()
  }
  const style = (on: boolean) => tone === 'cocoa'
    ? `landing-focus-light border-[#C9A227] ${on ? 'bg-[#C9A227] text-[#2B1D16]' : 'text-[#EFE6D8] hover:bg-[#C9A227]/15'}`
    : `landing-focus border-[#2B1D16] ${on ? 'bg-[#2B1D16] text-[#EFE6D8]' : 'text-[#2B1D16] hover:bg-[#2B1D16]/10'}`
  return (
    <div role="radiogroup" aria-label={label} className="flex flex-wrap gap-1.5">
      {options.map((o, i) => {
        const on = o.value === value
        return (
          <button key={o.value} ref={(el) => { refs.current[i] = el }} type="button" role="radio" aria-checked={on} tabIndex={on ? 0 : -1}
            onClick={() => onChange(o.value)} onKeyDown={(e) => onKey(e, i)}
            className={`min-h-[44px] rounded-full border px-3.5 py-1.5 text-sm sm:min-h-0 ${style(on)}`}>
            {o.label}
          </button>
        )
      })}
    </div>
  )
}
