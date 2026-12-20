import { Download, Share, X } from 'lucide-react'
import { useInstall } from '@/lib/install'

/** "Install WorthWise" where the browser offers it; on iPhone Safari, a one-time hint about the Share menu. */
export function InstallButton({ tone = 'app' }: { tone?: 'app' | 'cocoa' }) {
  const { canInstall, install, showIosHint, dismissIosHint } = useInstall()
  if (canInstall) {
    const look = tone === 'cocoa'
      ? 'landing-focus-light text-[#EFE6D8]/85 hover:text-[#EFE6D8]'
      : 'text-slate-600 hover:bg-slate-100'
    return (
      <button type="button" onClick={() => void install()} className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm ${look}`}>
        <Download className="h-4 w-4" aria-hidden="true" />
        <span className="hidden sm:inline">Install WorthWise</span>
        <span className="sm:hidden">Install</span>
      </button>
    )
  }
  if (!showIosHint) return null
  return (
    <div role="status" className="fixed inset-x-3 bottom-3 z-50 mx-auto flex max-w-sm items-start gap-3 rounded-xl border border-slate-200 bg-white p-3 text-sm text-slate-700 shadow-lg">
      <Share className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
      <p className="flex-1">Install WorthWise: tap Share, then Add to Home Screen.</p>
      <button type="button" onClick={dismissIosHint} aria-label="Close" className="icon-btn -m-1 p-1 text-slate-500 hover:bg-slate-100">
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}
