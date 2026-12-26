import { useState } from 'react'
import { cashAccountIds, accountLabel } from '@/lib/accounts'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { X } from 'lucide-react'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi, type Transaction, type TxnLine } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { advanceLabel, canAct, lineParts, reversePreview } from '@/lib/txnForm'
import { localToday } from '@/lib/dates'
import { errorText } from '@/components/TransactionForm'

/** A line's three figures, for everyone: without access Secondary reads 0 and Total equals Primary. */
function figures(l: TxnLine, currency: string): string {
  const { primary, secondary, total } = lineParts(l)
  return `P ${formatMoney(primary, currency)} · S ${formatMoney(secondary, currency)} · T ${formatMoney(total, currency)}`
}

interface Props {
  id: string
  onClose: () => void
  onOpen: (id: string) => void
  onEdit: (t: Transaction) => void
  onCorrect: (t: Transaction) => void
  onDuplicate: (t: Transaction) => void
}

const btn = 'px-2.5 py-1 text-xs rounded-lg border border-slate-300 hover:bg-slate-50 disabled:opacity-50'

export function TransactionDetail({ id, onClose, onOpen, onEdit, onCorrect, onDuplicate }: Props) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const permissions = useSession((s) => s.permissions)
  const txn = useQuery({ queryKey: k('transaction', id), queryFn: () => wwApi.getTransaction(id) })
  const history = useQuery({ queryKey: k('transaction', id, 'history'), queryFn: () => wwApi.transactionHistory(id) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [panel, setPanel] = useState<'void' | 'reverse' | null>(null)
  const [reason, setReason] = useState('')
  const [revDate, setRevDate] = useState(localToday())
  const [error, setError] = useState<string | null>(null)

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: k('transaction') })
    void qc.invalidateQueries({ queryKey: k('transactions') })
    void qc.invalidateQueries({ queryKey: k('accounts') })
    void qc.invalidateQueries({ queryKey: k('ledger') })
  }
  const done = () => { setPanel(null); setReason(''); setError(null); refresh() }
  const fail = (e: unknown) => setError(errorText(e, 'That did not work.'))

  const voidIt = useMutation({ mutationFn: () => wwApi.voidTransaction(id, reason.trim()), onSuccess: done, onError: fail })
  const reverseIt = useMutation({
    mutationFn: () => wwApi.reverseTransaction(id, revDate || null),
    onSuccess: (r) => { done(); onOpen(r.id) },
    onError: fail,
  })
  const postIt = useMutation({ mutationFn: () => wwApi.postTransaction(id), onSuccess: done, onError: fail })
  const removeAttachment = useMutation({ mutationFn: () => wwApi.deleteAttachment(id), onSuccess: done, onError: fail })

  const openAttachment = async () => {
    try {
      const url = await wwApi.attachmentUrl(id)
      window.open(url, '_blank', 'noopener')
      setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (e) {
      fail(e)
    }
  }

  const t = txn.data
  const acct = (aid: string) => {
    const a = accounts.data?.find((x) => x.id === aid)
    return a ? accountLabel(a, ' ') : aid.slice(0, 6)
  }
  // a transfer between currencies changes on both sides at once, so it needs both to be open
  const pairLocked = !!t?.is_transfer && !t.transfer_can_change
  const acts = t ? canAct(t, permissions, cashAccountIds(accounts.data ?? [])) : null
  // a clearing entry changes only through the advance it came from
  const clearing = !!t?.advance_of_id
  const can = acts && (pairLocked || clearing) ? { ...acts, void: false, correct: false, reverse: false } : acts
  const link = (label: string, target: string | null) =>
    target && (
      <button onClick={() => onOpen(target)} className="text-emerald-700 hover:underline">{label}</button>
    )

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4 text-sm">
      <div className="flex items-center justify-between mb-2">
        <h2 className="font-semibold">Transaction</h2>
        <button type="button" onClick={onClose} aria-label="Close" className="icon-btn -mr-2 -mt-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X className="h-4 w-4" /></button>
      </div>
      {txn.isLoading && <p className="text-slate-500">Loading…</p>}
      {txn.isError && <p className="text-rose-600">{errorText(txn.error, 'Could not load the transaction.')}</p>}
      {t && can && (
        <>
          <div className="flex items-center justify-between">
            <span className={`font-medium ${t.status === 'void' ? 'line-through text-slate-400' : ''}`}>{t.description || '(no description)'}</span>
            <span className={`text-xs px-1.5 py-0.5 rounded ${t.status === 'posted' ? 'bg-emerald-50 text-emerald-700' : t.status === 'void' ? 'bg-rose-50 text-rose-700' : 'bg-slate-100 text-slate-500'}`}>{t.status}</span>
          </div>
          <p className="text-xs text-slate-500">
            {t.date}{t.payee_name ? ` · ${t.payee_name}` : ''}{t.reference_no ? ` · ref ${t.reference_no}` : ''}{t.recurring_entry_id ? ' · made by a recurring entry' : ''}
          </p>
          {t.notes && <p className="text-xs text-slate-600 mt-1 whitespace-pre-wrap">{t.notes}</p>}
          {t.status === 'void' && (
            <p className="text-xs text-rose-700 mt-1">Voided{t.voided_at ? ` ${t.voided_at.slice(0, 10)}` : ''}: {t.void_reason}</p>
          )}
          <div className="text-xs flex flex-wrap gap-x-3 mt-1">
            {link('Original entry', t.replaces_id)}
            {link('Replaced by', t.replaced_by_id)}
            {link('Reversed by', t.reversed_by_id)}
            {link(t.reversal_of_id ? 'Reverses' : '', t.reversal_of_id)}
            {link('Other side of the transfer', t.transfer_other_id ?? null)}
            {link('Entry on the 1st of the month', t.advance_entry_id ?? null)}
            {link('The advance it came from', t.advance_of_id ?? null)}
            {t.is_opening && <span className="text-slate-500">Opening balance</span>}
          </div>

          {advanceLabel(t) && (
            <p className="text-xs text-slate-500 mt-1">
              {advanceLabel(t)}.{' '}
              {clearing
                ? 'This entry comes from an advance; change the entry it came from.'
                : 'Voiding, reversing or correcting it changes the entry on the 1st of the month too.'}
            </p>
          )}

          {t.is_transfer && (
            <p className="text-xs text-slate-500 mt-1">
              {pairLocked
                ? 'One side of a transfer between currencies. Changing it takes the right to change entries in both of its projects.'
                : 'One side of a transfer between currencies. Voiding, reversing or correcting it changes both sides.'}
            </p>
          )}

          <div className="mt-3 border-t border-slate-100 pt-2 space-y-1">
            {t.lines.map((l) => (
              <div key={l.id} className="flex flex-wrap justify-between gap-x-2 text-xs">
                <span>{l.direction === 'debit' ? 'Dr' : 'Cr'} {acct(l.account_id)}{l.memo ? <span className="text-slate-400"> · {l.memo}</span> : null}</span>
                <span className="ml-auto font-mono">
                  {figures(l, t.currency)}
                </span>
              </div>
            ))}
          </div>

          <div className="mt-3 text-xs">
            {t.has_attachment ? (
              <span className="flex items-center gap-3">
                <button onClick={openAttachment} className="text-emerald-700 hover:underline">Attachment: {t.attachment_name}</button>
                {can.edit && <button onClick={() => removeAttachment.mutate()} className="text-slate-400 hover:text-rose-600">remove</button>}
              </span>
            ) : (
              <span className="text-slate-400">No attachment</span>
            )}
          </div>

          <div className="mt-3 flex flex-wrap gap-2">
            {can.edit && <button className={btn} onClick={() => onEdit(t)}>Edit</button>}
            {can.edit && <button className={btn} disabled={postIt.isPending} onClick={() => postIt.mutate()}>Post</button>}
            {can.correct && <button className={btn} onClick={() => onCorrect(t)}>Correct</button>}
            {can.reverse && !t.replaced_by_id && <button className={btn} onClick={() => setPanel('reverse')}>Reverse</button>}
            {can.void && <button className={btn} onClick={() => setPanel('void')}>Void</button>}
            {permissions.includes('transaction.create') && !(t.is_transfer && (!t.transfer_other_id || t.reversal_of_id)) && <button className={btn} onClick={() => onDuplicate(t)}>Duplicate</button>}
          </div>

          {panel === 'void' && (
            <form className="mt-3 border border-slate-200 rounded-lg p-2 space-y-2" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) voidIt.mutate() }}>
              <label className="text-xs text-slate-500 block">
                Reason for voiding
                <input autoFocus value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} className="mt-1 w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
              </label>
              <div className="flex gap-2">
                <button type="submit" disabled={!reason.trim() || voidIt.isPending} className="px-3 py-1 text-xs bg-rose-600 text-white rounded-lg disabled:opacity-50">Void entry</button>
                <button type="button" onClick={() => setPanel(null)} className={btn}>Cancel</button>
              </div>
            </form>
          )}
          {panel === 'reverse' && (
            <form className="mt-3 border border-slate-200 rounded-lg p-2 space-y-2" onSubmit={(e) => { e.preventDefault(); reverseIt.mutate() }}>
              <label className="text-xs text-slate-500 block">
                Reversal date
                <input type="date" value={revDate} onChange={(e) => setRevDate(e.target.value)} className="mt-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5 block" />
              </label>
              <ul className="text-xs text-slate-600">
                {reversePreview(t).map((p, i) => <li key={i}>{p.direction === 'debit' ? 'Dr' : 'Cr'} {acct(p.account_id)}</li>)}
              </ul>
              <div className="flex gap-2">
                <button type="submit" disabled={reverseIt.isPending} className="px-3 py-1 text-xs bg-emerald-600 text-white rounded-lg disabled:opacity-50">Post reversal</button>
                <button type="button" onClick={() => setPanel(null)} className={btn}>Cancel</button>
              </div>
            </form>
          )}
          {error && <p className="text-xs text-rose-600 mt-2">{error}</p>}

          <div className="mt-4 border-t border-slate-100 pt-2">
            <h3 className="text-xs font-semibold text-slate-600 mb-1">History</h3>
            {history.data?.map((h, i) => (
              <p key={i} className="text-xs text-slate-500">
                {h.created_at.slice(0, 16).replace('T', ' ')} · {h.action}
              </p>
            ))}
            {history.isSuccess && !history.data.length && <p className="text-xs text-slate-400">No history.</p>}
          </div>
        </>
      )}
    </div>
  )
}
