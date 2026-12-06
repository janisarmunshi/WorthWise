import { useState } from 'react'
import { useQueries, useQuery } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { buildCalendar, cardEvents, loanEvents, recurringEvents, type CalendarEvent } from '@/lib/bills'

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const TONE: Record<CalendarEvent['kind'], string> = {
  recurring: 'bg-emerald-100 text-emerald-800',
  card: 'bg-amber-100 text-amber-800',
  loan: 'bg-sky-100 text-sky-800',
}

/** One month of what is due: recurring entries, credit-card payments and loan installments. */
export function BillsCalendar() {
  const k = useOrgKey()
  const today = localToday()
  const [ym, setYm] = useState<[number, number]>([Number(today.slice(0, 4)), Number(today.slice(5, 7))])
  const [year, month] = ym
  const recurring = useQuery({ queryKey: k('recurring'), queryFn: wwApi.listRecurring })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const loans = useQuery({ queryKey: k('loans'), queryFn: wwApi.listLoans })
  const details = useQueries({ queries: (loans.data ?? []).map((l) => ({ queryKey: k('loan', l.id), queryFn: () => wwApi.getLoan(l.id) })) })

  const events: CalendarEvent[] = [
    ...recurringEvents(recurring.data ?? [], year, month),
    ...cardEvents(accounts.data ?? [], year, month),
    ...loanEvents(details.flatMap((d) => (d.data ? [d.data] : [])), year, month),
  ]
  const weeks = buildCalendar(year, month, events)
  const shift = (n: number) => { const d = new Date(Date.UTC(year, month - 1 + n, 1)); setYm([d.getUTCFullYear(), d.getUTCMonth() + 1]) }
  const title = new Date(Date.UTC(year, month - 1, 1)).toLocaleString(undefined, { month: 'long', year: 'numeric', timeZone: 'UTC' })

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Bills and renewals</h2>
        <div className="flex items-center gap-2 text-sm">
          <button type="button" aria-label="Previous month" className="px-2 py-1 rounded-lg border border-slate-300 hover:bg-slate-100" onClick={() => shift(-1)}>‹</button>
          <span className="w-36 text-center font-medium">{title}</span>
          <button type="button" aria-label="Next month" className="px-2 py-1 rounded-lg border border-slate-300 hover:bg-slate-100" onClick={() => shift(1)}>›</button>
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-slate-600">
        <span><span className={`inline-block px-1.5 rounded ${TONE.recurring}`}>Recurring</span></span>
        <span><span className={`inline-block px-1.5 rounded ${TONE.card}`}>Card payment</span></span>
        <span><span className={`inline-block px-1.5 rounded ${TONE.loan}`}>Loan EMI</span></span>
      </div>
      <div className="bg-white rounded-xl border border-slate-200 overflow-x-auto">
        <table className="w-full text-xs table-fixed min-w-[40rem]" aria-label={`Calendar for ${title}`}>
          <thead><tr>{WEEKDAYS.map((d) => <th key={d} className="p-1.5 text-left font-medium text-slate-500 border-b border-slate-100">{d}</th>)}</tr></thead>
          <tbody>
            {weeks.map((w, i) => (
              <tr key={i}>
                {w.map((c, j) => (
                  <td key={j} className={`align-top h-24 p-1 border border-slate-50 ${c.date === today ? 'bg-emerald-50/50' : ''}`}>
                    {c.date && <div className="text-slate-500">{Number(c.date.slice(8))}</div>}
                    {c.events.map((e, n) => (
                      <div key={n} title={e.amount ? `${e.title}: ${formatMoney(e.amount, e.currency)}` : e.title} className={`mt-0.5 px-1 rounded truncate ${TONE[e.kind]}`}>
                        {e.title}{e.amount ? ` ${formatMoney(e.amount, e.currency)}` : ''}
                      </div>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {events.length === 0 && <p className="text-sm text-slate-500">Nothing is due this month.</p>}
    </div>
  )
}
