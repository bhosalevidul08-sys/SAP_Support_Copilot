import type { SourceTarget } from '../components/CitationChip'

/**
 * Procedure ids as links into the source drawer, with their score when there
 * is one.
 *
 * The whole row is the control, not just the id: a 58x17 id is under WCAG 2.2's
 * 24px minimum target and is not an inline link in a sentence, so the exception
 * does not cover it. The row also carries a header for the score column -- a
 * bare `0.38` beside a title says nothing about whether that is close.
 */
export function SopLinkList({ sops, label, empty, titles, onOpenSource }: {
  sops: readonly { sop_id: string; title?: string; score?: number }[]
  label: string
  empty: string
  /** The catalog, so a pointer id the API sends without one still gets its title. */
  titles: ReadonlyMap<string, string>
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  if (sops.length === 0) {
    return <p className="pt-[6px] text-[12.5px] text-ink-2">{empty}</p>
  }
  const scored = sops.some(sop => sop.score !== undefined)
  return (
    <div className="pt-[7px]">
      <div className="flex items-baseline gap-[8px] border-b border-rule-3 pb-[2px]">
        <p className="lab flex-1">{label}</p>
        {scored ? <p className="lab" title={TOPIC_MATCH}>Topic match</p> : null}
      </div>
      <ul>
        {sops.map(sop => {
          const title = sop.title ?? titles.get(sop.sop_id) ?? ''
          return (
            <li key={sop.sop_id} className="border-b border-rule last:border-b-0">
              <button
                type="button"
                aria-label={`Open procedure ${sop.sop_id}${title ? `, ${title}` : ''}`}
                onClick={event => onOpenSource(
                  { kind: 'sop', id: sop.sop_id }, event.currentTarget)}
                className="flex min-h-[26px] w-full items-baseline gap-[8px] py-[4px]
                  text-left hover:bg-accent-soft"
              >
                <span className="flex-none font-mono text-[11px] text-accent
                  underline underline-offset-2">{sop.sop_id}</span>
                <span className="min-w-0 flex-1 text-[12.5px] leading-[1.5]">{title}</span>
                {sop.score !== undefined ? (
                  <span className="flex-none font-mono text-[11px] text-ink-2">
                    {sop.score.toFixed(2)}
                  </span>
                ) : null}
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** What the score is, for a reader who has never seen a cosine similarity. */
export const TOPIC_MATCH =
  'How close this procedure’s text is to the question, 0.00 to 1.00. It says the '
  + 'topics are near each other, not that the procedure answers the question. '
  + 'Anything under about 0.38 is treated as not covered.'
