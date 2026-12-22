/** The WorthWise mark (a passbook stamp with a W) and the Caslon wordmark. Same drawing as public/favicon.svg. */
const SIZES = { sm: { mark: 'h-6 w-6', name: 'text-lg' }, md: { mark: 'h-8 w-8', name: 'text-xl' }, lg: { mark: 'h-12 w-12', name: 'text-2xl' } }

export function Mark({ className = 'h-7 w-7' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true" focusable="false">
      <circle cx="16" cy="16" r="15.5" fill="#2B1D16" />
      <circle cx="16" cy="16" r="13.4" fill="none" stroke="#C9A227" strokeWidth="1.3" />
      <circle cx="16" cy="16" r="11.3" fill="none" stroke="#C9A227" strokeWidth="0.6" />
      <path d="M10.2 11.6 12.9 20.6 16 13.9 19.1 20.6 21.8 11.6" fill="none" stroke="#EFE6D8" strokeWidth="2.1" strokeLinejoin="miter" strokeMiterlimit="6" />
      <path d="M8.7 11.6H11.7M20.3 11.6H23.3" stroke="#EFE6D8" strokeWidth="1.1" />
    </svg>
  )
}

export function Logo({ size = 'sm', tone = 'ink', showName = true, className = '' }: {
  size?: 'sm' | 'md' | 'lg'; tone?: 'ink' | 'paper'; showName?: boolean; className?: string
}) {
  const s = SIZES[size]
  return (
    <span className={`inline-flex items-center gap-2 ${tone === 'paper' ? 'text-[#EFE6D8]' : ''} ${className}`}>
      <Mark className={`${s.mark} shrink-0`} />
      {showName ? <span className={`${s.name} font-bold tracking-tight`} style={{ fontFamily: 'var(--font-heading)' }}>WorthWise</span> : <span className="sr-only">WorthWise</span>}
    </span>
  )
}
