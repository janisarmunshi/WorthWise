import { useRef, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { wwApi, type Account } from '@/lib/api'
import { errorText } from '@/lib/errors'
import { useOrgKey } from '@/lib/store'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

/**
 * A card's statement password, for opening its locked PDF statements on import. The browser only ever
 * learns whether one is saved; the value is sent once, kept encrypted on the server and never shown.
 */
export function StatementPasswordField({ account }: { account: Account }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [saved, setSaved] = useState(!!account.has_statement_password)
  const [editing, setEditing] = useState(false)
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const done = (a: Account) => {
    setSaved(!!a.has_statement_password)
    setEditing(false)
    setError(null)
    void qc.invalidateQueries({ queryKey: k('accounts') })
  }
  // the typed password goes to the request through this, not react-query's variables, which it remembers
  const typed = useRef('')
  const save = useMutation({
    mutationFn: () => {
      const value = typed.current
      typed.current = ''
      return wwApi.saveStatementPassword(account.id, value)
    },
    onSuccess: done,
    onError: (e) => setError(errorText(e, 'The password could not be saved.')),
    onSettled: () => setPassword(''),
  })
  const remove = useMutation({
    mutationFn: () => wwApi.removeStatementPassword(account.id),
    onSuccess: done,
    onError: (e) => setError(errorText(e, 'The password could not be removed.')),
  })
  return (
    <div className="col-span-2 rounded-lg border border-slate-200 p-2 text-sm space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <span>Statement password: {saved ? 'saved' : 'not saved'}</span>
        {!editing && (
          <button type="button" className="text-xs text-emerald-700" onClick={() => setEditing(true)}>
            {saved ? 'Replace' : 'Save a password'}
          </button>
        )}
        {saved && !editing && (
          <button type="button" className="text-xs text-rose-600" disabled={remove.isPending} onClick={() => remove.mutate()}>
            Remove
          </button>
        )}
      </div>
      <p className="text-xs text-slate-500">Opens this card's locked PDF statements when you import them. Kept encrypted and never shown again.</p>
      {editing && (
        <div className="flex flex-wrap items-center gap-2">
          <input
            aria-label="New statement password"
            type="password"
            autoComplete="off"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className={field}
          />
          <button type="button" className="text-xs text-emerald-700 disabled:opacity-40" disabled={!password || save.isPending} onClick={() => { typed.current = password; save.mutate() }}>
            Save password
          </button>
          <button type="button" className="text-xs text-slate-500" onClick={() => { setEditing(false); setPassword('') }}>Cancel</button>
        </div>
      )}
      {error && <p className="text-xs text-rose-600" role="alert">{error}</p>}
    </div>
  )
}
