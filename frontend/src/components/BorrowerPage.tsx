import { useEffect, useState } from 'react'
import { Wallet } from 'lucide-react'
import { agreeWhatsapp, borrowerActions, fetchBorrower, fullDate, GONE_TEXT, stopReminders, tokenFrom, type BorrowerView } from '@/lib/borrower'
import { formatMoney } from '@/lib/money'

const button = 'w-full py-2.5 rounded-lg text-sm font-medium disabled:opacity-50'

/** What a borrower sees from the link in a reminder email. Signed out, no app navigation. */
export function BorrowerPage() {
  const token = tokenFrom(window.location.search)
  const [view, setView] = useState<BorrowerView | null>(null)
  const [error, setError] = useState<string | null>(token ? null : GONE_TEXT)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!token) return
    fetchBorrower(token).then(setView, (e: Error) => setError(e.message))
  }, [token])

  const act = async (run: (t: string) => Promise<BorrowerView>) => {
    if (!token) return
    setBusy(true)
    try {
      setView(await run(token))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const actions = view ? borrowerActions(view) : { stop: false, whatsapp: false }

  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <main className="w-full max-w-sm bg-white rounded-2xl shadow-xl p-6">
        <div className="flex items-center gap-2 mb-5">
          <div className="w-8 h-8 rounded-lg bg-emerald-500 flex items-center justify-center">
            <Wallet className="h-4 w-4 text-white" />
          </div>
          <span className="font-bold">WorthWise</span>
        </div>
        {error ? (
          <p role="alert" className="text-sm text-slate-700">{error}</p>
        ) : !view ? (
          <p className="text-sm text-slate-500">Loading…</p>
        ) : (
          <div className="space-y-4">
            <h1 className="text-xl font-bold break-words">Money from {view.lender}</h1>
            <p className="text-sm text-slate-700">
              <span className="font-semibold text-slate-900">{view.currency} {formatMoney(view.owed, view.currency)}</span> is still owed
              {view.due_on ? <>, due {fullDate(view.due_on)}</> : null}.
            </p>
            {view.stopped ? (
              <p role="status" className="text-sm text-slate-700">Reminders stopped. {view.lender} will see this in WorthWise.</p>
            ) : actions.stop ? (
              <div className="space-y-2">
                <button type="button" disabled={busy} onClick={() => act(stopReminders)}
                  className={`${button} bg-emerald-600 hover:bg-emerald-700 text-white`}>Stop these reminders</button>
                {actions.whatsapp && (
                  <button type="button" disabled={busy} onClick={() => act(agreeWhatsapp)}
                    className={`${button} border border-slate-300 text-slate-800 hover:bg-slate-50`}>Get them on WhatsApp instead</button>
                )}
              </div>
            ) : null}
            <p className="text-xs text-slate-600">These reminders were sent by WorthWise for {view.lender}.</p>
          </div>
        )}
      </main>
    </div>
  )
}
