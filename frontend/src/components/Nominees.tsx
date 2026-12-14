import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { INACTIVITY_CHOICES, WAIT_CHOICES, ownerStatus } from '@/lib/nominee'

function detail(err: unknown): string {
  const d = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x: { msg?: string }) => x.msg ?? '').join(' ')
  return 'Something went wrong. Try again.'
}

/** Owners name the people who can reach the books read-only if something happens to them. */
export function Nominees() {
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['nominees'], queryFn: wwApi.listNominees })
  const [email, setEmail] = useState('')
  const [wait, setWait] = useState(7)
  const [inactive, setInactive] = useState<number | null>(null)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['nominees'] })
  const add = useMutation({
    mutationFn: () => wwApi.addNominee({ email: email.trim(), wait_days: wait, inactivity_days: inactive }),
    onSuccess: (n) => { setMsg({ ok: true, text: `We emailed ${n.email} a link to accept.` }); setEmail(''); refresh() },
    onError: (e) => setMsg({ ok: false, text: detail(e) }),
  })
  const refuse = useMutation({ mutationFn: wwApi.refuseNominee, onSuccess: refresh, onError: (e) => setMsg({ ok: false, text: detail(e) }) })
  const remove = useMutation({ mutationFn: wwApi.removeNominee, onSuccess: refresh, onError: (e) => setMsg({ ok: false, text: detail(e) }) })

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Nominees">
      <h2 className="font-semibold">Nominees</h2>
      <p className="text-xs text-slate-500">
        A nominee can ask for read-only access to all your books, full amounts and vault items if something happens to you.
        You are emailed when they ask, and access opens only after the waiting period you choose, unless you refuse.
      </p>
      <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-1.5">
        This is not a will. A nominee here can only see your records; it gives them no right to your money or property.
        Who inherits is decided by law, your will, and the nominations you register with each bank, fund or insurer.
      </p>
      {(list.data ?? []).length > 0 && (
        <ul className="divide-y divide-slate-100">
          {list.data!.map((n) => (
            <li key={n.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-medium">{n.email}</div>
                <div className="text-xs text-slate-500">{ownerStatus(n)}</div>
                <div className="text-xs text-slate-400">
                  Waits {n.wait_days} day{n.wait_days === 1 ? '' : 's'}{n.inactivity_days ? `; opens after ${n.inactivity_days} days without you` : ''}
                </div>
              </div>
              <div className="flex gap-2">
                {(n.status === 'requested' || n.status === 'open') && (
                  <button type="button" onClick={() => refuse.mutate(n.id)} className="text-xs px-2.5 py-1 rounded-lg bg-rose-600 text-white hover:bg-rose-700">
                    {n.status === 'open' ? 'Close access' : 'Refuse'}
                  </button>
                )}
                <button type="button" onClick={() => remove.mutate(n.id)} className="text-xs px-2.5 py-1 rounded-lg border border-slate-300 text-slate-700 hover:bg-slate-50">Remove</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
        <label className="text-xs text-slate-600">Nominee&apos;s email
          <input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setMsg(null) }} placeholder="name@example.com"
            className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 w-60" />
        </label>
        <label className="text-xs text-slate-600">Waiting period
          <select value={wait} onChange={(e) => setWait(Number(e.target.value))} className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            {WAIT_CHOICES.map((d) => <option key={d} value={d}>{d} day{d === 1 ? '' : 's'}</option>)}
          </select>
        </label>
        <label className="text-xs text-slate-600">Also open if I am away for
          <select value={inactive ?? ''} onChange={(e) => setInactive(e.target.value ? Number(e.target.value) : null)}
            className="block mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white">
            <option value="">Never</option>
            {INACTIVITY_CHOICES.map((d) => <option key={d} value={d}>{d} days</option>)}
          </select>
        </label>
        <button type="button" disabled={!email.trim() || add.isPending} onClick={() => add.mutate()}
          className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg disabled:opacity-60">
          Add nominee
        </button>
      </div>
      {msg && <p className={`text-sm ${msg.ok ? 'text-emerald-700' : 'text-rose-600'}`}>{msg.text}</p>}
    </section>
  )
}
