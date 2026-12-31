import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { wwApi, type Account, type DepositCompounding, type DepositConfirm, type DepositEvent, type DepositInterestMode, type HoldingDetail, type HoldingKind } from '@/lib/api'
import { formatMoney } from '@/lib/money'
import { localToday } from '@/lib/dates'
import { normalizeAmount, toUnits } from '@/lib/txnForm'
import { emptyLaterTerms, eventTitle, interestSoFar, laterTermsProblem, payAccountLabel, payoutProblem, rdBalanceNote, renewalLinks, rdPaidTwiceNote, recordedInDeposit, showsEstimate, termsProblem, toLaterTerms, validateDeposit, type DepositDraft, type LaterTerms } from '@/lib/deposits'
import { accountLabel } from '@/lib/accounts'
import { useOrgKey } from '@/lib/store'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5 min-h-[44px] bg-white'
const primary = 'px-4 py-2 min-h-[44px] bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const quiet = 'px-3 py-2 min-h-[44px] text-sm text-slate-600 hover:text-slate-900 rounded-lg'

const COMPOUNDING: Record<DepositCompounding, string> = { monthly: 'Monthly', quarterly: 'Quarterly', half_yearly: 'Half-yearly', yearly: 'Yearly' }
const INTEREST_MODES: Record<DepositInterestMode, string> = { kept: 'Kept in the deposit', paid_monthly: 'Paid out monthly', paid_quarterly: 'Paid out every quarter' }

/** Accounts the money can come from or go to: active, postable assets and liabilities. */
export const payableAccounts = (accounts: Account[] | undefined, except?: string): Account[] =>
  (accounts ?? []).filter((a) => a.is_active && !a.is_heading && (a.type === 'asset' || a.type === 'liability') && a.id !== except)

