import { useQuery } from '@tanstack/react-query'
import { useOrgKey } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { fixedAmount, subscriptionCosts, unitsText } from '@/lib/bills'
import { scheduleSummary } from '@/lib/recurring'

/** Active subscriptions with their billing cycle, next charge and what they cost over a year. */
export function Subscriptions() {
  const k = useOrgKey()
  const list = useQuery({ queryKey: k('recurring'), queryFn: wwApi.listRecurring })
  const subs = (list.data ?? []).filter((e) => e.kind === 'subscription')
  const costs = subscriptionCosts(subs)
  if (list.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  return (
    <div className="space-y-3">
      <div>
        <h2 className="font-semibold">Subscriptions</h2>
        <p className="text-xs text-slate-500">Recurring entries marked as a subscription. Mark one when you choose <b>Repeat…</b> on a transaction.</p>
      </div>
      {costs.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2" aria-label="Subscription cost">
          {costs.map((c) => (
            <div key={c.currency} className="bg-white rounded-xl border border-slate-200 p-4">
              <p className="text-xs text-slate-500">{c.count} active in {c.currency}</p>
              <p className="text-2xl font-semibold">{formatMoney(unitsText(c.yearly), c.currency)} <span className="text-sm font-normal text-slate-500">a year</span></p>
              <p className="text-sm text-slate-600">about {formatMoney(unitsText(c.monthly), c.currency)} a month</p>
            </div>
          ))}
        </div>
      )}
      {subs.length === 0 ? (
        <p className="text-sm text-slate-500 bg-white border border-slate-200 rounded-xl p-4">
          No subscriptions yet. Enter a charge under <b>Transactions</b>, choose <b>Repeat…</b>, and set <b>This is a</b> to Subscription.
        </p>
      ) : (
        <ul className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100">
          {subs.map((e) => {
            const amount = fixedAmount(e)
            return (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
                <div>
                  <p className="font-medium">{e.name} {!e.active && <span className="text-xs text-slate-500">(paused)</span>}</p>
                  <p className="text-xs text-slate-500">{scheduleSummary(e.frequency, e.interval)} · next charge {e.next_due ?? 'none'}</p>
                  {e.assignee_id && (
                    <p className="text-xs text-slate-500">
                      Assigned to {e.assignee_name ?? 'someone'}{e.assignee_has_access ? '' : ' (no access)'}
                    </p>
                  )}
                </div>
                <span className="font-mono">{amount === null ? 'amount varies' : formatMoney(unitsText(amount), e.currency)}</span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
