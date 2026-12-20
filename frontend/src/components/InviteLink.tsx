import { useState } from 'react'
import { referralText } from '@/lib/whatsapp'
import { WhatsAppShare } from '@/components/WhatsAppShare'
import { useQuery } from '@tanstack/react-query'
import { wwApi } from '@/lib/api'

/** Your personal invite link, with Copy, and how many people joined through it. */
export function InviteLink({ compact = false }: { compact?: boolean }) {
  const q = useQuery({ queryKey: ['my-referral'], queryFn: wwApi.myReferral, staleTime: 60_000 })
  const [copied, setCopied] = useState(false)
  if (!q.data) return null
  const copy = async () => {
    try { await navigator.clipboard.writeText(q.data.link); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { /* select it by hand */ }
  }
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input readOnly value={q.data.link} aria-label="Your invite link" onFocus={(e) => e.currentTarget.select()}
          className="flex-1 min-w-48 text-sm border border-slate-300 rounded-lg px-2 py-1.5 bg-slate-50" />
        <button type="button" onClick={copy} className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white text-sm rounded-lg">
          {copied ? 'Copied' : 'Copy link'}
        </button>
        <WhatsAppShare text={referralText(q.data.link)} />
      </div>
      {!compact && (
        <p className="text-sm text-slate-600">
          {q.data.joined === 0 ? 'Nobody has joined through your link yet.' : q.data.joined === 1 ? '1 person joined through your link.' : `${q.data.joined} people joined through your link.`}
        </p>
      )}
    </div>
  )
}
