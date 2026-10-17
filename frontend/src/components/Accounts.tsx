import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Account, type AccountCreatePayload, type AccountUpdatePayload } from '@/lib/api'

const TYPE_COLOR: Record<string, string> = {
  asset: 'text-emerald-700 bg-emerald-50',
  liability: 'text-rose-700 bg-rose-50',
  equity: 'text-indigo-700 bg-indigo-50',
  income: 'text-sky-700 bg-sky-50',
  expense: 'text-amber-700 bg-amber-50',
}

const ACCOUNT_TYPES = ['asset', 'liability', 'equity', 'income', 'expense'] as const
const NORMAL_BALANCES = ['debit', 'credit'] as const

function formatMoney(amount: string, currency: string | null): string {
  const n = Number(amount)
  const formatted = n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  return currency ? `${currency} ${formatted}` : formatted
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
}

function NewAccountForm({ accounts, onDone }: { accounts: Account[]; onDone: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [form, setForm] = useState<AccountFormState>(EMPTY_FORM)

  const create = useMutation({
    mutationFn: () => {
      const payload: AccountCreatePayload = {
        code: form.code,
        name: form.name,
        type: form.type,
        normal_balance: form.normal_balance,
        subtype: form.subtype || null,
        currency: form.currency || null,
        parent_account_id: form.parent_account_id || null,
        opening_balance: Number(form.opening_balance || '0'),
      }
      return wwApi.createAccount(payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: k('accounts') })
      onDone()
    },
  })

  const sameTypeParents = accounts.filter((a) => a.type === form.type)

  return (
    <div className="border border-slate-200 rounded-lg p-3 mb-3 bg-slate-50 grid grid-cols-2 gap-2">
      <input
        placeholder="Code (e.g. 1150)"
        value={form.code}
        onChange={(e) => setForm({ ...form, code: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <input
        placeholder="Name"
        value={form.name}
        onChange={(e) => setForm({ ...form, name: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <select
        value={form.type}
        onChange={(e) => setForm({ ...form, type: e.target.value, parent_account_id: '' })}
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
      <select
        value={form.parent_account_id}
        onChange={(e) => setForm({ ...form, parent_account_id: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
      >
        <option value="">No parent (top-level)</option>
        {sameTypeParents.map((a) => (
          <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
        ))}
      </select>
      <input
        placeholder="Subtype (optional)"
        value={form.subtype}
        onChange={(e) => setForm({ ...form, subtype: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <input
        placeholder="Currency (optional, e.g. INR)"
        value={form.currency}
        onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })}
        maxLength={3}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <input
        placeholder="Opening balance"
        type="number"
        step="0.01"
        value={form.opening_balance}
        onChange={(e) => setForm({ ...form, opening_balance: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      {create.isError && (
        <p className="col-span-2 text-xs text-rose-600">Failed to create account.</p>
      )}
      <div className="col-span-2 flex gap-2 justify-end">
        <button onClick={onDone} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
        <button
          onClick={() => create.mutate()}
          disabled={!form.code || !form.name || create.isPending}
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
    is_active: account.is_active,
  })

  const update = useMutation({
    mutationFn: () => {
      const payload: AccountUpdatePayload = {
        name: form.name,
        subtype: form.subtype || null,
        currency: form.currency || null,
        parent_account_id: form.parent_account_id || null,
        opening_balance: Number(form.opening_balance || '0'),
        is_active: form.is_active,
      }
      return wwApi.updateAccount(account.id, payload)
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: k('accounts') })
      onDone()
    },
  })

  const sameTypeParents = accounts.filter((a) => a.type === account.type && a.id !== account.id)

  return (
    <div className="border border-slate-200 rounded-lg p-3 mb-2 bg-slate-50 grid grid-cols-2 gap-2">
      <input
        placeholder="Name"
        value={form.name}
        onChange={(e) => setForm({ ...form, name: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <select
        value={form.parent_account_id}
        onChange={(e) => setForm({ ...form, parent_account_id: e.target.value })}
        disabled={account.system_locked}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white disabled:opacity-50"
      >
        <option value="">No parent (top-level)</option>
        {sameTypeParents.map((a) => (
          <option key={a.id} value={a.id}>{a.code} — {a.name}</option>
        ))}
      </select>
      <input
        placeholder="Subtype (optional)"
        value={form.subtype}
        onChange={(e) => setForm({ ...form, subtype: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <input
        placeholder="Currency (optional)"
        value={form.currency}
        onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })}
        maxLength={3}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <input
        placeholder="Opening balance"
        type="number"
        step="0.01"
        value={form.opening_balance}
        onChange={(e) => setForm({ ...form, opening_balance: e.target.value })}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5"
      />
      <label className="flex items-center gap-2 text-sm text-slate-600">
        <input
          type="checkbox"
          checked={form.is_active}
          onChange={(e) => setForm({ ...form, is_active: e.target.checked })}
        />
        Active
      </label>
      {update.isError && (
        <p className="col-span-2 text-xs text-rose-600">Failed to update account.</p>
      )}
      <div className="col-span-2 flex gap-2 justify-end">
        <button onClick={onDone} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
        <button
          onClick={() => update.mutate()}
          disabled={!form.name || update.isPending}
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
              className="flex items-center gap-2 py-1.5 border-b border-slate-100 cursor-pointer hover:bg-slate-50"
              style={{ paddingLeft: depth * 20 }}
              onClick={() => setEditingId(a.id)}
            >
              <span className="text-xs font-mono text-slate-400 w-12">{a.code}</span>
              <span className={`text-sm ${a.is_active ? 'text-slate-800' : 'text-slate-400 line-through'}`}>{a.name}</span>
              <span className={`text-[10px] font-medium px-1.5 py-0.5 rounded ${TYPE_COLOR[a.type] ?? 'bg-slate-100'}`}>
                {a.type}
              </span>
              <span className="ml-auto text-sm font-mono text-slate-700">
                {formatMoney(a.current_balance, a.currency)}
              </span>
            </div>
            {render(a.id, depth + 1)}
          </div>
        ),
      )

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between mb-2">
        <h2 className="font-semibold">Chart of Accounts <span className="text-slate-400 font-normal">({rows.length})</span></h2>
        {!creating && (
          <button onClick={() => setCreating(true)} className="text-sm text-emerald-700 flex items-center gap-1">
            <Plus className="h-4 w-4" />New Account
          </button>
        )}
      </div>
      {creating && <NewAccountForm accounts={rows} onDone={() => setCreating(false)} />}
      {render(null, 0)}
    </div>
  )
}
