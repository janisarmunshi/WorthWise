/** The CountPanda mark (the panda face in its mint circle) and the wordmark, cut from the owner's logo artwork.
    tone="paper" is for dark backgrounds: white wordmark. With tone="ink" the app's dark theme swaps to the white
    wordmark too (theme.css: .cp-word-ink / .cp-word-paper); the landing page keeps its light look. */
import markUrl from '@/assets/brand/mark.png'
import wordUrl from '@/assets/brand/wordmark.png'
import wordWhiteUrl from '@/assets/brand/wordmark-white.png'

const SIZES = { sm: { mark: 'h-6 w-6', name: 'h-[18px]' }, md: { mark: 'h-8 w-8', name: 'h-[22px]' }, lg: { mark: 'h-12 w-12', name: 'h-8' } }

export function Mark({ className = 'h-7 w-7' }: { className?: string }) {
  return <img src={markUrl} alt="" width={128} height={128} className={`cp-mark ${className}`} draggable={false} />
}

export function Logo({ size = 'sm', tone = 'ink', showName = true, className = '' }: {
  size?: 'sm' | 'md' | 'lg'; tone?: 'ink' | 'paper'; showName?: boolean; className?: string
}) {
  const s = SIZES[size]
  const word = (src: string, cls: string) => (
    <img src={src} alt="CountPanda" width={502} height={72} className={`${s.name} w-auto ${cls}`} draggable={false} />
  )
  return (
    <span className={`inline-flex items-center gap-2 ${className}`}>
      <Mark className={`${s.mark} shrink-0`} />
      {showName
        ? <span className="inline-flex">{tone === 'paper' ? word(wordWhiteUrl, '') : <>{word(wordUrl, 'cp-word-ink')}{word(wordWhiteUrl, 'cp-word-paper')}</>}</span>
        : <span className="sr-only">CountPanda</span>}
    </span>
  )
}
