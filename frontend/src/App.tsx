import { useEffect, useState } from 'react'
import { Wallet } from 'lucide-react'
import { useSession, useTxnNav } from '@/lib/store'
import { canSeeTab } from '@/lib/permissions'
import { CallbackError, handleCallback, refreshAccessToken, tokenStore } from '@/lib/auth'
import { Login } from '@/components/Login'
import { Accounts } from '@/components/Accounts'
import { Instruments } from '@/components/Instruments'
import { Budgets } from '@/components/Budgets'
import { EnvelopeBudget } from '@/components/EnvelopeBudget'
import { Vaults } from '@/components/Vaults'
import { Transactions } from '@/components/Transactions'
import { Rules } from '@/components/Rules'
import { Reports } from '@/components/reports/Reports'
import { Import } from '@/components/Import'
import { Members } from '@/components/Members'
import { Projects } from '@/components/Projects'
import { OrgSwitcher } from '@/components/OrgSwitcher'
import { OrgCurrencyGate } from '@/components/OrgCurrencyGate'

const TABS = [
  { key: 'transactions', label: 'Transactions', Component: Transactions },
  { key: 'accounts', label: 'Accounts', Component: Accounts },
  { key: 'envelope', label: 'Envelope Budget', Component: EnvelopeBudget },
  { key: 'budgets', label: 'Budgets', Component: Budgets },
  { key: 'rules', label: 'Rules', Component: Rules },
  { key: 'reports', label: 'Reports', Component: Reports },
  { key: 'import', label: 'Import', Component: Import },
  { key: 'instruments', label: 'Instruments', Component: Instruments },
  { key: 'vaults', label: 'Vaults', Component: Vaults },
  { key: 'projects', label: 'Projects', Component: Projects },
  { key: 'members', label: 'Members', Component: Members },
] as const

type TabKey = (typeof TABS)[number]['key']

type BootState = 'loading' | 'callback' | 'ready'

export default function App() {
  const { claims, orgId, permissions, setClaims } = useSession()
  const [tab, setTab] = useState<TabKey>('transactions')
  const [boot, setBoot] = useState<BootState>('loading')
  const txnRequest = useTxnNav((s) => s.request)
  useEffect(() => {
    if (txnRequest && txnRequest.action !== 'open') setTab('transactions')
  }, [txnRequest])
  const [callbackError, setCallbackError] = useState<string | null>(null)

  useEffect(() => {
    async function boot() {
      if (window.location.pathname === '/callback') {
        setBoot('callback')
        const params = new URLSearchParams(window.location.search)
        const code = params.get('code')
        const state = params.get('state')
        try {
          if (!code || !state) throw new CallbackError('missing code/state in callback URL')
          const newClaims = await handleCallback(code, state)
          setClaims(newClaims)
        } catch (err) {
          setCallbackError(err instanceof Error ? err.message : 'login failed')
        } finally {
          window.history.replaceState({}, '', '/')
          setBoot('ready')
        }
        return
      }

      // On a fresh load with a persisted refresh token (e.g. after a full browser
      // restart) but no in-memory access token, silently mint a new access token.
      // Zustand's `persist` hydrates from localStorage synchronously before React
      // renders, so `useSession.getState()` here already reflects any prior session.
      const { claims: persistedClaims } = useSession.getState()
      if (persistedClaims && !tokenStore.getAccessToken()) {
        const ok = await refreshAccessToken()
        if (!ok) setClaims(null)
      }
      setBoot('ready')
    }
    void boot()
    // Intentionally runs once on mount only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (boot === 'loading' || boot === 'callback') {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 text-sm text-slate-500">
        {callbackError ? (
          <div className="text-center">
            <p className="text-red-600 mb-2">Sign-in failed: {callbackError}</p>
            <button onClick={() => window.location.assign('/')} className="text-emerald-700 underline">
              Try again
            </button>
          </div>
        ) : (
          'Signing in…'
        )}
      </div>
    )
  }

  if (!claims) return <Login />

  const visibleTabs = TABS.filter((t) => canSeeTab(t.key, permissions))
  // entry needs room for the line columns beside the list
  const width = (visibleTabs.find((t) => t.key === tab)?.key ?? 'transactions') === 'transactions' ? 'max-w-7xl' : 'max-w-5xl'

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className={`mx-auto ${width} px-6 py-3 flex items-center justify-between`}>
          <div className="flex items-center gap-2">
            <Wallet className="h-6 w-6 text-emerald-600" />
            <span className="text-lg font-bold">WorthWise</span>
          </div>
          <OrgSwitcher />
        </div>
      </header>

      <main className={`mx-auto ${width} px-6 py-6`}>
        {!orgId ? (
          <p className="text-sm text-slate-500">No organization selected. Sign out and back in, or pick one above.</p>
        ) : (
          <OrgCurrencyGate>
            <div className="flex gap-1 mb-4 flex-wrap no-print">
              {visibleTabs.map(({ key, label }) => (
                <button
                  key={key}
                  onClick={() => setTab(key)}
                  className={`px-3 py-1.5 text-sm font-medium rounded-lg ${tab === key ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
                >
                  {label}
                </button>
              ))}
            </div>
            {(() => {
              const Active = visibleTabs.find((t) => t.key === tab)?.Component ?? Transactions
              return <Active />
            })()}
          </OrgCurrencyGate>
        )}
      </main>
    </div>
  )
}
