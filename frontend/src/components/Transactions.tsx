import { useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession, useTxnNav } from '@/lib/store'
import { entryAccess, projectAccess } from '@/lib/permissions'
import { cashAccountIds } from '@/lib/accounts'
import { ProjectForm } from '@/components/Projects'
import { AccountPicker } from '@/components/AccountPicker'
import { TransactionForm, errorText } from '@/components/TransactionForm'
import { CurrencyTransferForm } from '@/components/CurrencyTransferForm'
import { TransactionDetail } from '@/components/TransactionDetail'
import { OtherOrgsNotice } from '@/components/OtherOrgsNotice'
import { wwApi, type Transaction, type TxnLine } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { fromHalves, type CurrencyTransferState } from '@/lib/currencyTransfer'
import { advanceLabel, formFromTransaction, lineParts, type FormState } from '@/lib/txnForm'
import { transactionsFiltersFor, useOpenRecord } from '@/lib/openRecord'

/** A line's three figures, for everyone: without access Secondary reads 0 and Total equals Primary. */
function figures(l: TxnLine, currency: string): string {
  const { primary, secondary, total } = lineParts(l)
  return `P ${formatMoney(primary, currency)} · S ${formatMoney(secondary, currency)} · T ${formatMoney(total, currency)}`
}

const PAGE = 50

type View =
  | { kind: 'new'; initial?: FormState; nonce: number }
  | { kind: 'edit' | 'correct'; t: Transaction; initial: FormState; nonce: number }
  | { kind: 'exchange'; mode: 'new' | 'correct'; t: Transaction; initial: CurrencyTransferState; nonce: number }

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'

