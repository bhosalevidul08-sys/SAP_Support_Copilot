import type { ReactNode } from 'react'

/**
 * A boxed marker in the pre-printed voice. 'stamp' is the handstamp the form
 * set uses for a box that cannot be trusted yet; it is calm, never alarm.
 */
export type BadgeTone = 'plain' | 'stamp' | 'accent' | 'good' | 'canary'

const TONES: Record<BadgeTone, string> = {
  plain: 'border-rule-2 text-ink-2 bg-sheet',
  stamp: 'border-stamp text-stamp bg-stamp-soft',
  accent: 'border-accent text-accent bg-accent-soft',
  good: 'border-good text-good bg-good-soft',
  canary: 'border-rule-3 text-ink bg-copy-2',
}

export function Badge({ tone = 'plain', title, children }: {
  tone?: BadgeTone
  title?: string
  children: ReactNode
}) {
  return (
    <span
      title={title}
      className={`inline-block rounded-md border px-[6px] py-[1px] text-[11px] font-semibold
        uppercase tracking-[0.1em] whitespace-nowrap ${TONES[tone]}`}
    >
      {children}
    </span>
  )
}