function AccountSelect({ label, value, onChange, accounts, blank }: { label: string; value: string; onChange: (v: string) => void; accounts: Account[]; blank: string }) {
  return (
    <label className="text-xs text-slate-600 space-y-1 block">{label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className={`${field} w-full`}>
        <option value="">{blank}</option>{accounts.map((a) => <option key={a.id} value={a.id}>{accountLabel(a)}</option>)}
      </select>
    </label>
  )
}

function Labelled({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return <label className={`text-xs text-slate-600 space-y-1 block ${wide ? 'sm:col-span-2' : ''}`}>{label}{children}</label>
}

/** The terms of a new deposit, shown in the add form for the two deposit kinds. */
export function DepositFields({ kind, value, onChange, accounts, today }: { kind: HoldingKind; value: DepositDraft; onChange: (v: DepositDraft) => void; accounts: Account[]; today: string }) {
  const rd = kind === 'recurring_deposit'
  const set = (patch: Partial<DepositDraft>) => onChange({ ...value, ...patch })
  const problem = validateDeposit(kind, value)
  const pay = payableAccounts(accounts)
  return (
    <fieldset className="grid gap-2 sm:grid-cols-2 border-t border-slate-100 pt-2" aria-label="Deposit terms">
      <Labelled label="Deposit or receipt number (optional)"><input value={value.ref} onChange={(e) => set({ ref: e.target.value })} className={`${field} w-full`} /></Labelled>
      <Labelled label="Interest rate, % a year"><input inputMode="decimal" value={value.rate} onChange={(e) => set({ rate: e.target.value })} placeholder="e.g. 7.1" className={`${field} w-full text-right`} /></Labelled>
      <Labelled label="Start date"><input type="date" value={value.start} max={value.running ? today : undefined} onChange={(e) => set({ start: e.target.value })} className={`${field} w-full`} /></Labelled>
      <Labelled label="Maturity date"><input type="date" value={value.maturity} onChange={(e) => set({ maturity: e.target.value })} className={`${field} w-full`} /></Labelled>
      {rd && <Labelled label="Monthly instalment"><input inputMode="decimal" value={value.instalment} onChange={(e) => set({ instalment: e.target.value })} className={`${field} w-full text-right`} /></Labelled>}
      {(!rd || value.running) && <Labelled label={value.running ? 'Balance today' : 'Amount put in'}><input inputMode="decimal" value={value.amount} onChange={(e) => set({ amount: e.target.value })} className={`${field} w-full text-right`} /></Labelled>}
      <Labelled label="How interest is added"><select value={value.compounding} onChange={(e) => set({ compounding: e.target.value as DepositCompounding })} className={`${field} w-full`}>{Object.entries(COMPOUNDING).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
      <Labelled label="What happens to interest"><select value={value.interestMode} onChange={(e) => set({ interestMode: e.target.value as DepositInterestMode })} className={`${field} w-full`}>{Object.entries(INTEREST_MODES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
      <AccountSelect label={payAccountLabel(kind, value.running, value.interestMode)} value={value.payAccountId} onChange={(v) => set({ payAccountId: v })} accounts={pay} blank="Choose an account…" />
      <label className="flex items-center gap-2 text-sm min-h-[44px]"><input type="checkbox" className="h-5 w-5" checked={value.running} onChange={(e) => set({ running: e.target.checked })} /> This deposit is already running</label>
      {value.running && <p className="text-xs text-slate-500 sm:col-span-2">Enter today's balance. It counts as what you put in, and nothing is posted to your accounts for it.</p>}
      {rdPaidTwiceNote(kind) && <p className="text-xs text-amber-700 sm:col-span-2">{rdPaidTwiceNote(kind)}</p>}
      {problem && <p className="text-xs text-slate-500 sm:col-span-2" role="status">{problem}</p>}
    </fieldset>
  )
}

/** A modal dialog: labelled, closes on Escape, keeps Tab inside, and gives focus back when it goes. */
function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    ref.current?.querySelector<HTMLElement>('input, select, button')?.focus()
    return () => before?.focus?.()
  }, [])
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.stopPropagation(); onClose(); return }
    if (e.key !== 'Tab' || !ref.current) return
    const items = Array.from(ref.current.querySelectorAll<HTMLElement>('input, select, button, textarea, [href]')).filter((x) => !x.hasAttribute('disabled'))
    if (!items.length) return
    const first = items[0], last = items[items.length - 1]
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/40 p-2" onKeyDown={onKey}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} className="bg-white rounded-xl border border-slate-200 w-full max-w-md max-h-[90vh] overflow-y-auto p-4 space-y-3 text-sm">
        <h3 className="font-semibold">{title}</h3>
        {children}
      </div>
    </div>
  )
}

type PayoutProps = {
  holding: HoldingDetail
  accounts: Account[]
  onClose: () => void
  onDone: () => void
  onError: (e: unknown) => void
}

/** The fields both payout dialogs share: what the bank paid, TDS, where it went, and how much is renewed. */
function PayoutForm({ holding, accounts, title, intro, event, early, submitLabel, onClose, onDone, onError }: PayoutProps & { title: string; intro: ReactNode; event?: DepositEvent; early: boolean; submitLabel: string }) {
  const d = holding.deposit!
  const maturity = early || event?.kind === 'maturity'
  const [on, setOn] = useState(early ? localToday() : event?.due_date ?? localToday())
  const [amount, setAmount] = useState(String(Number(early ? d.book_balance : event?.expected ?? '0')))
  const [tds, setTds] = useState('')
  const [payId, setPayId] = useState(d.pay_account_id ?? '')
  const [renew, setRenew] = useState('')
  const [rate, setRate] = useState(d.rate ? String(Number(d.rate)) : '')
  const [until, setUntil] = useState('')
  const [mode, setMode] = useState<DepositInterestMode>((d.interest_mode as DepositInterestMode | null) ?? 'kept')
  const [comp, setComp] = useState<DepositCompounding>((d.compounding as DepositCompounding | null) ?? 'quarterly')
  const amt = normalizeAmount(amount)
  const renewAmt = normalizeAmount(renew)
  const renewing = maturity && !!renewAmt && toUnits(renewAmt) > 0n
  const today = localToday()
  const problem = payoutProblem({ on, today, amount, tds, maturity, payId, renew, rate, until })
  const send = useMutation({
    mutationFn: () => {
      const body: DepositConfirm = {
        on, amount: amt ?? '0', tds: normalizeAmount(tds) || '0',
        ...(maturity ? { pay_account_id: payId } : {}),
        ...(renewing ? {
          renew: renewAmt!,
          // the server ignores the new deposit's amount, start date and pay account, but its schema asks for them
          new_terms: { start_date: on, maturity_date: until, rate: normalizeAmount(rate) ?? '0', compounding: comp, interest_mode: mode, amount: renewAmt!, pay_account_id: payId },
        } : {}),
      }
      return early ? wwApi.closeDeposit(holding.id, { ...body, on }) : wwApi.confirmDepositEvent(holding.id, event!.id, body)
    },
    onSuccess: () => { onDone(); onClose() },
    onError,
  })
  return (
    <Dialog title={title} onClose={onClose}>
      <div className="text-xs text-slate-600">{intro}</div>
      <div className="grid gap-2 sm:grid-cols-2">
        <Labelled label="Date"><input type="date" value={on} max={today} onChange={(e) => setOn(e.target.value)} className={`${field} w-full`} /></Labelled>
        <Labelled label={maturity ? 'Amount the bank paid' : 'Interest the bank added'}><input inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} className={`${field} w-full text-right`} /></Labelled>
        <Labelled label="Tax deducted (TDS), if any"><input inputMode="decimal" value={tds} onChange={(e) => setTds(e.target.value)} placeholder="0" className={`${field} w-full text-right`} /></Labelled>
        {maturity && <AccountSelect label="Pay into" value={payId} onChange={setPayId} accounts={payableAccounts(accounts, holding.account_id)} blank="Choose an account…" />}
        {maturity && <Labelled label="Renew (amount, optional)"><input inputMode="decimal" value={renew} onChange={(e) => setRenew(e.target.value)} placeholder="0" className={`${field} w-full text-right`} /></Labelled>}
      </div>
      {renewing && (
        <div className="grid gap-2 sm:grid-cols-2 border-t border-slate-100 pt-2" aria-label="Renewed deposit">
          <Labelled label="Rate of the renewed deposit, % a year"><input inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} className={`${field} w-full text-right`} /></Labelled>
          <Labelled label="Renewed deposit matures on"><input type="date" value={until} onChange={(e) => setUntil(e.target.value)} className={`${field} w-full`} /></Labelled>
          <Labelled label="How interest is added"><select value={comp} onChange={(e) => setComp(e.target.value as DepositCompounding)} className={`${field} w-full`}>{Object.entries(COMPOUNDING).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
          <Labelled label="What happens to interest"><select value={mode} onChange={(e) => setMode(e.target.value as DepositInterestMode)} className={`${field} w-full`}>{Object.entries(INTEREST_MODES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
        </div>
      )}
      {problem && <p className="text-xs text-slate-500" role="status">{problem}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className={quiet} onClick={onClose}>Cancel</button>
        <button type="button" className={primary} disabled={problem !== null || send.isPending} onClick={() => send.mutate()}>{submitLabel}</button>
      </div>
    </Dialog>
  )
}

/** Confirm what the bank paid for a round of interest, or for the maturity. */
export function ConfirmEventDialog({ holding, event, ...rest }: PayoutProps & { event: DepositEvent }) {
  const maturity = event.kind === 'maturity'
  return (
    <PayoutForm {...rest} holding={holding} event={event} early={false} title={maturity ? `Confirm maturity of ${holding.name}` : `Confirm interest on ${holding.name}`} submitLabel={maturity ? 'Confirm maturity' : 'Confirm interest'}
      intro={<>Expected ≈ <span className="text-gain">{formatMoney(event.expected, holding.currency)}</span> on {event.due_date}. Enter what the bank actually paid; that is the figure we post.</>} />
  )
}

/** Close a deposit before it matures. */
export function CloseEarlyDialog({ holding, ...rest }: PayoutProps) {
  return (
    <PayoutForm {...rest} holding={holding} early title={`Close ${holding.name} early`} submitLabel="Close deposit"
      intro={<>The book balance is {formatMoney(holding.deposit!.book_balance, holding.currency)}. Enter what the bank paid out, after any penalty; the difference is posted as interest or a loss on the deposit.</>} />
  )
}

type Terms = { rate: string; maturity: string; compounding: DepositCompounding; mode: DepositInterestMode; instalment: string; ref: string; payId: string }

function TermsForm({ d, accounts, onSaved, onError }: { d: HoldingDetail; accounts: Account[]; onSaved: () => void; onError: (e: unknown) => void }) {
  const dep = d.deposit!
  const rd = d.kind === 'recurring_deposit'
  const [t, setT] = useState<Terms>({ rate: dep.rate ? String(Number(dep.rate)) : '', maturity: dep.maturity_date ?? '', compounding: (dep.compounding ?? 'quarterly') as DepositCompounding, mode: (dep.interest_mode ?? 'kept') as DepositInterestMode, instalment: dep.instalment ? String(Number(dep.instalment)) : '', ref: dep.deposit_ref ?? '', payId: dep.pay_account_id ?? '' })
  const set = (patch: Partial<Terms>) => setT((x) => ({ ...x, ...patch }))
  const rate = normalizeAmount(t.rate)
  const inst = normalizeAmount(t.instalment)
  const problem = termsProblem(rd, { rate: t.rate, maturity: t.maturity, instalment: t.instalment, payId: t.payId, mode: t.mode }, dep.start_date ?? null)
  const save = useMutation({
    mutationFn: () => wwApi.updateHolding(d.id, { deposit: { deposit_ref: t.ref.trim() || null, rate: rate!, maturity_date: t.maturity, compounding: t.compounding, interest_mode: t.mode, ...(rd ? { instalment: inst } : {}), pay_account_id: t.payId || null } }),
    onSuccess: onSaved, onError,
  })
  return (
    <details className="border-t border-slate-100 pt-2">
      <summary className="cursor-pointer text-xs text-slate-600 min-h-[44px] flex items-center">Change the terms</summary>
      <p className="text-xs text-slate-500">Saving plans the waiting schedule again. What you have already confirmed stays as it is.</p>
      <div className="grid gap-2 sm:grid-cols-2 mt-2">
        <Labelled label="Deposit or receipt number"><input value={t.ref} onChange={(e) => set({ ref: e.target.value })} className={`${field} w-full`} /></Labelled>
        <Labelled label="Interest rate, % a year"><input inputMode="decimal" value={t.rate} onChange={(e) => set({ rate: e.target.value })} className={`${field} w-full text-right`} /></Labelled>
        <Labelled label="Maturity date"><input type="date" value={t.maturity} onChange={(e) => set({ maturity: e.target.value })} className={`${field} w-full`} /></Labelled>
        {rd && <Labelled label="Monthly instalment"><input inputMode="decimal" value={t.instalment} onChange={(e) => set({ instalment: e.target.value })} className={`${field} w-full text-right`} /></Labelled>}
        <Labelled label="How interest is added"><select value={t.compounding} onChange={(e) => set({ compounding: e.target.value as DepositCompounding })} className={`${field} w-full`}>{Object.entries(COMPOUNDING).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
        <Labelled label="What happens to interest"><select value={t.mode} onChange={(e) => set({ mode: e.target.value as DepositInterestMode })} className={`${field} w-full`}>{Object.entries(INTEREST_MODES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
        <AccountSelect label={rd ? 'Instalments are paid from' : 'Maturity is paid into'} value={t.payId} onChange={(v) => set({ payId: v })} accounts={payableAccounts(accounts, d.account_id)} blank="Choose an account…" />
      </div>
      {problem && <p className="text-xs text-slate-500 mt-1" role="status">{problem}</p>}
      <div className="flex justify-end mt-2"><button type="button" className={primary} disabled={problem !== null || save.isPending} onClick={() => save.mutate()}>Save terms</button></div>
      {save.isSuccess && <p className="text-xs text-emerald-700 text-right" role="status">Saved</p>}
    </details>
  )
}

/** For an FD or RD entered before deposits had terms: give it a rate and maturity date, and it gets a schedule from today. */
export function AddDepositDetails({ d, accounts, onSaved, onError }: { d: HoldingDetail; accounts: Account[]; onSaved: () => void; onError: (e: unknown) => void }) {
  const rd = d.kind === 'recurring_deposit'
  const today = localToday()
  const [t, setT] = useState<LaterTerms>(emptyLaterTerms)
  const set = (patch: Partial<LaterTerms>) => setT((x) => ({ ...x, ...patch }))
  const holds = toUnits(d.units) > 0n
  const problem = laterTermsProblem(d.kind, t, today, recordedInDeposit(d))
  const earned = interestSoFar(t, recordedInDeposit(d))
  const save = useMutation({ mutationFn: () => wwApi.updateHolding(d.id, { deposit: toLaterTerms(d.kind, t) }), onSuccess: onSaved, onError })
  const accountLabel = rd ? 'Instalments are paid from' : t.interestMode === 'kept' ? 'Account the maturity is paid into (optional)' : 'Account the interest and the maturity are paid into'
  return (
    <section aria-label="Deposit details" className="rounded-lg border border-amber-200 bg-amber-50 p-3 space-y-2">
      <p className="font-medium">{rd ? 'Add the RD’s details' : 'Add the FD’s details'}</p>
      {!holds ? (
        <p className="text-xs text-slate-600">Record the money in this deposit first, as a Buy below. Then you can add its rate and maturity date here.</p>
      ) : (
        <>
          <p className="text-xs text-slate-600">
            With its rate and maturity date, CountPanda reminds you when interest is due and when it matures{rd ? ', and posts each instalment from now on' : ''}.
            What you have already recorded stays as it is. Nothing is posted when you save, except interest the bank has already added, if you enter its balance.
          </p>
          <div className="grid gap-2 sm:grid-cols-2">
            <Labelled label="Interest rate, % a year"><input inputMode="decimal" value={t.rate} onChange={(e) => set({ rate: e.target.value })} placeholder="e.g. 7.1" className={`${field} w-full text-right`} /></Labelled>
            <Labelled label="Maturity date"><input type="date" value={t.maturity} min={today} onChange={(e) => set({ maturity: e.target.value })} className={`${field} w-full`} /></Labelled>
            {rd && <Labelled label="Monthly instalment"><input inputMode="decimal" value={t.instalment} onChange={(e) => set({ instalment: e.target.value })} className={`${field} w-full text-right`} /></Labelled>}
            <Labelled label={rd ? 'Date it was opened (optional; sets the instalment day)' : 'Date it was opened (optional)'}><input type="date" value={t.start} max={today} onChange={(e) => set({ start: e.target.value })} className={`${field} w-full`} /></Labelled>
            <Labelled label="How interest is added"><select value={t.compounding} onChange={(e) => set({ compounding: e.target.value as DepositCompounding })} className={`${field} w-full`}>{Object.entries(COMPOUNDING).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
            <Labelled label="What happens to interest"><select value={t.interestMode} onChange={(e) => set({ interestMode: e.target.value as DepositInterestMode })} className={`${field} w-full`}>{Object.entries(INTEREST_MODES).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Labelled>
            <AccountSelect label={accountLabel} value={t.payAccountId} onChange={(v) => set({ payAccountId: v })} accounts={payableAccounts(accounts, d.account_id)} blank="Choose an account…" />
            <Labelled label="Deposit or receipt number (optional)"><input value={t.ref} onChange={(e) => set({ ref: e.target.value })} className={`${field} w-full`} /></Labelled>
            <Labelled label={`Balance the bank shows today (optional; ${formatMoney(recordedInDeposit(d), d.currency)} is recorded)`}><input inputMode="decimal" value={t.balance} onChange={(e) => set({ balance: e.target.value })} className={`${field} w-full text-right`} /></Labelled>
          </div>
          {earned && <p className="text-xs text-slate-700" role="note">{formatMoney(earned, d.currency)} will be recorded today as interest earned, so the deposit matches the bank.</p>}
          {rdBalanceNote(d.kind) && t.balance.trim() !== '' && <p className="text-xs text-amber-800">{rdBalanceNote(d.kind)}</p>}
          {rdPaidTwiceNote(d.kind) && <p className="text-xs text-amber-800">{rdPaidTwiceNote(d.kind)}</p>}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-slate-600" role="status">{problem ?? ''}</p>
            <button type="button" className={`${primary} ml-auto`} disabled={problem !== null || save.isPending} onClick={() => save.mutate()}>{save.isPending ? 'Saving…' : 'Save details'}</button>
          </div>
        </>
      )}
    </section>
  )
}

const STATUS: Record<string, string> = { waiting: 'waiting', confirmed: 'confirmed', skipped: 'skipped' }

/** The card of a deposit: its terms, what is due next, the schedule, and the actions on it. */
export function DepositPanel({ d, accounts, canRecord, onChanged, onError }: { d: HoldingDetail; accounts: Account[]; canRecord: boolean; onChanged: () => void; onError: (e: unknown) => void }) {
  const dep = d.deposit!
  const today = localToday()
  const [confirming, setConfirming] = useState<DepositEvent | null>(null)
  const [closing, setClosing] = useState(false)
  const skip = useMutation({ mutationFn: (eventId: string) => wwApi.skipDepositEvent(d.id, eventId), onSuccess: onChanged, onError })
  const closed = dep.closed_on !== null
  const next = dep.next_event
  const canConfirm = (e: DepositEvent) => canRecord && !closed && e.status === 'waiting' && e.kind !== 'instalment' && e.due_date <= today
  const money = (v: string) => formatMoney(v, d.currency)
  const k = useOrgKey()
  // the investments page has this list already; it names the deposits a renewal links
  const holdings = useQuery({ queryKey: k('holdings'), queryFn: wwApi.listHoldings })
  const links = renewalLinks(d.id, dep.renewed_from_id, holdings.data ?? [])
  return (
    <div className="space-y-2" aria-label="Deposit">
      <div className="rounded-lg border border-slate-200 p-3 space-y-1">
        {dep.deposit_ref && <p className="text-xs text-slate-500">Ref {dep.deposit_ref}</p>}
        <p className="font-medium">{dep.rate ? `${Number(dep.rate)}%` : ''} · {closed ? `closed on ${dep.closed_on}` : `matures ${dep.maturity_date}`}</p>
        {links.from && <p className="text-xs text-slate-500">Renewed from {links.from}</p>}
        {links.into.length > 0 && <p className="text-xs text-slate-500">Renewed into {links.into.join(', ')}</p>}
        <dl className="grid grid-cols-2 gap-x-3 text-xs">
          <div><dt className="text-slate-500">Put in</dt><dd className="tabular-nums">{money(dep.principal)}</dd></div>
          <div><dt className="text-slate-500">Book</dt><dd className="tabular-nums">{money(dep.book_balance)}</dd></div>
        </dl>
        {d.market_value && !closed && <p className="text-xs text-slate-600">Value now ≈ <span className="text-gain tabular-nums">{money(d.market_value)}</span></p>}
        {!closed && next && (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <p className="text-sm">
              <span className="text-slate-500 text-xs mr-2">{next.due_date}</span>{eventTitle(next)}{' '}
              {!canConfirm(next) && <span className={next.kind === 'interest' ? 'text-gain' : ''}>{showsEstimate(next) ? '≈ ' : ''}{money(next.expected)}</span>}
            </p>
            {canConfirm(next) && <button type="button" className={primary} onClick={() => setConfirming(next)}>{next.kind === 'maturity' ? 'Confirm maturity' : 'Confirm interest'}</button>}
          </div>
        )}
        {dep.waiting_to_confirm > 1 && !closed && <p className="text-xs text-amber-700" role="status">{dep.waiting_to_confirm} are waiting for you to confirm.</p>}
      </div>

      <ul className="text-xs divide-y divide-slate-100" aria-label="Schedule">
        {d.events.length === 0 && <li className="py-2 text-slate-500">Nothing scheduled.</li>}
        {d.events.map((e) => (
          <li key={e.id} className="py-1.5 space-y-0.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <span className={`mr-2 ${e.overdue ? 'text-rose-600 font-medium' : 'text-slate-500'}`}>{e.due_date}</span>
                {eventTitle(e)} <span className="text-slate-400">({STATUS[e.status] ?? e.status}{e.overdue ? ', overdue' : ''})</span>
              </span>
              <span className="flex items-center gap-2">
                {e.status === 'confirmed' && e.amount !== null
                  ? <span className={`font-mono ${e.kind === 'interest' ? 'text-gain' : ''}`}>{money(e.amount)}</span>
                  : e.status === 'skipped' ? null
                  : <span className={`font-mono ${e.kind === 'interest' ? 'text-gain' : ''}`}>{showsEstimate(e) ? '≈ ' : ''}{money(e.expected)}</span>}
                {canConfirm(e) && e.id !== next?.id && <button type="button" className="px-3 min-h-[44px] text-emerald-700 hover:text-emerald-900" onClick={() => setConfirming(e)}>Confirm</button>}
                {canRecord && !closed && e.status === 'waiting' && e.kind !== 'maturity' && (
                  <button type="button" className="px-3 min-h-[44px] text-slate-600 hover:text-slate-900 disabled:opacity-50" disabled={skip.isPending} aria-label={`Skip ${eventTitle(e)} on ${e.due_date}`}
                    onClick={() => { if (window.confirm(`Skip ${eventTitle(e).toLowerCase()} on ${e.due_date}? Nothing is posted for it.`)) skip.mutate(e.id) }}>Skip</button>
                )}
              </span>
            </div>
            {e.last_error && <p className="text-rose-600" role="alert">{e.kind === 'instalment' ? 'RD instalment failed' : 'Failed'}: {e.last_error}</p>}
          </li>
        ))}
      </ul>

      {canRecord && !closed && <TermsForm d={d} accounts={accounts} onSaved={onChanged} onError={onError} />}
      {canRecord && !closed && <div className="flex justify-end"><button type="button" className="px-3 min-h-[44px] text-sm text-rose-600 hover:text-rose-800" onClick={() => setClosing(true)}>Close early</button></div>}

      {confirming && <ConfirmEventDialog holding={d} event={confirming} accounts={accounts} onClose={() => setConfirming(null)} onDone={onChanged} onError={onError} />}
      {closing && <CloseEarlyDialog holding={d} accounts={accounts} onClose={() => setClosing(false)} onDone={onChanged} onError={onError} />}
    </div>
  )
}

/** Confirm a deposit's interest or maturity from outside its page (the dashboard): loads it, then the usual dialog. */
export function ConfirmFromList({ holdingId, eventId, onClose, onDone, onError }: { holdingId: string; eventId: string; onClose: () => void; onDone: () => void; onError: (e: unknown) => void }) {
  const k = useOrgKey()
  const holding = useQuery({ queryKey: k('holding', holdingId), queryFn: () => wwApi.getHolding(holdingId) })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const event = holding.data?.events.find((e) => e.id === eventId)
  if (holding.isError) return <Dialog title="Confirm" onClose={onClose}><p className="text-sm text-rose-600">Could not load this deposit.</p></Dialog>
  if (!holding.data || !accounts.data) return <Dialog title="Confirm" onClose={onClose}><p className="text-sm text-slate-500">Loading…</p></Dialog>
  if (!event || event.status !== 'waiting') return <Dialog title="Confirm" onClose={onClose}><p className="text-sm text-slate-600">This is already done.</p></Dialog>
  return <ConfirmEventDialog holding={holding.data} event={event} accounts={accounts.data} onClose={onClose} onDone={onDone} onError={onError} />
}
