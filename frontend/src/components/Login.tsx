import { Wallet } from 'lucide-react'
import { startLogin } from '@/lib/auth'

export function Login() {
  return (
    <div className="min-h-screen flex items-center justify-center p-4">
      <div className="w-full max-w-sm bg-white rounded-2xl shadow-xl p-8">
        <div className="flex flex-col items-center mb-6">
          <div className="w-12 h-12 rounded-xl bg-emerald-500 flex items-center justify-center mb-3">
            <Wallet className="h-6 w-6 text-white" />
          </div>
          <h1 className="text-xl font-bold">WorthWise</h1>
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
