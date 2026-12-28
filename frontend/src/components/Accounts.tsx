import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, Pencil, Plus } from 'lucide-react'
import { useOrgKey, useSession, useTxnNav } from '@/lib/store'
import { accountAccess } from '@/lib/permissions'
import { formatMoney, plainDecimal } from '@/lib/money'
import { CurrencySelect } from '@/components/CurrencySelect'
import { localToday } from '@/lib/dates'
import { editRules, accountLabel } from '@/lib/accounts'
import { AccountDetailsFields } from '@/components/AccountDetailsFields'
import { StatementPasswordField } from '@/components/StatementPasswordField'
import { CardLayoutField, StatementLayouts } from '@/components/StatementLayouts'
import { BLANK_DETAILS, detailsForm, detailsPayload, detailsProblem, type DetailsForm } from '@/lib/accountDetails'
import { Ledger } from '@/components/Ledger'
import { TransactionDetail } from '@/components/TransactionDetail'
import { wwApi, type Account, type AccountCreatePayload, type AccountUpdatePayload } from '@/lib/api'
import { InfoButton } from '@/components/InfoButton'
import { DebtorPanel } from '@/components/DebtorPanel'
import { DebtReminderLevels } from '@/components/DebtReminderLevels'
import { isReceivable } from '@/lib/debt'

const TYPE_COLOR: Record<string, string> = {
  asset: 'text-emerald-700 bg-emerald-50',
  liability: 'text-rose-700 bg-rose-50',
  equity: 'text-indigo-700 bg-indigo-50',
  income: 'text-sky-700 bg-sky-50',
  expense: 'text-amber-700 bg-amber-50',
}

const ACCOUNT_TYPES = ['asset', 'liability', 'equity', 'income', 'expense'] as const
const NORMAL_BALANCES = ['debit', 'credit'] as const

/** Assets can be cash or bank; liabilities can be a card or overdraft. Auditors can't post to either. */
const canBePayment = (type: string) => type === 'asset' || type === 'liability'

function paymentLabel(type: string, long: boolean): string {
  if (type === 'liability') {
    return long
      ? 'Card or overdraft (auditors can’t post to it or its sub-accounts; not counted as cash)'
      : 'Card or overdraft'
  }
  return long
    ? 'Cash or bank account (counts as cash in the cash flow statement, with its sub-accounts)'
    : 'Cash or bank account'
}

/** A converted figure is marked "≈"; unconvertible mixed currencies show no number. */
function balanceText(a: Account): string {
  if (a.balance_mixed || a.current_balance === null) return 'mixed currencies'
  const f = formatMoney(plainDecimal(a.current_balance), a.balance_currency)
  const text = a.balance_currency ? `${a.balance_currency} ${f}` : f
  return a.balance_approx ? `≈ ${text}` : text
}

function errorDetail(err: unknown): string | null {
  const d = (err as { response?: { data?: { detail?: unknown } } } | null)?.response?.data?.detail
  return typeof d === 'string' ? d : null
}

interface AccountFormState {
  code: string
  name: string
  type: string
  normal_balance: string
  subtype: string
  currency: string
  parent_account_id: string
  opening_balance: string
  opening_as_of: string
  opening_project_id: string
  is_cash: boolean
}

const EMPTY_FORM: AccountFormState = {
  code: '',
  name: '',
  type: 'asset',
  normal_balance: 'debit',
  subtype: '',
  currency: '',
  parent_account_id: '',
  opening_balance: '0',
  opening_as_of: localToday(),
  opening_project_id: '',
  is_cash: false,
}

