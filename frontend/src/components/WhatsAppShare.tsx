import { MessageCircle } from 'lucide-react'
import { whatsappUrl } from '@/lib/whatsapp'

/** Opens WhatsApp with the message ready to send; the person picks who gets it there. */
export function WhatsAppShare({ text, className = '' }: { text: string; className?: string }) {
  return (
    <a href={whatsappUrl(text)} target="_blank" rel="noopener noreferrer"
      className={`inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-100 ${className}`}>
      <MessageCircle className="h-4 w-4" aria-hidden="true" />
      Share on WhatsApp
    </a>
  )
}
