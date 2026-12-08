/**
 * A perforated tear-off tab: the citation on a step, and the way into its
 * source. Incident tabs and SOP tabs are told apart by ground, rule colour and
 * a spelled-out kind in the accessible name -- never by colour alone.
 */
export type SourceTarget =
  | { kind: 'incident'; id: string }
  | { kind: 'sop'; id: string; step?: number }

export function CitationChip({ target, selfCited = false, preview, onOpen }: {
  target: SourceTarget
  /**
   * True when the cited incident is the ticket being triaged. The pipeline
   * strips invented citations, but a circular one is valid and still worth
   * nothing as evidence, so it is marked rather than passed off as a source.
   */
  selfCited?: boolean
  preview?: string
  onOpen: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const sop = target.kind === 'sop'
  const text = sop && target.step ? `${target.id} #${target.step}` : target.id
  const name = sop
    ? `Open procedure ${target.id}${target.step ? `, step ${target.step}` : ''}`
    : `Open incident ${target.id}${selfCited ? ' — this is the ticket being triaged' : ''}`
  return (
    <button
      type="button"
      aria-label={name}
      onClick={event => onOpen(target, event.currentTarget)}
      title={selfCited
        ? 'This is the ticket being triaged, not independent evidence'
        : preview}
      className={`mt-[4px] mr-[4px] inline-block min-h-[24px] border border-l-0
        pl-[7px] pr-[6px] py-[4px] font-mono text-[11px] whitespace-nowrap
        hover:brightness-[0.97] ${selfCited
          ? 'border-stamp bg-stamp-soft text-stamp'
          : sop
          ? 'citation-sop'
          : 'border-accent bg-accent-soft text-accent'}`}
      /* The perforation: a dotted tear line down the left edge, 1px. */
      style={{
        borderLeft: `1px dotted ${selfCited ? 'var(--stamp)'
          : sop ? 'var(--warm-ink)' : 'var(--accent)'}`,
      }}
    >
      {text}{selfCited ? ' · this ticket' : ''}
    </button>
  )
}
