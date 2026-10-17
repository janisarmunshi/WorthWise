import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Wallet, LogOut, Plus } from 'lucide-react'
import { useSession } from '@/lib/store'
import { wwApi } from '@/lib/api'
import { CallbackError, handleCallback, refreshAccessToken, signOut as authSignOut, tokenStore } from '@/lib/auth'
import { Login } from '@/components/Login'
import { Accounts } from '@/components/Accounts'
import { Instruments } from '@/components/Instruments'
import { Budgets } from '@/components/Budgets'
import { EnvelopeBudget } from '@/components/EnvelopeBudget'
import { Vaults } from '@/components/Vaults'
import { Transactions } from '@/components/Transactions'
import { Rules } from '@/components/Rules'
import { Reports } from '@/components/Reports'
import { Import } from '@/components/Import'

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
] as const

type TabKey = (typeof TABS)[number]['key']

function HouseholdBar() {
  const qc = useQueryClient()
  const { claims, householdId, setHousehold, signOut } = useSession()
  const households = useQuery({ queryKey: ['households', claims?.sub], queryFn: wwApi.listHouseholds })
  const [creating, setCreating] = useState(false)
  const [name, setName] = useState('My Household')

  // Auto-select the first household once loaded.
  useEffect(() => {
    if (!householdId && households.data?.length) setHousehold(households.data[0].id)
  }, [households.data, householdId, setHousehold])

  const create = useMutation({
    mutationFn: () => wwApi.createHousehold(name, 'INR'),
    onSuccess: (h) => {
      setCreating(false)
      qc.invalidateQueries({ queryKey: ['households'] })
      setHousehold(h.id)
    },
  })

  return (
    <div className="flex items-center gap-3">
      <select
        value={householdId ?? ''}
        onChange={(e) => setHousehold(e.target.value || null)}
        className="text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-white"
      >
        {!households.data?.length && <option value="">no household</option>}
        {households.data?.map((h) => (
          <option key={h.id} value={h.id}>{h.name} ({h.base_currency})</option>
        ))}
      </select>
      {creating ? (
        <>
          <input value={name} onChange={(e) => setName(e.target.value)} className="text-sm border border-slate-300 rounded-lg px-2 py-1.5" />
          <button onClick={() => create.mutate()} className="text-sm px-2 py-1.5 bg-emerald-600 text-white rounded-lg">Create</button>
          <button onClick={() => setCreating(false)} className="text-sm text-slate-400">cancel</button>
        </>
      ) : (
        <button onClick={() => setCreating(true)} className="text-sm text-emerald-700 flex items-center gap-1"><Plus className="h-4 w-4" />household</button>
      )}
      <span className="ml-2 text-sm text-slate-500">{claims?.name ?? claims?.email ?? claims?.sub}</span>
      <button
        onClick={() => {
          authSignOut()
          signOut()
        }}
        title="Sign out"
        className="text-slate-400 hover:text-slate-700"
      >
        <LogOut className="h-4 w-4" />
      </button>
    </div>
  )
}

type BootState = 'loading' | 'callback' | 'ready'

export default function App() {
  const { claims, householdId, setClaims } = useSession()
  const [tab, setTab] = useState<TabKey>('transactions')
  const [boot, setBoot] = useState<BootState>('loading')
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

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto max-w-5xl px-6 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Wallet className="h-6 w-6 text-emerald-600" />
            <span className="text-lg font-bold">WorthWise</span>
          </div>
          <HouseholdBar />
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-6">
        {!householdId ? (
          <p className="text-sm text-slate-500">Select or create a household to begin.</p>
        ) : (
          <>
            <div className="flex gap-1 mb-4 flex-wrap">
              {TABS.map(({ key, label }) => (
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
              const Active = TABS.find((t) => t.key === tab)?.Component ?? Transactions
              return <Active />
            })()}
          </>
        )}
      </main>
    </div>
  )
}