export function Transactions() {
  const k = useOrgKey()
  const permissions = useSession((s) => s.permissions)
  const { canEnter: canCreate, journalOnly } = entryAccess(permissions)
  // recurring entries are made only for people with full entry rights
  const canRunRecurring = permissions.includes('transaction.create')
  const qc = useQueryClient()
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const lock = useQuery({ queryKey: k('lock-date'), queryFn: wwApi.getLockDate })
  // auditors post journal entries only: cash and bank accounts are not offered to them
  const entryAccounts = useMemo(() => {
    const all = accounts.data ?? []
    if (!journalOnly) return all
    const cash = cashAccountIds(all)
    return all.filter((a) => !cash.has(a.id))
  }, [accounts.data, journalOnly])

  const [projectFilter, setProjectFilter] = useState('')
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [accountId, setAccountId] = useState('')
  const [status, setStatus] = useState('')
  const [amountMin, setAmountMin] = useState('')
  const [amountMax, setAmountMax] = useState('')
  const [offset, setOffset] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [view, setView] = useState<View>({ kind: 'new', nonce: 0 })
  const [notice, setNotice] = useState<string | null>(null)

  // recurring entries that came due while the app was closed are made when this page opens
  useEffect(() => {
    if (!canRunRecurring) return
    void wwApi.runDueRecurring().then((r) => {
      if (r.created + r.drafted > 0) {
        void qc.invalidateQueries({ queryKey: k('transactions') })
        void qc.invalidateQueries({ queryKey: k('accounts') })
        setNotice(`${r.created + r.drafted} recurring ${r.created + r.drafted === 1 ? 'entry was' : 'entries were'} made.`)
      }
    }).catch(() => undefined)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canRunRecurring])

  useEffect(() => {
    const h = setTimeout(() => { setQ(search.trim()); setOffset(0) }, 300)
    return () => clearTimeout(h)
  }, [search])

  const filters = {
    q: q || undefined,
    date_from: dateFrom || undefined,
    date_to: dateTo || undefined,
    account_id: accountId || undefined,
    project_id: projectFilter || undefined,
    status: status || undefined,
    amount_min: amountMin.trim() || undefined,
    amount_max: amountMax.trim() || undefined,
    limit: PAGE,
    offset,
  }
  const txns = useQuery({
    queryKey: k('transactions', filters),
    queryFn: () => wwApi.searchTransactions(filters),
    enabled: !!projects.data?.length,
  })

  /** A transfer between currencies is corrected and copied as a whole, from either of its halves. */
  const openTransfer = async (kind: 'correct' | 'duplicate', t: Transaction, nonce: number) => {
    if (!t.transfer_other_id) {
      setNotice('This is one side of a transfer between currencies. Changing it takes access to both of its projects.')
      return
    }
    try {
      const [other, all] = await Promise.all([wwApi.getTransaction(t.transfer_other_id), qc.ensureQueryData({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })])
      const initial = fromHalves(t, other, all, kind)
      if (initial) setView({ kind: 'exchange', mode: kind === 'correct' ? 'correct' : 'new', t, initial, nonce })
      else setNotice('Could not read this transfer.')
    } catch (e) {
      setNotice(errorText(e, 'Could not load the transfer.'))
    }
  }

  const openForm = (kind: 'edit' | 'correct' | 'duplicate', t: Transaction) => {
    setNotice(null)
    const nonce = Date.now()
    if (t.is_transfer && kind !== 'edit') {
      void openTransfer(kind, t, nonce)
      return
    }
    if (kind === 'duplicate') setView({ kind: 'new', initial: formFromTransaction(t, 'duplicate'), nonce })
    else if (kind === 'edit') setView({ kind, t, initial: { ...formFromTransaction(t, 'correct'), status: 'draft' }, nonce })
    else setView({ kind, t, initial: formFromTransaction(t, 'correct'), nonce })
  }

  // A transaction handed over from another tab (an account ledger).
  const request = useTxnNav((s) => s.request)
  const clearRequest = useTxnNav((s) => s.clear)
  useEffect(() => {
    if (!request) return
    clearRequest()
    setSelected(request.id)
    if (request.action === 'open') return
    void wwApi.getTransaction(request.id).then((t) => openForm(request.action as 'edit', t)).catch((e) => setNotice(errorText(e, 'Could not load the transaction.')))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request])

  // an entry, payee or account opened from search: clear the filters so it is in view, then open or filter
  const openRequest = useOpenRecord((s) => s.request)
  const takeOpen = useOpenRecord((s) => s.take)
  useEffect(() => {
    const r = takeOpen('transaction') ?? takeOpen('transactions-filter')
    if (!r) return
    const f = transactionsFiltersFor(r)
    setProjectFilter(f.projectFilter)
    setSearch(f.search)
    setQ(f.search.trim())
    setDateFrom(f.dateFrom)
    setDateTo(f.dateTo)
    setAccountId(f.accountId)
    setStatus(f.status)
    setAmountMin(f.amountMin)
    setAmountMax(f.amountMax)
    setOffset(f.offset)
    if (r.kind === 'transaction') setSelected(r.id)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openRequest])

  if (projects.isLoading) return <p className="text-sm text-slate-500">Loading…</p>
  if (projects.isError) return <p className="text-sm text-red-600">Could not load projects.</p>
  if (projects.isSuccess && !projects.data.length) return <FirstProjectSetup />
  if (!projects.data?.length) return <p className="text-sm text-slate-500">Loading…</p>

  const total = txns.data?.total ?? 0
  // the code, or the name for people from whom codes are hidden
  const acctCode = (id: string) => {
    const a = accounts.data?.find((x) => x.id === id)
    return a ? a.code || a.name : id.slice(0, 6)
  }
  const resetPage = () => setOffset(0)

  return (
    <div className="space-y-3">
      {lock.data && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 text-amber-900 text-sm px-3 py-2">
          Books locked up to {lock.data}. Entries dated on or before this date cannot be changed.
        </div>
      )}
      {notice && <div className="rounded-lg border border-amber-300 bg-amber-50 text-amber-900 text-sm px-3 py-2">{notice}</div>}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="space-y-4 min-w-0">
          {selected && (
            <TransactionDetail
              key={selected}
              id={selected}
              onClose={() => setSelected(null)}
              onOpen={setSelected}
              onEdit={(t) => openForm('edit', t)}
              onCorrect={(t) => openForm('correct', t)}
              onDuplicate={(t) => openForm('duplicate', t)}
            />
          )}
          {canCreate && view.kind === 'exchange' ? (
            <CurrencyTransferForm
              key={`exchange-${view.nonce}`}
              mode={view.mode}
              initial={view.initial}
              txnId={view.t.id}
              projects={projects.data}
              accounts={entryAccounts}
              onCancel={() => setView({ kind: 'new', nonce: Date.now() })}
              onSaved={(t, warning) => {
                setNotice(warning ?? null)
                setSelected(t.id)
                setView({ kind: 'new', nonce: Date.now() })
              }}
            />
          ) : canCreate && view.kind !== 'exchange' ? (
            <TransactionForm
              key={`${view.kind}-${view.nonce}`}
              mode={view.kind}
              initial={view.initial}
              txnId={view.kind === 'new' ? undefined : view.t.id}
              projects={projects.data}
              accounts={entryAccounts}
              journalOnly={journalOnly}
              onCancel={view.kind === 'new' ? undefined : () => setView({ kind: 'new', nonce: Date.now() })}
              onSaved={(t, warning) => {
                setNotice(warning ?? null)
                setSelected(t.id)
                if (view.kind !== 'new') setView({ kind: 'new', nonce: Date.now() })
              }}
            />
          ) : (
            <p className="text-sm text-slate-500">You can view transactions but not create them.</p>
          )}
        </div>

        {/* List */}
        <div className="bg-white rounded-xl border border-slate-200 p-4">
          <h2 className="font-semibold mb-2">Transactions <span className="text-slate-400 font-normal">({total})</span></h2>
          <div className="grid grid-cols-2 gap-2 mb-3">
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search description, payee, reference…" className={`${field} col-span-2`} />
            <input type="date" value={dateFrom} onChange={(e) => { setDateFrom(e.target.value); resetPage() }} title="From" className={field} />
            <input type="date" value={dateTo} onChange={(e) => { setDateTo(e.target.value); resetPage() }} title="To" className={field} />
            <div className="flex items-center gap-1">
              <div className="flex-1 min-w-0">
                <AccountPicker label="Filter by account" value={accountId} accounts={accounts.data ?? []} includeHeadings placeholder="Any account" onChange={(id) => { setAccountId(id); resetPage() }} />
              </div>
              {accountId && <button onClick={() => { setAccountId(''); resetPage() }} className="text-xs text-slate-400 hover:text-slate-700">clear</button>}
            </div>
            <select value={status} onChange={(e) => { setStatus(e.target.value); resetPage() }} className={field}>
              <option value="">Any status</option>
              <option value="posted">posted</option>
              <option value="draft">draft</option>
              <option value="void">void</option>
            </select>
            <input value={amountMin} inputMode="decimal" onChange={(e) => { setAmountMin(e.target.value); resetPage() }} placeholder="Min amount" className={field} />
            <input value={amountMax} inputMode="decimal" onChange={(e) => { setAmountMax(e.target.value); resetPage() }} placeholder="Max amount" className={field} />
            <select value={projectFilter} onChange={(e) => { setProjectFilter(e.target.value); resetPage() }} className={`${field} col-span-2`}>
              <option value="">All projects</option>
              {projects.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>

          {txns.isError && <p className="text-sm text-rose-600">{errorText(txns.error, 'Could not load transactions.')}</p>}
          <div className="space-y-2">
            {txns.data?.items.map((t) => {
              const isVoid = t.status === 'void'
              return (
                <button
                  key={t.id}
                  onClick={() => setSelected(t.id)}
                  className={`block w-full text-left border rounded-lg p-2.5 hover:bg-slate-50 ${selected === t.id ? 'border-emerald-400' : 'border-slate-100'}`}
                >
                  <div className="flex items-center justify-between text-sm">
                    <span className={`font-medium ${isVoid ? 'line-through text-slate-400' : ''}`}>{t.description || '(no description)'}</span>
                    <span className={`text-xs px-1.5 py-0.5 rounded ${t.status === 'posted' ? 'bg-emerald-50 text-emerald-700' : isVoid ? 'bg-rose-50 text-rose-700' : 'bg-slate-100 text-slate-500'}`}>{t.status}</span>
                  </div>
                  <div className="text-xs text-slate-500">
                    {t.date}{t.payee_name ? ` · ${t.payee_name}` : ''}{t.reference_no ? ` · ref ${t.reference_no}` : ''}{t.recurring_entry_id ? ' · recurring' : ''}{t.is_transfer ? ' · currency transfer' : ''}{advanceLabel(t) ? ` · ${advanceLabel(t)}` : ''}
                  </div>
                  {isVoid && t.void_reason && <div className="text-xs text-rose-700">Voided: {t.void_reason}</div>}
                  {t.lines.map((l) => (
                    <div key={l.id} className={`flex flex-wrap justify-between gap-x-2 text-xs mt-1 ${isVoid ? 'line-through text-slate-400' : ''}`}>
                      <span>{l.direction === 'debit' ? 'Dr' : 'Cr'} {acctCode(l.account_id)}</span>
                      <span className="ml-auto font-mono">
                        {figures(l, t.currency)}
                      </span>
                    </div>
                  ))}
                </button>
              )
            })}
            {txns.isSuccess && !txns.data.items.length && <p className="text-sm text-slate-400">No transactions found.</p>}
          </div>

          {total > PAGE && (
            <div className="flex items-center justify-between mt-3 text-xs text-slate-600">
              <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))} className="px-2 py-1 border border-slate-300 rounded disabled:opacity-40">Previous</button>
              <span>{offset + 1}–{Math.min(offset + PAGE, total)} of {total}</span>
              <button disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)} className="px-2 py-1 border border-slate-300 rounded disabled:opacity-40">Next</button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function FirstProjectSetup() {
  const { permissions } = useSession()
  if (!projectAccess(permissions).canManage) {
    return (
      <>
        <OtherOrgsNotice />
        <div className="bg-white rounded-xl border border-slate-200 p-4 max-w-xl">
          <h2 className="font-semibold mb-1">No projects yet</h2>
          <p className="text-sm text-slate-600">Ask your organization's admin to create a project or give you access to one.</p>
        </div>
      </>
    )
  }
  return (
    <>
    <OtherOrgsNotice />
    <div className="bg-white rounded-xl border border-emerald-200 p-4 max-w-xl">
      <h2 className="font-semibold mb-1">Set up your first project</h2>
      <p className="text-sm text-slate-600 mb-3">
        A project groups transactions, for example Personal, Family or Business. You can add more on the Projects tab.
      </p>
      <ProjectForm submitLabel="Create project" />
    </div>
    </>
  )
}
