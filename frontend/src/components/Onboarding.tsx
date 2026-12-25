import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOrgKey, useSession } from '@/lib/store'
import { wwApi, type Account } from '@/lib/api'
import { CurrencySelect } from '@/components/CurrencySelect'
import { OtherOrgsNotice } from '@/components/OtherOrgsNotice'
import { RestoreBackup } from '@/components/RestoreBackup'
import { errorText } from '@/components/TransactionForm'
import { localToday } from '@/lib/dates'
import { goToTab } from '@/lib/nav'
import {
  ORG_TYPES, hasContent, openingRowProblem, projectNameFor, useOnboarding,
  type OpeningRow, type OrgType,
} from '@/lib/onboarding'
import { normalizeAmount } from '@/lib/txnForm'

const field = 'text-sm border border-slate-300 rounded-lg px-2 py-1.5'
const primary = 'px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-sm rounded-lg'
const STEPS = ['Your organization', 'First project', 'Bank accounts', 'Invite people', 'Done']
const CONSOLE_URL = import.meta.env.VITE_AUTHYANTRA_CONSOLE_URL as string | undefined

const monthName = (m: number) => new Date(2000, m - 1, 1).toLocaleString(undefined, { month: 'long' })

/** A short guide for a new organization: currency and chart, first project, bank accounts, people. */
export function Onboarding() {
  const k = useOrgKey()
  const qc = useQueryClient()
  const orgId = useSession((s) => s.orgId)
  const finish = useOnboarding((s) => s.set)
  const settings = useQuery({ queryKey: k('settings'), queryFn: wwApi.orgSettings })
  const projects = useQuery({ queryKey: k('projects'), queryFn: wwApi.listProjects })

  const [step, setStep] = useState(0)
  const [type, setType] = useState<OrgType>('personal')
  const [currency, setCurrency] = useState('')
  const [month, setMonth] = useState<number | null>(null)
  const [projectName, setProjectName] = useState('')
  const [projectCurrency, setProjectCurrency] = useState('')
  const [rows, setRows] = useState<OpeningRow[]>([{ name: '', currency: '', balance: '' }])
  const [cash, setCash] = useState('')
  const [asOf, setAsOf] = useState(localToday())
  const [made, setMade] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)

  const baseCurrency = currency || settings.data?.base_currency || ''
  const fiscal = month ?? settings.data?.fiscal_year_start_month ?? 1
  const project = projects.data?.[0]
  const fail = (e: unknown) => setError(errorText(e, 'That did not work. Please try again.'))
  const refresh = () => {
    for (const key of ['settings', 'projects', 'accounts']) void qc.invalidateQueries({ queryKey: k(key) })
  }

  const saveOrg = useMutation({
    mutationFn: async () => {
      if (baseCurrency !== settings.data?.base_currency) await wwApi.setBaseCurrency(baseCurrency)
      await wwApi.setFiscalYear(fiscal)
      if (type !== 'personal') await wwApi.applyChartTemplate(type)
    },
    onSuccess: () => { setError(null); refresh(); setProjectName(projectNameFor(type)); setProjectCurrency(baseCurrency); setStep(1) },
    onError: fail,
  })

  const saveProject = useMutation({
    mutationFn: () => wwApi.createProject({ name: projectName.trim(), base_currency: projectCurrency || baseCurrency }),
    onSuccess: () => { setError(null); refresh(); setStep(2) },
    onError: fail,
  })

  const saveBalances = useMutation({
    mutationFn: async () => {
      const target = project ?? (await wwApi.listProjects())[0]
      const accounts = await wwApi.listAccounts()
      const byCode = new Map<string, Account>(accounts.map((a) => [a.code, a]))
      const done: string[] = []
      const cashAmount = normalizeAmount(cash)
      if (cashAmount && Number(cashAmount) > 0) {
        const box = byCode.get('1110')
        if (box) {
          await wwApi.updateAccount(box.id, { opening_balance: Number(cashAmount), opening_as_of: asOf, opening_project_id: target.id })
          done.push(`Cash on Hand: ${cashAmount}`)
        }
      }
      const bank = byCode.get('1120')
      for (const r of rows.filter(hasContent)) {
        const amount = normalizeAmount(r.balance)
        await wwApi.createAccount({
          name: r.name.trim(), parent_account_id: bank?.id ?? null, currency: r.currency,
          ...(amount && Number(amount) > 0 ? { opening_balance: Number(amount), opening_as_of: asOf, opening_project_id: target.id } : {}),
          ...(bank ? {} : { type: 'asset', is_cash: true }),
        })
        done.push(`${r.name.trim()}${amount ? `: ${r.currency} ${amount}` : ''}`)
      }
      return done
    },
    onSuccess: (done) => { setError(null); setMade(done); refresh(); setStep(3) },
    onError: fail,
  })

  const members = useQuery({ queryKey: k('members'), queryFn: wwApi.listMembers, enabled: step === 3 })
  const manageUrl = members.data?.[0]?.manage_url ?? CONSOLE_URL

  const rowProblems = rows.map(openingRowProblem).filter(Boolean)
  const done = () => {
    if (orgId) finish(orgId, 'done')
    goToTab('dashboard')
  }

  if (settings.isLoading) return <p className="text-sm text-slate-500">Loading…</p>

  return (
    <>
    <OtherOrgsNotice />
    <RestoreBackup />
    <div className="max-w-2xl mx-auto bg-white rounded-xl border border-slate-200 p-5 space-y-4">
      <div>
        <h2 className="font-semibold text-lg">Set up CountPanda</h2>
        <ol className="flex flex-wrap gap-x-3 gap-y-1 mt-2 text-xs" aria-label="Steps">
          {STEPS.map((s, i) => (
            <li key={s} aria-current={i === step ? 'step' : undefined} className={i === step ? 'font-semibold text-emerald-700' : i < step ? 'text-slate-500' : 'text-slate-400'}>
              {i + 1}. {s}
            </li>
          ))}
        </ol>
      </div>

      {step === 0 && (
        <section className="space-y-3">
          <p className="text-sm text-slate-600">Who are you keeping accounts for? This sets up a suitable list of accounts, which you can change later.</p>
          <fieldset className="space-y-2">
            <legend className="sr-only">Kind of organization</legend>
            {ORG_TYPES.map((t) => (
              <label key={t.value} className={`flex items-start gap-2 rounded-lg border p-2.5 cursor-pointer ${type === t.value ? 'border-emerald-400 bg-emerald-50/40' : 'border-slate-200'}`}>
                <input type="radio" name="org-type" className="mt-1" checked={type === t.value} onChange={() => setType(t.value)} />
                <span><span className="block text-sm font-medium">{t.label}</span><span className="block text-xs text-slate-500">{t.hint}</span></span>
              </label>
            ))}
          </fieldset>
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-44">Main currency</span>
            <CurrencySelect value={baseCurrency} onChange={setCurrency} title="Main currency" />
          </label>
          <p className="text-xs text-slate-500 -mt-1">Totals are shown in this currency. Each project can keep its books in another.</p>
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-44">Financial year starts in</span>
            <select aria-label="Financial year starts in" value={fiscal} onChange={(e) => setMonth(Number(e.target.value))} className={field}>
              {Array.from({ length: 12 }, (_, i) => <option key={i} value={i + 1}>{monthName(i + 1)}</option>)}
            </select>
          </label>
          <div className="flex justify-end">
            <button type="button" className={primary} disabled={!baseCurrency || saveOrg.isPending} onClick={() => { setError(null); saveOrg.mutate() }}>
              {saveOrg.isPending ? 'Saving…' : 'Next'}
            </button>
          </div>
        </section>
      )}

      {step === 1 && (
        <section className="space-y-3">
          <p className="text-sm text-slate-600">
            A project is a set of books, for example one country, one business or one person. You can add more later under Projects.
          </p>
          {project ? (
            <p className="text-sm bg-slate-50 rounded-lg p-3">You already have a project: <b>{project.name}</b> ({project.base_currency}).</p>
          ) : (
            <>
              <label className="flex flex-wrap items-center gap-2 text-sm">
                <span className="w-44">Project name</span>
                <input aria-label="Project name" value={projectName} onChange={(e) => setProjectName(e.target.value)} className={`${field} flex-1 min-w-[10rem]`} />
              </label>
              <label className="flex flex-wrap items-center gap-2 text-sm">
                <span className="w-44">Project currency</span>
                <CurrencySelect value={projectCurrency || baseCurrency} onChange={setProjectCurrency} title="Project currency" />
              </label>
            </>
          )}
          <div className="flex justify-end">
            <button type="button" className={primary} disabled={saveProject.isPending || (!project && !projectName.trim())} onClick={() => (project ? setStep(2) : (setError(null), saveProject.mutate()))}>
              {saveProject.isPending ? 'Saving…' : 'Next'}
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="space-y-3">
          <p className="text-sm text-slate-600">What do you have today? Opening balances start your books at the right figures. You can skip this and add them under Accounts.</p>
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-44">Balances as of</span>
            <input type="date" aria-label="Balances as of" value={asOf} onChange={(e) => setAsOf(e.target.value)} className={field} />
          </label>
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <span className="w-44">Cash in hand ({project?.base_currency ?? baseCurrency})</span>
            <input aria-label="Cash in hand" inputMode="decimal" value={cash} onChange={(e) => setCash(e.target.value)} placeholder="0" className={`${field} w-36 text-right`} />
          </label>
          <div className="space-y-2">
            <p className="text-xs font-medium text-slate-600">Bank accounts</p>
            {rows.map((r, i) => (
              <div key={i} className="flex flex-wrap items-center gap-2">
                <input aria-label="Bank account name" value={r.name} placeholder="Bank account name" onChange={(e) => { const v = e.target.value; setRows((x) => x.map((y, j) => (j === i ? { ...y, name: v } : y))) }} className={`${field} flex-1 min-w-[10rem]`} />
                <CurrencySelect value={r.currency} onChange={(c) => setRows((x) => x.map((y, j) => (j === i ? { ...y, currency: c } : y)))} title="Account currency" className={`${field} max-w-[9rem]`} />
                <input aria-label="Balance" inputMode="decimal" value={r.balance} placeholder="balance" onChange={(e) => { const v = e.target.value; setRows((x) => x.map((y, j) => (j === i ? { ...y, balance: v } : y))) }} className={`${field} w-32 text-right`} />
              </div>
            ))}
            <button type="button" className="text-xs text-emerald-700" onClick={() => setRows((x) => [...x, { name: '', currency: projectCurrency || baseCurrency, balance: '' }])}>+ add another bank account</button>
          </div>
          {rowProblems[0] && <p className="text-xs text-slate-500" role="status">{rowProblems[0]}</p>}
          <div className="flex justify-between">
            <button type="button" className="text-sm text-slate-500 hover:text-slate-800" onClick={() => setStep(3)}>Skip this step</button>
            <button type="button" className={primary} disabled={saveBalances.isPending || rowProblems.length > 0} onClick={() => { setError(null); saveBalances.mutate() }}>
              {saveBalances.isPending ? 'Saving…' : 'Next'}
            </button>
          </div>
        </section>
      )}

      {step === 3 && (
        <section className="space-y-3">
          {made.length > 0 && <p className="text-xs text-emerald-700" role="status">Added: {made.join('; ')}.</p>}
          <p className="text-sm text-slate-600">
            People are invited and given roles in authYantra, which handles sign-in for CountPanda. Once they join, you choose which
            projects each of them can see under Members.
          </p>
          {manageUrl ? (
            <a href={manageUrl} target="_blank" rel="noreferrer" className="inline-block text-sm text-emerald-700 hover:underline">Open authYantra to invite people →</a>
          ) : (
            <p className="text-xs text-slate-500">Ask your administrator for the authYantra address, or invite people later from Members.</p>
          )}
          <div className="flex justify-between">
            <button type="button" className="text-sm text-slate-500 hover:text-slate-800" onClick={() => setStep(4)}>Skip this step</button>
            <button type="button" className={primary} onClick={() => setStep(4)}>Next</button>
          </div>
        </section>
      )}

      {step === 4 && (
        <section className="space-y-3">
          <p className="text-sm">You are ready. Here is what to do next:</p>
          <ul className="text-sm text-slate-600 list-disc pl-5 space-y-1">
            <li>Enter your first transaction under <b>Transactions</b>.</li>
            <li>For salary, rent or bills that repeat, choose <b>Repeat…</b> on a transaction.</li>
            <li>If you work in more than one currency, add exchange rates under <b>Reports → Exchange rates</b>.</li>
          </ul>
          <div className="flex justify-end"><button type="button" className={primary} onClick={done}>Go to the dashboard</button></div>
        </section>
      )}

      {error && <p className="text-sm text-rose-600" role="alert">{error}</p>}
    </div>
    </>
  )
}
