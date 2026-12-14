import { useEffect, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'
import { revokeAndSignOut, startLogin } from '@/lib/auth'
import { useSession } from '@/lib/store'

type Problem = { kind: 'confirm' } | { kind: 'hand-over'; orgs: string[] } | { kind: 'error'; text: string }

/** Close your account now; it is erased after a week unless you keep it with the link we email. */
export function DeleteAccount() {
  const viewing = useSession((s) => s.viewingAs)
  const [open, setOpen] = useState(false)
  const [understood, setUnderstood] = useState(false)
  const [problem, setProblem] = useState<Problem | null>(null)
  const del = useMutation({
    mutationFn: wwApi.deleteMyAccount,
    onMutate: () => setProblem(null),
    onError: (err: unknown) => {
      const e = err as { response?: { status?: number; data?: { detail?: unknown } } }
      const detail = e.response?.data?.detail
      if (detail === 'confirm_password') return setProblem({ kind: 'confirm' })
      if (e.response?.status === 409 && detail && typeof detail === 'object') {
        const orgs = (detail as { organizations?: unknown }).organizations
        return setProblem({ kind: 'hand-over', orgs: Array.isArray(orgs) ? orgs.map(String) : [] })
      }
      setProblem({ kind: 'error', text: 'Your account could not be closed just now. Try again in a minute.' })
    },
  })
  // the account is closed on the server already; leave once the person has had time to read
  useEffect(() => {
    if (!del.isSuccess) return
    const t = setTimeout(() => void revokeAndSignOut(), 20000)
    return () => clearTimeout(t)
  }, [del.isSuccess])

  if (viewing) return null

  if (del.isSuccess) {
    const on = new Date(del.data.erase_on).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })
    return (
      <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Delete account" role="status">
        <h2 className="font-semibold">Your account is closed</h2>
        <p className="text-sm text-slate-600">It will be erased on {on}. We have emailed you a link to keep it if you change your mind before then.</p>
        <button type="button" onClick={() => void revokeAndSignOut()} className="px-3 py-1.5 bg-slate-800 hover:bg-slate-900 text-white text-sm rounded-lg">
          Sign out now
        </button>
      </section>
    )
  }

  return (
    <section className="bg-white rounded-xl border border-slate-200 p-4 space-y-2" aria-label="Delete account">
      <h2 className="font-semibold">Delete your account</h2>
      {!open ? (
        <>
          <p className="text-xs text-slate-500">Close your account and erase your details. You get a week to change your mind.</p>
          <button type="button" onClick={() => setOpen(true)} className="px-3 py-1.5 border border-rose-300 text-rose-700 hover:bg-rose-50 text-sm rounded-lg">
            Delete my account…
          </button>
        </>
      ) : (
        <>
          <ul className="text-sm text-slate-600 list-disc pl-5 space-y-1">
            <li>You are signed out everywhere at once and cannot sign in.</li>
            <li>After 7 days your details are erased, with the books of any organization only you use.</li>
            <li>Entries you made in books shared with others stay there, shown as from a deleted user.</li>
            <li>We email you a link that keeps your account, valid for those 7 days.</li>
          </ul>
          <p className="text-xs text-slate-500">Want a copy first? Download a full backup from Activity before you go.</p>
          <label className="text-sm flex items-center gap-2">
            <input type="checkbox" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
            I understand my account will be closed now and erased in 7 days
          </label>

          {problem?.kind === 'confirm' && (
            <div className="text-sm bg-amber-50 border border-amber-200 rounded-lg p-3 space-y-2" role="alert">
              <p>For your safety, confirm your password first. You will come back here.</p>
              <button type="button" onClick={() => void startLogin({ reauth: true, returnTo: window.location.pathname })}
                className="px-3 py-1.5 bg-amber-600 hover:bg-amber-700 text-white text-sm rounded-lg">
                Confirm password
              </button>
            </div>
          )}
          {problem?.kind === 'hand-over' && (
            <div className="text-sm bg-amber-50 border border-amber-200 rounded-lg p-3" role="alert">
              <p>Other people use organizations you own. Make someone else the owner, or remove the other members, first:</p>
              <ul className="list-disc pl-5 mt-1">{problem.orgs.map((o) => <li key={o}>{o}</li>)}</ul>
            </div>
          )}
          {problem?.kind === 'error' && <p className="text-sm text-rose-600" role="alert">{problem.text}</p>}

          <div className="flex gap-2">
            <button type="button" disabled={!understood || del.isPending} onClick={() => del.mutate()}
              className="px-3 py-1.5 bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white text-sm rounded-lg">
              {del.isPending ? 'Closing…' : 'Close and delete my account'}
            </button>
            <button type="button" onClick={() => { setOpen(false); setProblem(null) }} className="px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100 rounded-lg">
              Keep my account
            </button>
          </div>
        </>
      )}
    </section>
  )
}
