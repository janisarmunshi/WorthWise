import { Download, Share, X } from 'lucide-react'
import { useInstall } from '@/lib/install'

/** The iPhone hint's colours: fixed passbook colours on the public pages (which ignore the app's dark theme),
 * the app's own theme tokens inside the app. */
export function hintLook(tone: 'app' | 'cocoa'): { box: string; icon: string; close: string } {
  return tone === 'cocoa'
    ? { box: 'border-[#C9A227] bg-[#EFE6D8] text-[#2B1D16]', icon: 'text-[#8A6A12]', close: 'landing-focus text-[#5E4A3C] hover:bg-[#2B1D16]/10' }
    : { box: 'border-slate-200 bg-white text-slate-700', icon: 'text-emerald-600', close: 'text-slate-500 hover:bg-slate-100' }
}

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
  const look = hintLook(tone)
  return (
    <div role="status" className={`fixed inset-x-3 bottom-3 z-50 mx-auto flex max-w-sm items-start gap-3 rounded-xl border p-3 text-sm shadow-lg ${look.box}`}>
      <Share className={`mt-0.5 h-4 w-4 shrink-0 ${look.icon}`} aria-hidden="true" />
      <p className="flex-1">Install WorthWise: tap Share, then Add to Home Screen.</p>
      <button type="button" onClick={dismissIosHint} aria-label="Close" className={`icon-btn -m-1 rounded p-1 ${look.close}`}>
        <X className="h-4 w-4" />
      </button>
    </div>
  )
}
