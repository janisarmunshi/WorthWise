import { InfoButton } from '@/components/InfoButton'
import type { InfoId } from '@/lib/info'
import { Suspense, lazy, useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { showZakatTab } from '@/lib/zakat'
import { InstallButton } from '@/components/InstallButton'
import { Logo } from '@/components/brand/Logo'
import { Menu, Monitor, Moon, Sun, X } from 'lucide-react'
import { useSession, useTxnNav } from '@/lib/store'
import { canSeeTab } from '@/lib/permissions'
import { pathForTab, tabFromPath } from '@/lib/nav'
import { nextMode, useApplyTheme, useTheme } from '@/lib/theme'
import { CallbackError, handleCallback, refreshAccessToken, tokenStore } from '@/lib/auth'
import { startsReady } from '@/lib/boot'
import { wantsAutoSignIn } from '@/lib/profile'
import { capturePageSource, captureReferrer, captureSource, sendSignupCredit, takePageSource, takeReferrer, takeSource } from '@/lib/signupSource'
import { hasNomineeToken, isNomineeAddress, keepNomineeToken, takeNomineeToken } from '@/lib/nominee'
import { NomineeWelcome, NomineeBanner } from '@/components/NomineeBanner'
import { goToTab } from '@/lib/nav'
import { wwApi } from '@/lib/api'
import { Login } from '@/components/Login'
import { Landing } from '@/components/landing/Landing'
import { resolvePublicPath } from '@/components/landing/audiences'
import { Dashboard } from '@/components/Dashboard'
import { OrgSwitcher } from '@/components/OrgSwitcher'
import { QuickAddButton } from '@/components/QuickAdd'
import { SearchButton } from '@/components/search/SearchButton'
import { Bell } from '@/components/bell/Bell'
import { SaveBrowserTimeZone } from '@/components/TimeZoneSetting'
import { OrgCurrencyGate } from '@/components/OrgCurrencyGate'

// each screen loads when first opened, so signing in does not download all of them
const Accounts = lazy(() => import('@/components/Accounts').then((m) => ({ default: m.Accounts })))
const Instruments = lazy(() => import('@/components/Instruments').then((m) => ({ default: m.Instruments })))
const Budgets = lazy(() => import('@/components/Budgets').then((m) => ({ default: m.Budgets })))
const Vaults = lazy(() => import('@/components/Vaults').then((m) => ({ default: m.Vaults })))
const Transactions = lazy(() => import('@/components/Transactions').then((m) => ({ default: m.Transactions })))
const Recurring = lazy(() => import('@/components/Recurring').then((m) => ({ default: m.Recurring })))
const Reconcile = lazy(() => import('@/components/Reconcile').then((m) => ({ default: m.Reconcile })))
const Loans = lazy(() => import('@/components/Loans').then((m) => ({ default: m.Loans })))
const Todos = lazy(() => import('@/components/Todos').then((m) => ({ default: m.Todos })))
const Investments = lazy(() => import('@/components/Investments').then((m) => ({ default: m.Investments })))
const Zakat = lazy(() => import('@/components/zakat/Zakat').then((m) => ({ default: m.Zakat })))
const Plan = lazy(() => import('@/components/Plan').then((m) => ({ default: m.Plan })))
const Activity = lazy(() => import('@/components/Activity').then((m) => ({ default: m.Activity })))
const Profile = lazy(() => import('@/components/Profile').then((m) => ({ default: m.Profile })))
const Rules = lazy(() => import('@/components/Rules').then((m) => ({ default: m.Rules })))
const Import = lazy(() => import('@/components/Import').then((m) => ({ default: m.Import })))
const Members = lazy(() => import('@/components/Members').then((m) => ({ default: m.Members })))
const Signups = lazy(() => import('@/components/Signups').then((m) => ({ default: m.Signups })))
const Projects = lazy(() => import('@/components/Projects').then((m) => ({ default: m.Projects })))
const Reports = lazy(() => import('@/components/reports/Reports').then((m) => ({ default: m.Reports })))

const TABS = [
  { key: 'dashboard', label: 'Dashboard', Component: Dashboard },
  { key: 'todos', label: 'To-dos', Component: Todos },
  { key: 'transactions', label: 'Transactions', Component: Transactions },
  { key: 'recurring', label: 'Recurring', Component: Recurring },
  { key: 'loans', label: 'Loans', Component: Loans },
  { key: 'investments', label: 'Investments', Component: Investments },
  // only for someone who switched Zakat Manager on (Profile > Optional features)
  { key: 'zakat', label: 'Zakat', Component: Zakat },
  { key: 'plan', label: 'Plan', Component: Plan },
  { key: 'accounts', label: 'Accounts', Component: Accounts },
  { key: 'reconcile', label: 'Reconcile', Component: Reconcile },
  { key: 'budgets', label: 'Budget', Component: Budgets },
  { key: 'rules', label: 'Rules', Component: Rules },
  { key: 'reports', label: 'Reports', Component: Reports },
  { key: 'import', label: 'Import', Component: Import },
  { key: 'instruments', label: 'Instruments', Component: Instruments },
  { key: 'vaults', label: 'Vaults', Component: Vaults },
  { key: 'projects', label: 'Projects', Component: Projects },
  { key: 'activity', label: 'Activity', Component: Activity },
  { key: 'members', label: 'Members', Component: Members },
  // the product team's own numbers: platform admins only
  { key: 'signups', label: 'Sign-ups', Component: Signups },
  // reached from the name in the header, not listed in the sidebar
  { key: 'profile', label: 'Profile', Component: Profile, hidden: true },
] as const

/** Screens whose title already carries its own (i). */
const OWN_INFO = new Set<string>(['budgets', 'plan'])

type TabKey = (typeof TABS)[number]['key']

type BootState = 'loading' | 'callback' | 'ready'

// a nominee email link: keep its token across sign-in, then continue on Profile
if (isNomineeAddress(window.location.pathname) && keepNomineeToken(window.location.search)) {
  // Profile opens once the nomination is accepted, so it shows the result
  window.history.replaceState({}, '', '/')
}

export default function App() {
  useApplyTheme()
  const themeMode = useTheme((s) => s.mode)
  const setThemeMode = useTheme((s) => s.set)
  const { claims, orgId, permissions, setClaims, productAdmin, viewingAs } = useSession()
  // who you are decides the tabs that are yours alone (Zakat); the same query Profile uses
  const me = useQuery({ queryKey: ['me', claims?.sub], queryFn: wwApi.me, enabled: claims != null && orgId != null && viewingAs == null })
  const [tab, setTabState] = useState<TabKey>(() => (tabFromPath(window.location.pathname, TABS.map((t) => t.key)) as TabKey | null) ?? 'dashboard')
  const [menuOpen, setMenuOpen] = useState(false)
  const setTab = (key: TabKey) => {
    if (key !== tab) window.history.pushState({}, '', pathForTab(key))
    setTabState(key)
    setMenuOpen(false)
  }
  // the Back and Forward buttons move between tabs
  useEffect(() => {
    const onPop = () => setTabState((tabFromPath(window.location.pathname, TABS.map((t) => t.key)) as TabKey | null) ?? 'dashboard')
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])
  const [boot, setBoot] = useState<BootState>(() =>
    startsReady(window.location.pathname, window.location.search, claims != null, tokenStore.getAccessToken() != null) ? 'ready' : 'loading')
  const txnRequest = useTxnNav((s) => s.request)
  useEffect(() => {
    if (txnRequest && txnRequest.action !== 'open') setTab('transactions')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [txnRequest])
  const [callbackError, setCallbackError] = useState<string | null>(null)

  // remember the campaign link a visitor arrived from, and send it once they are signed in
  useEffect(() => {
    captureSource(window.location.search)
    captureReferrer(window.location.search)
    // no tagged link: credit the audience page they arrived on, so each page's sign-ups can be compared
    const { audience, source } = resolvePublicPath(window.location.pathname)
    if (audience !== 'home') capturePageSource(source)
  }, [])
  useEffect(() => {
    if (!claims || !orgId) return
    const nomineeToken = takeNomineeToken()
    if (nomineeToken) {
      void wwApi.acceptNomination(nomineeToken)
        .then((n) => { try { sessionStorage.setItem('ww-flash', `You are now a nominee for ${n.org_name}.`) } catch { /* fine */ } })
        .catch(() => { try { sessionStorage.setItem('ww-flash', 'That nominee link is not valid any more. Ask the owner to send a new one.') } catch { /* fine */ } })
        .finally(() => goToTab('profile'))
    }
    // a campaign link wins, then a referral, then the page they landed on
    void sendSignupCredit({ referrer: takeReferrer(), source: takeSource(), page: takePageSource() }, wwApi)
  }, [claims, orgId])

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
          // back to where the sign-in round trip started (e.g. Vaults after confirming the password)
          let back = '/'
          try { back = sessionStorage.getItem('ww-return-to') || '/' } catch { /* fine */ }
          // kept a moment, not removed at once: in development this handler can run twice
          setTimeout(() => { try { sessionStorage.removeItem('ww-return-to') } catch { /* fine */ } }, 5000)
          window.history.replaceState({}, '', back)
          window.dispatchEvent(new PopStateEvent('popstate'))
          setBoot('ready')
        }
        return
      }

      // On a fresh load with a persisted refresh token (e.g. after a full browser
      // restart) but no in-memory access token, silently mint a new access token.
      // Zustand's `persist` hydrates from localStorage synchronously before React
      // renders, so `useSession.getState()` here already reflects any prior session.
      // Arriving from an invitation (?signin=1): the person who just joined must be the one signed in,
      // even when someone else used CountPanda in this browser. Drop that session; the sign-in page
      // then starts sign-in for whoever is signed in to authYantra.
      if (wantsAutoSignIn(window.location.search)) {
        tokenStore.clear()
        useSession.getState().signOut()
        setBoot('ready')
        return
      }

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

  // signed out: the public page, except when arriving from an invitation (sign-in starts at once)
  if (!claims) {
    if (wantsAutoSignIn(window.location.search)) return <Login />
    if (hasNomineeToken()) return <NomineeWelcome />
    const publicPage = resolvePublicPath(window.location.pathname)
    // old addresses (/families, /business) move to their new pages; the sign-up source was kept above
    if (publicPage.redirectTo) window.history.replaceState(null, '', publicPage.redirectTo + window.location.search + window.location.hash)
    return <Landing audience={publicPage.audience} />
  }

  // nominees never see to-dos
  const visibleTabs = TABS.filter((t) => canSeeTab(t.key, permissions) && (t.key !== 'signups' || productAdmin) && (t.key !== 'todos' || viewingAs == null)
    && (t.key !== 'zakat' || showZakatTab(me.data, viewingAs)))
  const current = visibleTabs.find((t) => t.key === tab) ?? visibleTabs[0]
  const Active = current?.Component ?? Dashboard
  // entry needs room for the line columns beside the list
  const width = current?.key === 'transactions' ? 'max-w-7xl' : 'max-w-5xl'

  return (
    <div className="min-h-screen flex flex-col">
      <NomineeBanner />
      {orgId && viewingAs == null && <SaveBrowserTimeZone />}
      <header className="relative border-b border-slate-200 bg-white no-print">
        <div className="px-4 md:px-6 py-3 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {orgId && (
              <button
                type="button"
                className="icon-btn md:hidden -ml-2 text-slate-600"
                aria-label={menuOpen ? 'Close menu' : 'Open menu'}
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((o) => !o)}
              >
                {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
              </button>
            )}
            <Logo />
          </div>
          <div className="flex items-center gap-3">
            {orgId && <SearchButton />}
            {orgId && viewingAs == null && <QuickAddButton />}
            <InstallButton />
            <button
              type="button"
              onClick={() => setThemeMode(nextMode(themeMode))}
              className="icon-btn text-slate-500 hover:bg-slate-100"
              title={`Colour theme: ${themeMode}. Click to change.`}
              aria-label={`Colour theme: ${themeMode}. Click to change.`}
            >
              {themeMode === 'dark' ? <Moon className="h-4 w-4" /> : themeMode === 'light' ? <Sun className="h-4 w-4" /> : <Monitor className="h-4 w-4" />}
            </button>
            {orgId && (
              <Bell
                onOpenPath={(path) => {
                  const key = tabFromPath(path, TABS.map((t) => t.key))
                  if (key) setTab(key as TabKey)
                }}
              />
            )}
            <OrgSwitcher />
          </div>
        </div>
      </header>

      <div className="flex flex-1 min-h-0 relative">
        {orgId && (
          <nav
            aria-label="Main"
            className={`no-print bg-white border-r border-slate-200 w-52 shrink-0 p-3 space-y-0.5 ${menuOpen ? 'block absolute inset-y-0 left-0 z-20 shadow-lg md:static md:shadow-none' : 'hidden'} md:block`}
          >
            {visibleTabs.filter((t) => !('hidden' in t && t.hidden)).map(({ key, label }) => (
              <a
                key={key}
                href={pathForTab(key)}
                aria-current={current?.key === key ? 'page' : undefined}
                onClick={(e) => {
                  // plain clicks stay in the app; ctrl/middle-click still open a new tab
                  if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return
                  e.preventDefault()
                  setTab(key)
                }}
                className={`block px-3 py-2 text-sm font-medium rounded-lg ${current?.key === key ? 'bg-emerald-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
              >
                {label}
              </a>
            ))}
          </nav>
        )}

        <main className="flex-1 min-w-0 px-4 md:px-6 py-6">
          <div className={`mx-auto ${width}`}>
            {orgId && current && !OWN_INFO.has(current.key) && (
              <div className="mb-2 flex items-center justify-end gap-2 text-xs text-slate-500">
                <span aria-hidden="true">About {current.label}</span> <InfoButton id={`${current.key}.screen` as InfoId} align="right" />
              </div>
            )}
            {!orgId ? (
              <p className="text-sm text-slate-500">No organization selected. Sign out and back in, or pick one above.</p>
            ) : (
              // Profile (nominations, invite link) is reachable before the set-up guide is finished
              current?.key === 'profile' ? (
                <Suspense fallback={<p className="text-sm text-slate-500 py-8 text-center">Loading…</p>}>
                  <Active />
                </Suspense>
              ) : (
                <OrgCurrencyGate>
                  <Suspense fallback={<p className="text-sm text-slate-500 py-8 text-center">Loading…</p>}>
                    <Active />
                  </Suspense>
                </OrgCurrencyGate>
              )
            )}
          </div>
        </main>
      </div>
    </div>
  )
}
