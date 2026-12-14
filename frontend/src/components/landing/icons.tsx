import type { ReactElement } from 'react'

/** Simple line icons for the landing page (24px grid, stroke follows the text colour). */
const P = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const }

export const ICONS: Record<string, ReactElement> = {
  globe: <svg viewBox="0 0 24 24" {...P}><circle cx="12" cy="12" r="9" /><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z" /></svg>,
  briefcase: <svg viewBox="0 0 24 24" {...P}><rect x="3" y="7" width="18" height="13" rx="2" /><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18" /></svg>,
  people: <svg viewBox="0 0 24 24" {...P}><circle cx="9" cy="8" r="3.2" /><path d="M3 20c.6-3.4 3-5.3 6-5.3s5.4 1.9 6 5.3" /><circle cx="17" cy="9" r="2.4" /><path d="M16.5 14.4c2.4.2 4 1.9 4.5 4.6" /></svg>,
  chart: <svg viewBox="0 0 24 24" {...P}><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></svg>,
  shield: <svg viewBox="0 0 24 24" {...P}><path d="M12 3l8 3v5c0 5-3.4 8.6-8 10-4.6-1.4-8-5-8-10V6z" /><path d="M8.5 12l2.4 2.4 4.6-4.8" /></svg>,
  server: <svg viewBox="0 0 24 24" {...P}><rect x="3" y="4" width="18" height="7" rx="1.5" /><rect x="3" y="13" width="18" height="7" rx="1.5" /><path d="M7 7.5h.01M7 16.5h.01" /></svg>,
  repeat: <svg viewBox="0 0 24 24" {...P}><path d="M4 9a7 7 0 0 1 12-3l2 2M20 15a7 7 0 0 1-12 3l-2-2" /><path d="M18 4v4h-4M6 20v-4h4" /></svg>,
  doc: <svg viewBox="0 0 24 24" {...P}><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v4h4M9 12h6M9 16h6" /></svg>,
  target: <svg viewBox="0 0 24 24" {...P}><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="1.2" /></svg>,
  key: <svg viewBox="0 0 24 24" {...P}><circle cx="8" cy="15" r="4" /><path d="M11 12l9-9M17 6l2 2M15 8l2 2" /></svg>,
  coins: <svg viewBox="0 0 24 24" {...P}><ellipse cx="9" cy="7" rx="6" ry="3" /><path d="M3 7v5c0 1.7 2.7 3 6 3s6-1.3 6-3V7" /><path d="M9 15v2c0 1.7 2.7 3 6 3s6-1.3 6-3v-5c0-1.7-2.7-3-6-3" /></svg>,
  heart: <svg viewBox="0 0 24 24" {...P}><path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z" /></svg>,
}

export function Icon({ name, className = 'h-6 w-6' }: { name: string; className?: string }) {
  return <span aria-hidden="true" className={`inline-block ${className}`}>{ICONS[name]}</span>
}
