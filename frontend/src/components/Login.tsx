import { Logo } from '@/components/brand/Logo'
import { useEffect } from 'react'
import { startLogin } from '@/lib/auth'
import { autoSignIn } from '@/lib/profile'

export function Login() {
  // someone arriving from an invitation goes straight to sign-in; the mark is removed so a reload does not repeat it
  useEffect(() => {
    const mode = autoSignIn(window.location.search)
    if (!mode) return
    window.history.replaceState(null, '', window.location.pathname)
    void startLogin(mode === 'signup' ? { signup: true } : {})
  }, [])
  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="w-full max-w-sm bg-white rounded-2xl shadow-xl p-8">
        <div className="flex flex-col items-center mb-6">
          <h1 className="mb-1"><Logo size="lg" /></h1>
          <p className="text-sm text-slate-500">Sign in to continue</p>
        </div>
        <button
          onClick={() => void startLogin()}
          className="w-full py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white font-medium rounded-lg text-sm"
        >
          Sign in with authYantra
        </button>
      </div>
    </div>
  )
}