function NewAccountForm({ accounts, onDone }: { accounts: Account[]; onDone: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [form, setForm] = useState<AccountFormState>(EMPTY_FORM)
  const [editCode, setEditCode] = useState(false)
  const [det, setDet] = useState<DetailsForm>(BLANK_DETAILS)
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const projectId = form.opening_project_id || projects.data?.[0]?.id || ''

  const parent = accounts.find((a) => a.id === form.parent_account_id)
  const codeParams = parent ? { parent_account_id: parent.id } : { type: form.type }
  const nextCode = useQuery({
    queryKey: k('next-code', codeParams),
    queryFn: () => wwApi.nextAccountCode(codeParams),
  })

  const codeFailed = nextCode.isError
  // codes are hidden from people who can't open every project; the server picks one on save
  const codeHidden = nextCode.data?.code === ''
  const manualCode = editCode || codeFailed
  const hasOpening = Number(form.opening_balance || '0') !== 0

  const create = useMutation({
    mutationFn: () => {
      const payload: AccountCreatePayload = {
        code: manualCode && form.code ? form.code : undefined,
        name: form.name.trim(),
        subtype: form.subtype || null,
        currency: form.currency || null,
        is_cash: canBePayment(parent?.type ?? form.type) && form.is_cash,
        details: detailsPayload(det),
        parent_account_id: form.parent_account_id || null,
        // a parent supplies type and normal balance
        ...(parent ? {} : { type: form.type, normal_balance: form.normal_balance }),
        ...(hasOpening
          ? {
              opening_balance: Number(form.opening_balance),
              opening_as_of: form.opening_as_of || null,
              opening_project_id: projectId || null,
            }
          : {}),
      }
      return wwApi.createAccount(payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: k('accounts') })
      onDone()
    },
  })

  return (
    <div className="border border-slate-200 rounded-lg p-3 mb-3 bg-slate-50 grid grid-cols-2 gap-2">
      <div className="col-span-2 text-xs text-slate-600 flex items-center gap-2">
        {codeHidden ? (
          <span>The code is chosen for you when you save.</span>
        ) : manualCode ? (
          <input
            placeholder="Code"
            value={form.code}
            onChange={(e) => setForm({ ...form, code: e.target.value })}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
          />
        ) : (
          <span>Code: <span className="font-mono">{nextCode.data?.code ?? '…'}</span> (automatic)</span>
        )}
        {codeHidden ? null : codeFailed ? (
          <span className="text-rose-600">couldn't suggest a code — enter one</span>
        ) : (
          <button
            type="button"
            onClick={() => { setEditCode(!editCode); setForm({ ...form, code: editCode ? '' : nextCode.data?.code ?? '' }) }}
            className="text-emerald-700 underline"
          >
            {editCode ? 'use automatic' : 'change'}
          </button>
        )}
      </div>
      <input
        placeholder="Name"
        value={form.name}
        onChange={(e) => setForm({ ...form, name: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <select
        value={form.parent_account_id}
        onChange={(e) => { setEditCode(false); setForm({ ...form, code: '', parent_account_id: e.target.value }) }}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
      >
        <option value="">No parent (top-level)</option>
        {accounts.filter((a) => a.is_active).map((a) => (
          <option key={a.id} value={a.id}>{accountLabel(a)}</option>
        ))}
      </select>
      {!parent && (
        <>
          <select
            value={form.type}
            onChange={(e) => { setEditCode(false); setForm({ ...form, code: '', type: e.target.value }) }}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
          >
            {ACCOUNT_TYPES.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
          <select
            value={form.normal_balance}
            onChange={(e) => setForm({ ...form, normal_balance: e.target.value })}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
          >
            {NORMAL_BALANCES.map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </>
      )}
      <input
        placeholder="Subtype (optional)"
        value={form.subtype}
        onChange={(e) => setForm({ ...form, subtype: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <CurrencySelect
        value={form.currency}
        empty="Any currency"
        title="Account currency"
        onChange={(currency) => setForm({ ...form, currency })}
      />
      {canBePayment(parent?.type ?? form.type) && (
        <label className="col-span-2 flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={form.is_cash} onChange={(e) => setForm({ ...form, is_cash: e.target.checked })} />
          {paymentLabel(parent?.type ?? form.type, true)}
        </label>
      )}
      <AccountDetailsFields value={det} onChange={setDet} />
      <span className="flex items-center gap-1">
        <input
          placeholder="Opening balance"
          type="number"
          step="0.01"
          value={form.opening_balance}
          onChange={(e) => setForm({ ...form, opening_balance: e.target.value })}
          className="min-w-0 flex-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5"
        />
        <InfoButton id="field.openingBalance" align="right" />
      </span>
      {hasOpening && (
        <>
          <input
            type="date"
            title="Opening balance as of"
            value={form.opening_as_of}
            onChange={(e) => setForm({ ...form, opening_as_of: e.target.value })}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
          />
          <select
            title="Opening balance project"
            value={projectId}
            onChange={(e) => setForm({ ...form, opening_project_id: e.target.value })}
            className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
          >
            {(projects.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </>
      )}
      {create.isError && (
        <p className="col-span-2 text-xs text-rose-600">{errorDetail(create.error) ?? 'Failed to create account.'}</p>
      )}
      <div className="col-span-2 flex gap-2 justify-end">
        <button onClick={onDone} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
        <button
          onClick={() => create.mutate()}
          disabled={!form.name || (manualCode && !form.code) || (!manualCode && !nextCode.data) || create.isPending || detailsProblem(det) !== null}
          className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
        >
          {create.isPending ? 'Creating…' : 'Create'}
        </button>
      </div>
    </div>
  )
}

function EditAccountForm({ account, accounts, onDone }: { account: Account; accounts: Account[]; onDone: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [form, setForm] = useState({
    name: account.name,
    subtype: account.subtype ?? '',
    currency: account.currency ?? '',
    parent_account_id: account.parent_account_id ?? '',
    opening_balance: account.opening_balance,
    // '' keeps the opening entry in its current project
    opening_project_id: '',
    is_active: account.is_active,
    is_cash: account.is_cash,
  })
  const [det, setDet] = useState<DetailsForm>(() => detailsForm(account))
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })
  const hasOpening = Number(form.opening_balance || '0') !== 0

  const update = useMutation({
    mutationFn: () => {
      const payload: AccountUpdatePayload = {
        name: form.name,
        subtype: form.subtype || null,
        currency: form.currency || null,
        parent_account_id: form.parent_account_id || null,
        opening_balance: Number(form.opening_balance || '0'),
        ...(hasOpening && form.opening_project_id ? { opening_project_id: form.opening_project_id } : {}),
        is_active: form.is_active,
        details: detailsPayload(det),
        ...(canBePayment(account.type) ? { is_cash: form.is_cash } : {}),
      }
      return wwApi.updateAccount(account.id, payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: k('accounts') })
      onDone()
    },
  })

  const sameTypeParents = accounts.filter((a) => a.is_active && a.type === account.type && a.id !== account.id)

  const rules = editRules(account)
  const save = () => {
    if (form.name.trim() && !update.isPending && detailsProblem(det) === null) update.mutate()
  }

  return (
    <div
      className="border border-slate-200 rounded-lg p-3 mb-2 bg-slate-50 grid grid-cols-2 gap-2"
      onKeyDown={(e) => {
        if (e.key === 'Escape') onDone()
      }}
    >
      {account.code && (
        <label className="text-xs text-slate-500">
          Code
          <input
            value={account.code}
            readOnly
            tabIndex={-1}
            title={rules.codeNote}
            className="mt-1 w-full text-sm font-mono border border-slate-200 rounded-lg px-2 py-1.5 bg-slate-100 text-slate-500"
          />
          <span className="block mt-0.5 text-xs text-slate-400">{rules.codeNote}</span>
        </label>
      )}
      <label className="text-xs text-slate-500">
        Name
        <input
          autoFocus
          placeholder="Name"
          value={form.name}
          disabled={!rules.canRename}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          onKeyDown={(e) => {
            if (e.key === 'Enter') save()
          }}
          maxLength={200}
          className="mt-1 w-full text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white disabled:bg-slate-100 disabled:text-slate-500"
        />
        {rules.nameNote && <span className="block mt-0.5 text-xs text-slate-400">{rules.nameNote}</span>}
      </label>
      <select
        value={form.parent_account_id}
        onChange={(e) => setForm({ ...form, parent_account_id: e.target.value })}
        disabled={account.system_locked}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white disabled:opacity-50"
      >
        <option value="">No parent (top-level)</option>
        {sameTypeParents.map((a) => (
          <option key={a.id} value={a.id}>{accountLabel(a)}</option>
        ))}
      </select>
      <input
        placeholder="Subtype (optional)"
        value={form.subtype}
        onChange={(e) => setForm({ ...form, subtype: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <CurrencySelect
        value={form.currency}
        empty="Any currency"
        title="Account currency"
        onChange={(currency) => setForm({ ...form, currency })}
      />
      <AccountDetailsFields value={det} onChange={setDet} />
      {det.kind === 'card' && account.normal_balance === 'credit' && <StatementPasswordField account={account} />}
      {det.kind === 'card' && account.normal_balance === 'credit' && <CardLayoutField account={account} />}
      {det.kind === 'card' && account.normal_balance === 'credit' && <StatementLayouts />}
      <span className="flex items-center gap-1">
        <input
          placeholder="Opening balance"
          type="number"
          step="0.01"
          value={form.opening_balance}
          onChange={(e) => setForm({ ...form, opening_balance: e.target.value })}
          className="min-w-0 flex-1 text-sm border border-slate-300 rounded-lg px-2 py-1.5"
        />
        <InfoButton id="field.openingBalance" align="right" />
      </span>
      {hasOpening && (projects.data?.length ?? 0) > 1 && (
        <select
          title="Project of the opening balance"
          value={form.opening_project_id}
          onChange={(e) => setForm({ ...form, opening_project_id: e.target.value })}
          className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
        >
          <option value="">Opening balance: keep its project</option>
          {(projects.data ?? []).map((p) => (
            <option key={p.id} value={p.id}>Move opening balance to {p.name}</option>
          ))}
        </select>
      )}
      <label className="flex items-center gap-2 text-sm text-slate-600">
        <input
          type="checkbox"
          checked={form.is_active}
          onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
        />
        Active
      </label>
      {canBePayment(account.type) && (
        <label className="col-span-2 flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={form.is_cash} onChange={(e) => setForm({ ...form, is_cash: e.target.checked })} />
          {paymentLabel(account.type, false)}
        </label>
      )}
      {update.isError && (
        <p className="col-span-2 text-xs text-rose-600">{errorDetail(update.error) ?? 'Failed to update account.'}</p>
      )}
      <div className="col-span-2 flex gap-2 justify-end">
        <button onClick={onDone} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
        <button
          onClick={save}
          disabled={!form.name.trim() || update.isPending || detailsProblem(det) !== null}
          className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
        >
          {update.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </div>
  )
}

export function Accounts() {
  const k = useOrgKey()
  const q = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [ledgerId, setLedgerId] = useState<string | null>(null)
  const [openTxn, setOpenTxn] = useState<string | null>(null)
  const ask = useTxnNav((s) => s.ask)
  const canManage = accountAccess(useSession((s) => s.permissions)).canManage
  const [remindersId, setRemindersId] = useState<string | null>(null)
  const [levelsOpen, setLevelsOpen] = useState(false)
  // the reminders panel shows WhatsApp controls only while CountPanda can send WhatsApp
  const viewing = useSession((s) => s.viewingAs)
  const sub = useSession((s) => s.claims?.sub)
  const notifications = useQuery({ queryKey: ['my-notifications', sub], queryFn: wwApi.myNotifications, enabled: canManage && !viewing && remindersId !== null })

  if (ledgerId) {
    return (
      <div className={openTxn ? 'grid gap-4 lg:grid-cols-[1fr_380px]' : ''}>
        <Ledger accountId={ledgerId} onClose={() => setLedgerId(null)} onOpenTransaction={setOpenTxn} />
        {openTxn && (
          <TransactionDetail
            id={openTxn}
            onClose={() => setOpenTxn(null)}
            onOpen={setOpenTxn}
            onEdit={(t) => ask({ id: t.id, action: 'edit' })}
            onCorrect={(t) => ask({ id: t.id, action: 'correct' })}
            onDuplicate={(t) => ask({ id: t.id, action: 'duplicate' })}
          />
        )}
      </div>
    )
  }

  if (q.isLoading) return <p className="text-sm text-slate-500">Loading accounts…</p>
  if (q.isError) return <p className="text-sm text-rose-600">Failed to load accounts.</p>

  const rows = q.data ?? []
  const byParent = new Map<string | null, Account[]>()
  for (const a of rows) {
    const k = a.parent_account_id ?? null
    byParent.set(k, [...(byParent.get(k) ?? []), a])
  }

  const render = (parent: string | null, depth: number) =>
    (byParent.get(parent) ?? [])
      .sort((a, b) => a.code.localeCompare(b.code))
      .map((a) =>
        editingId === a.id ? (
          <EditAccountForm key={a.id} account={a} accounts={rows} onDone={() => setEditingId(null)} />
        ) : (
          <div key={a.id}>
            <div
              className="flex items-center gap-2 py-1.5 border-b border-slate-100 hover:bg-slate-50"
              style={{ paddingLeft: depth * 20 }}
            >
              {a.code && <span className="text-xs font-mono text-slate-400 w-12 shrink-0">{a.code}</span>}
              <button
                onClick={() => setLedgerId(a.id)}
                className={`text-sm text-left hover:underline ${a.is_heading ? 'font-bold' : ''} ${a.is_active ? 'text-slate-800' : 'text-slate-400 line-through'}`}
              >
                {a.name}
              </button>
              {/* on phones the bold name already marks a heading, and the row needs the room */}
              {a.is_heading && <span className="hidden sm:inline text-xs text-slate-400">heading</span>}
              {/* on phones the type shows on headings only; rows under a heading share its type */}
              <span className={`${a.is_heading || depth === 0 ? '' : 'hidden sm:inline'} text-xs font-medium px-1.5 py-0.5 rounded ${TYPE_COLOR[a.type] ?? 'bg-slate-100'}`}>
                {a.type}
              </span>
              <span className={`ml-auto text-sm font-mono text-slate-700 ${a.is_heading ? 'font-bold' : ''}`}>
                {balanceText(a)}
              </span>
              {canManage && isReceivable(a, rows) && (
                <button
                  onClick={() => setRemindersId(remindersId === a.id ? null : a.id)}
                  title="Reminders to the person who owes on this account"
                  aria-expanded={remindersId === a.id}
                  className="shrink-0 flex items-center gap-1 text-xs text-slate-500 hover:text-emerald-700 border border-slate-200 hover:border-emerald-300 rounded-md px-1.5 py-0.5"
                >
                  <Bell className="h-3 w-3" />Reminders
                </button>
              )}
              {canManage && (
                <button
                  onClick={() => setEditingId(a.id)}
                  title="Rename or edit this account"
                  className="shrink-0 flex items-center gap-1 text-xs text-slate-500 hover:text-emerald-700 border border-slate-200 hover:border-emerald-300 rounded-md px-1.5 py-0.5"
                >
                  <Pencil className="h-3 w-3" />Edit
                </button>
              )}
            </div>
            {remindersId === a.id && (
              <div className="py-2" style={{ paddingLeft: depth * 20 }}>
                <DebtorPanel accountId={a.id} whatsappAvailable={notifications.data?.whatsapp_available ?? false} />
              </div>
            )}
            {render(a.id, depth + 1)}
          </div>
        ),
      )

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <h2 className="font-semibold">Chart of Accounts <span className="text-slate-400 font-normal">({rows.length})</span></h2>
        <div className="flex items-center gap-3">
          {canManage && (
            <button onClick={() => setLevelsOpen(!levelsOpen)} aria-expanded={levelsOpen} className="text-sm text-emerald-700 flex items-center gap-1">
              <Bell className="h-4 w-4" />Reminder levels
            </button>
          )}
          {!creating && canManage && (
            <button onClick={() => setCreating(true)} className="text-sm text-emerald-700 flex items-center gap-1">
              <Plus className="h-4 w-4" />New Account
            </button>
          )}
        </div>
      </div>
      {canManage && levelsOpen && <DebtReminderLevels />}
      {creating && <NewAccountForm accounts={rows} onDone={() => setCreating(false)} />}
      {render(null, 0)}
    </div>
  )
}
