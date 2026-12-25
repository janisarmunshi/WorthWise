/** The CountPanda mark (a panda whose eye patches hold two zeros) and the Bricolage wordmark.
    Same drawing as public/favicon.svg. tone="paper" is for dark backgrounds: light ears and patches. */
const SIZES = { sm: { mark: 'h-6 w-6', name: 'text-lg' }, md: { mark: 'h-8 w-8', name: 'text-xl' }, lg: { mark: 'h-12 w-12', name: 'text-2xl' } }

export function Mark({ className = 'h-7 w-7', tone = 'ink' }: { className?: string; tone?: 'ink' | 'paper' }) {
  const ink = tone === 'paper' ? '#F4FBF6' : '#1A1A1A'
  const face = tone === 'paper' ? '#1A1A1A' : '#FFFFFF'
  return (
    <svg viewBox="0 0 32 32" className={`cp-mark ${className}`} aria-hidden="true" focusable="false">
      <circle className="cp-ear" cx="7" cy="8" r="5" fill={ink} />
      <circle className="cp-ear" cx="25" cy="8" r="5" fill={ink} />
      <circle cx="16" cy="18" r="12.5" fill={face} stroke={ink} strokeWidth="2" />
      <ellipse cx="11.2" cy="16.6" rx="3.5" ry="4.4" transform="rotate(-18 11.2 16.6)" fill={ink} />
      <ellipse cx="20.8" cy="16.6" rx="3.5" ry="4.4" transform="rotate(18 20.8 16.6)" fill={ink} />
      <ellipse cx="11.4" cy="16.4" rx="1.3" ry="1.9" fill="none" stroke={face} strokeWidth="1.1" />
      <ellipse cx="20.6" cy="16.4" rx="1.3" ry="1.9" fill="none" stroke={face} strokeWidth="1.1" />
      <ellipse cx="16" cy="23.4" rx="2.3" ry="1.6" fill="#19B36B" />
    </svg>
  )
}

export function Logo({ size = 'sm', tone = 'ink', showName = true, className = '' }: {
  size?: 'sm' | 'md' | 'lg'; tone?: 'ink' | 'paper'; showName?: boolean; className?: string
}) {
  const s = SIZES[size]
  return (
    <span className={`inline-flex items-center gap-2 ${tone === 'paper' ? 'text-[#F4FBF6]' : ''} ${className}`}>
      <Mark className={`${s.mark} shrink-0`} tone={tone} />
      {showName ? <span className={`${s.name} font-extrabold tracking-tight`} style={{ fontFamily: 'var(--font-heading)' }}>CountPanda</span> : <span className="sr-only">CountPanda</span>}
    </span>
  )
}
