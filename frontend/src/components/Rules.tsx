import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useOrgKey } from '@/lib/store'
import { wwApi, type Account, type RuleAction, type RuleCondition } from '@/lib/api'
import { accountLabel } from '@/lib/accounts'
import { errorText } from '@/lib/errors'

const CONDITION_FIELDS = ['payee_name', 'account_id', 'category_account_id', 'date', 'amount', 'notes', 'cleared']
const ACTION_FIELDS = ['category_account_id', 'payee_name', 'notes', 'cleared', 'account_id', 'date', 'amount']
const OPERATORS = ['is', 'is_not', 'contains', 'does_not_contain', 'one_of', 'not_one_of', 'regex']

function NewRuleForm({ accounts, onDone }: { accounts: Account[]; onDone: () => void }) {
  const qc = useQueryClient()
  const k = useOrgKey()
  const [stage, setStage] = useState<'pre' | 'default' | 'post'>('default')
  const [conditions, setConditions] = useState<RuleCondition[]>([{ field: 'payee_name', op: 'contains', value: '' }])
  const [actions, setActions] = useState<RuleAction[]>([{ field: 'category_account_id', value: '' }])

  const create = useMutation({
    mutationFn: () => wwApi.createRule({ stage, conditions, actions, is_active: true }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: k('rules') })
      onDone()
    },
  })

  return (
    <div className="border border-slate-200 rounded-lg p-3 mb-3 bg-slate-50 space-y-3">
      <div className="flex items-center gap-2">
        <span className="text-sm text-slate-600">Stage</span>
        <select value={stage} onChange={(e) => setStage(e.target.value as typeof stage)} className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white">
          <option value="pre">pre</option>
          <option value="default">default</option>
          <option value="post">post</option>
        </select>
      </div>

      <div>
        <p className="text-xs font-semibold uppercase text-slate-400 mb-1">If (all match)</p>
        {conditions.map((c, i) => (
          <div key={i} className="flex flex-wrap items-center gap-1.5 mb-1.5">
            <select
              value={c.field}
              onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, field: e.target.value } : x)))}
              className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white"
            >
              {CONDITION_FIELDS.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <select
              value={c.op}
              onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, op: e.target.value } : x)))}
              className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white"
            >
              {OPERATORS.map((o) => <option key={o} value={o}>{o}</option>)}
            </select>
            <input
              value={String(c.value ?? '')}
              onChange={(e) => setConditions(conditions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))}
              placeholder="value"
              className="text-sm border border-slate-300 rounded-lg px-2 py-1 flex-1 min-w-[8rem]"
            />
            <button onClick={() => setConditions(conditions.filter((_, j) => j !== i))} type="button" aria-label="Remove" title="Remove" className="icon-btn text-slate-400 hover:bg-slate-100 hover:text-rose-600">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ))}
        <button
          onClick={() => setConditions([...conditions, { field: 'payee_name', op: 'contains', value: '' }])}
          className="text-xs text-emerald-700"
        >
          + condition
        </button>
      </div>

      <div>
        <p className="text-xs font-semibold uppercase text-slate-400 mb-1">Then</p>
        {actions.map((a, i) => (
          <div key={i} className="flex flex-wrap items-center gap-1.5 mb-1.5">
            <select
              value={a.field}
              onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, field: e.target.value } : x)))}
              className="text-sm border border-slate-300 rounded-lg px-2 py-1 bg-white"
            >
              {ACTION_FIELDS.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            {a.field === 'category_account_id' || a.field === 'account_id' ? (
              <select
                value={String(a.value ?? '')}
                onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))}
                className="text-sm border border-slate-300 rounded-lg px-2 py-1 flex-1 min-w-0 max-w-full bg-white"
              >
                <option value="">Select account…</option>
                {accounts.map((acc) => (
                  <option key={acc.id} value={acc.id}>{accountLabel(acc)}</option>
                ))}
              </select>
            ) : (
              <input
                value={String(a.value ?? '')}
                onChange={(e) => setActions(actions.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))}
                placeholder="value"
                className="text-sm border border-slate-300 rounded-lg px-2 py-1 flex-1 min-w-[8rem]"
              />
            )}
            <button onClick={() => setActions(actions.filter((_, j) => j !== i))} type="button" aria-label="Remove" title="Remove" className="icon-btn text-slate-400 hover:bg-slate-100 hover:text-rose-600">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ))}
        <button onClick={() => setActions([...actions, { field: 'category_account_id', value: '' }])} className="text-xs text-emerald-700">
          + action
        </button>
      </div>

      {create.isError && <p className="text-xs text-rose-600">{errorText(create.error, 'Failed to create rule.')}</p>}
      <div className="flex gap-2 justify-end">
        <button onClick={onDone} className="text-sm px-3 py-1.5 text-slate-500">Cancel</button>
        <button
          onClick={() => create.mutate()}
          disabled={create.isPending}
          className="text-sm px-3 py-1.5 bg-emerald-600 text-white rounded-lg disabled:opacity-50"
        >
          {create.isPending ? 'Saving…' : 'Create rule'}
        </button>
      </div>
    </div>
  )
}

export function Rules() {
  const qc = useQueryClient()
  const k = useOrgKey()
  const rules = useQuery({ queryKey: k('rules'), queryFn: wwApi.listRules })
  const accounts = useQuery({ queryKey: k('accounts'), queryFn: wwApi.listAccounts })
  const [creating, setCreating] = useState(false)

  const remove = useMutation({
    mutationFn: (id: string) => wwApi.deleteRule(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: k('rules') }),
  })

  // an account used only in projects this person cannot open is not in their list
  const actionValue = (field: string, value: unknown) =>
    accounts.data?.find((a) => a.id === value)?.name ?? (field === 'account_id' || field === 'category_account_id' ? 'an account you cannot see' : String(value))

  return (
    <div className="bg-white rounded-xl border border-slate-200 p-4">
      <div className="flex items-center justify-between mb-2">
        <h2 className="font-semibold">Rules <span className="text-slate-400 font-normal">({rules.data?.length ?? 0})</span></h2>
        {!creating && (
          <button onClick={() => setCreating(true)} className="text-sm text-emerald-700 flex items-center gap-1">
            <Plus className="h-4 w-4" />New Rule
          </button>
        )}
      </div>
      {creating && <NewRuleForm accounts={accounts.data ?? []} onDone={() => setCreating(false)} />}

      <div className="space-y-2">
        {(rules.data ?? []).map((rule) => (
          <div key={rule.id} className="border border-slate-100 rounded-lg p-3 flex items-start justify-between">
            <div className="text-sm">
              <span className="text-xs px-1.5 py-0.5 rounded bg-slate-100 text-slate-500 mr-2">{rule.stage}</span>
              <span className="text-slate-600">
                If {rule.conditions.map((c) => `${c.field} ${c.op} "${c.value}"`).join(' and ')}
              </span>
              <span className="text-slate-400"> → </span>
              <span className="text-slate-800">
                {rule.actions.map((a) => `${a.field} = ${actionValue(a.field, a.value)}`).join(', ')}
              </span>
            </div>
            <button type="button" onClick={() => remove.mutate(rule.id)} title="Delete rule" aria-label="Delete rule" className="icon-btn text-slate-400 hover:bg-slate-100 hover:text-rose-600">
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ))}
        {rules.data?.length === 0 && <p className="text-sm text-slate-500">No rules yet.</p>}
      </div>
    </div>
  )
}
