import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi, type CategoryBudget } from '@/lib/api'
import { localToday } from '@/lib/dates'

function currentPeriod(): string {
  return localToday().slice(0, 7)
}

function shiftPeriod(period: string, delta: number): string {
  const [y, m] = period.split('-').map(Number)
  const d = new Date(y, m - 1 + delta, 1)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function EditableCell({ row, period }: { row: CategoryBudget; period: string }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState(row.allocated)

  const save = useMutation({
    mutationFn: () =>
      wwApi.setCategoryBudget(row.account_id, period, {
        allocated: Number(value || '0'),
        carryover_mode: row.carryover_mode,
        hold_for_next_month: row.hold_for_next_month,
      }),
    onSuccess: () => {
      setEditing(false)
      qc.invalidateQueries({ queryKey: k('category-budgets', period) })
      qc.invalidateQueries({ queryKey: k('budget-summary', period) })
    },
  })

  if (editing) {
    return (
      <input
        autoFocus
        type="number"
        step="0.01"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        onBlur={() => save.mutate()}
        onKeyDown={(e) => e.key === 'Enter' && save.mutate()}
        className="w-24 text-sm text-right border border-emerald-400 rounded px-1.5 py-0.5"
      />
    )
  }

  return (
    <button
      onClick={() => setEditing(true)}
      className="w-24 text-sm text-right px-1.5 py-0.5 rounded hover:bg-slate-100"
    >
      {Number(row.allocated).toLocaleString(undefined, { minimumFractionDigits: 2 })}
    </button>
  )
}

export function EnvelopeBudget() {
  const k = useOrgKey()
  const [period, setPeriod] = useState(currentPeriod())
  const categories = useQuery({
    queryKey: k('category-budgets', period),
    queryFn: () => wwApi.listCategoryBudgets(period),
  })
  const summary = useQuery({
    queryKey: k('budget-summary', period),
    queryFn: () => wwApi.getBudgetSummary(period),
  })

  const rows = categories.data ?? []
  const income = rows.filter((r) => r.account_type === 'income')
  const expense = rows.filter((r) => r.account_type === 'expense')

  const toBudget = summary.data ? Number(summary.data.to_budget) : 0

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <button onClick={() => setPeriod((p) => shiftPeriod(p, -1))} className="text-slate-400 hover:text-slate-700 px-2">←</button>
          <h2 className="font-semibold">{period}</h2>
          <button onClick={() => setPeriod((p) => shiftPeriod(p, 1))} className="text-slate-400 hover:text-slate-700 px-2">→</button>
        </div>
        <div className={`text-sm font-semibold px-3 py-1.5 rounded-lg ${toBudget < 0 ? 'bg-rose-50 text-rose-700' : 'bg-emerald-50 text-emerald-700'}`}>
          To Budget: {toBudget.toLocaleString(undefined, { minimumFractionDigits: 2 })}
        </div>
      </div>

      {categories.isLoading && <p className="text-sm text-slate-500">Loading…</p>}

      {!categories.isLoading && (
        <div className="space-y-4">
          <section>
            <h3 className="text-xs font-semibold uppercase text-slate-400 mb-1">Expense categories</h3>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-slate-400 border-b border-slate-100">
                  <th className="py-1 font-normal">Category</th>
                  <th className="py-1 font-normal text-right">Budgeted</th>
                  <th className="py-1 font-normal text-right">Activity</th>
                  <th className="py-1 font-normal text-right">Available</th>
                </tr>
              </thead>
              <tbody>
                {expense.map((row) => (
                  <tr key={row.account_id} className="border-b border-slate-50">
                    <td className="py-1.5">{row.account_code} — {row.account_name}</td>
                    <td className="py-1.5 text-right"><EditableCell row={row} period={period} /></td>
                    <td className="py-1.5 text-right text-slate-500">{Number(row.activity).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                    <td className={`py-1.5 text-right font-medium ${Number(row.available) < 0 ? 'text-rose-600' : 'text-slate-800'}`}>
                      {Number(row.available).toLocaleString(undefined, { minimumFractionDigits: 2 })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <section>
            <h3 className="text-xs font-semibold uppercase text-slate-400 mb-1">Income categories</h3>
            <table className="w-full text-sm">
              <tbody>
                {income.map((row) => (
                  <tr key={row.account_id} className="border-b border-slate-50">
                    <td className="py-1.5">{row.account_code} — {row.account_name}</td>
                    <td className="py-1.5 text-right text-slate-500">{Number(row.activity).toLocaleString(undefined, { minimumFractionDigits: 2 })}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
      )}
    </div>
  )
}
