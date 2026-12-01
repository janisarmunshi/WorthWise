import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { setCurrencyDecimals } from '@/lib/money'

/** The currency catalog (the same for every organisation). Also feeds money formatting. */
export function useCurrencies() {
  const q = useQuery({ queryKey: ['currencies'], queryFn: wwApi.listCurrencies, staleTime: Infinity })
  useEffect(() => {
    if (q.data) setCurrencyDecimals(q.data)
  }, [q.data])
  return q.data ?? []
}

interface Props {
  value: string
  onChange: (code: string) => void
  /** Label of the empty choice; omit to require a currency. */
  empty?: string
  className?: string
  disabled?: boolean
  title?: string
  onKeyDown?: React.KeyboardEventHandler<HTMLSelectElement>
}

export function CurrencySelect({ value, onChange, empty, className, disabled, title, onKeyDown }: Props) {
  const currencies = useCurrencies()
  return (
    <select
      value={value}
      disabled={disabled}
      title={title ?? 'Currency'}
      aria-label={title ?? 'Currency'}
      onKeyDown={onKeyDown}
      onChange={(e) => onChange(e.target.value)}
      className={className ?? 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white'}
    >
      {(empty !== undefined || !value) && <option value="">{empty ?? 'Currency…'}</option>}
      {/* keep the current value selectable before the catalog arrives */}
      {value && !currencies.some((c) => c.code === value) && <option value={value}>{value}</option>}
      {currencies.map((c) => (
        <option key={c.code} value={c.code}>
          {c.code} — {c.name}
        </option>
      ))}
    </select>
  )
}
