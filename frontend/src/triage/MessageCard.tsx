import type { ResolveContext } from '../api/events'
import type { SourceTarget } from '../components/CitationChip'
import { Badge } from '../components/Badge'

type Message = NonNullable<ResolveContext['message']>

/**
 * The SAP message found in the ticket. Every one of the 90 catalog entries is
 * unverified, and 17 are not T100 message keys at all, so the stamp and the
 * kind note are part of the reading rather than a footnote.
 *
 * A fuzzy hit is a suggestion, not a lookup: it says so, and it is hatched.
 */
export function MessageCard({ message, onOpenSop }: {
  message: Message
  onOpenSop: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const guess = message.possible_match
  return (
    <section
      aria-label="SAP message"
      className={`w-[272px] flex-none border px-[10px] pt-[6px] pb-[8px]
        ${guess ? 'unsigned' : 'border-rule-2 bg-sheet'}`}
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="lab">
          {guess ? 'Closest catalog entry' : 'Message found in ticket'}
        </span>
        {guess ? (
          <Badge tone="stamp" title={'Nothing matched literally; this is the nearest'
            + ` entry by text similarity, scored ${message.match_score.toFixed(2)}.`}>
            Possible match
          </Badge>
        ) : null}
      </div>

      <code className="mt-[3px] block break-all font-mono text-[19px] font-semibold
        leading-[1.25] tracking-[0.01em]">{message.code}</code>
      <p className="text-[14px] leading-[1.4]">{message.text}</p>

      <div className="mt-[6px] mb-[5px] flex flex-wrap items-center gap-[5px]">
        <Badge tone="stamp" title={message.validation_status}>Unverified</Badge>
        <Badge>{message.module}</Badge>
      </div>

      {message.kind_note ? (
        <p className="mb-[5px] border border-stamp px-[7px] py-[4px] text-[12.5px]
          leading-[1.5] text-stamp">
          {message.kind_note}
        </p>
      ) : null}

      <dl className="text-[12.5px] leading-[1.6] text-ink-2">
        <div className="flex gap-[6px]">
          <dt className="lab flex-none pt-[2px]">Category</dt>
          <dd className="min-w-0 text-ink">{message.issue_category}</dd>
        </div>
        <div className="flex gap-[6px]">
          <dt className="lab flex-none pt-[2px]">SOP</dt>
          <dd className="min-w-0">
            <button
              type="button"
              onClick={event => onOpenSop(
                { kind: 'sop', id: message.linked_sop.sop_id }, event.currentTarget)}
              className="font-mono text-accent underline hover:no-underline"
            >
              {message.linked_sop.sop_id}
            </button>
            <span className="text-ink"> {message.linked_sop.title}</span>
            <span title={'A blend of two cosine similarities between the message and'
              + ' the SOP. Not a confidence.'}>
              {' '}({message.linked_sop.score.toFixed(2)} link)
            </span>
          </dd>
        </div>
        <div className="flex gap-[6px]">
          <dt className="lab flex-none pt-[2px]">Quoted by</dt>
          <dd className="text-ink">
            {message.incident_count} of 1,800 incidents
            {message.example_incidents.length
              ? <span className="text-ink-2"> · {message.example_incidents.join(', ')}</span>
              : null}
          </dd>
        </div>
      </dl>
    </section>
  )
}

/** No code was found and nothing scored above the fuzzy threshold. */
export function NoMessageCard() {
  return (
    <section aria-label="SAP message" className="w-[272px] flex-none border
      border-rule-2 bg-sheet-2 px-[10px] pt-[6px] pb-[8px]">
      <span className="lab">Message found in ticket</span>
      <p className="mt-[6px] text-[13px] leading-[1.6] text-ink-2">
        No catalog code appears in this ticket, and nothing scored above the fuzzy
        threshold. Only the 300 synthetic tickets quote catalog codes.
      </p>
    </section>
  )
}
