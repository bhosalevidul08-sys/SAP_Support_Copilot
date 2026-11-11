import type { ChatSop, CitedSopStep } from '../api/events'
import { Badge } from '../components/Badge'
import { Field } from '../components/Field'
import type { SourceTarget } from '../components/CitationChip'
import { groupCitedSteps } from './citedGroups'
import { TOPIC_MATCH } from './SopLinkList'

/**
 * The carbon copy beside the thread: the procedure steps the answers actually
 * stood on, in full, with their transaction hints. A chat transcript grows
 * without bound, so the evidence cannot live inside it -- this field holds the
 * position and accumulates instead.
 */
export function CitedSteps({ steps, titles, searched, onOpenSource }: {
  steps: readonly CitedSopStep[]
  titles: ReadonlyMap<string, string>
  /** What the newest question retrieved, shown only while nothing is cited yet. */
  searched: readonly ChatSop[]
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const groups = groupCitedSteps(steps, titles)
  const total = groups.reduce((count, group) => count + group.steps.length, 0)

  return (
    <Field
      /* The label is pre-printed and load-bearing in this system, so it names
         what the box actually holds rather than what it usually holds. */
      label={total > 0 ? 'Cited procedure steps'
        : searched.length > 0 ? 'Procedures found' : 'Evidence'}
      note={total > 0
        ? `${total} step${total === 1 ? '' : 's'} · ${groups.length} procedure${
            groups.length === 1 ? '' : 's'}`
        : searched.length > 0 ? 'retrieved, not cited' : 'nothing cited yet'}
      className="w-[352px] flex-none"
      pad={false}
    >
      <div
        tabIndex={0}
        role="region"
        aria-label="Evidence from the procedures"
        className="min-h-0 flex-1 overflow-y-auto px-[9px] py-[7px]"
      >
        {groups.length === 0 ? (
          <Searched sops={searched} onOpenSource={onOpenSource} />
        ) : (
          <ol className="flex flex-col gap-[11px]">
            {groups.map(group => (
              <li key={group.sopId}>
                <div className="border-b border-rule-3 pb-[4px]">
                  <h3>
                    <button
                      type="button"
                      aria-label={`Open procedure ${group.sopId}, ${
                        group.title || 'untitled'}`}
                      onClick={event => onOpenSource(
                        { kind: 'sop', id: group.sopId }, event.currentTarget)}
                      className="block w-full py-[2px] text-left hover:bg-accent-soft"
                    >
                      <span className="font-mono text-[11px] text-accent underline
                        underline-offset-2">{group.sopId}</span>
                      <span className="block pt-[2px] text-[13px] font-semibold
                        leading-[1.35]">{group.title || group.sopId}</span>
                    </button>
                  </h3>
                  <p className="pt-[4px]">
                    <Badge tone="stamp">Draft SOP: SME validation required</Badge>
                  </p>
                </div>
                <ol>
                  {group.steps.map(step => (
                    <li
                      key={step.n}
                      /* Canary owns the whole cited step, per the whole-region
                         rule: this step is the carbon copy the answer took. */
                      className="mt-[5px] grid grid-cols-[20px_1fr] gap-x-[7px]
                        border border-rule-2 px-[6px] py-[5px]"
                      style={{ background: 'var(--copy-2)' }}
                    >
                      <span className="font-mono text-[12.5px] font-bold">{step.n}</span>
                      <div className="min-w-0">
                        <p className="text-[12.5px] leading-[1.5]">{step.text}</p>
                        {step.tx ? (
                          <p className="pt-[3px]">
                            <span className="lab mr-[5px]">Tx</span>
                            <span className="font-mono text-[11px] break-all">{step.tx}</span>
                          </p>
                        ) : null}
                      </div>
                    </li>
                  ))}
                </ol>
              </li>
            ))}
          </ol>
        )}
      </div>
    </Field>
  )
}

/** Retrieval without citation: what was searched, and the honest word for it. */
function Searched({ sops, onOpenSource }: {
  sops: readonly ChatSop[]
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  if (sops.length === 0) {
    return (
      <p className="max-w-[40ch] text-[12.5px] leading-[1.6] text-ink-2">
        When an answer cites a procedure step, the step itself is copied here in full
        with its transaction hints — so you can read the source rather than the summary
        of it.
      </p>
    )
  }
  return (
    <div>
      <p className="mb-[6px] max-w-[42ch] text-[12.5px] leading-[1.55] text-ink-2">
        Nothing is cited yet. These are the procedures the question retrieved, with
        their similarity to it — a topical match, not an answer.
      </p>
      <div className="flex items-baseline gap-[7px] border-b border-rule-3 pb-[2px]">
        <p className="lab flex-1">Procedure</p>
        <p className="lab" title={TOPIC_MATCH}>Topic match</p>
      </div>
      <ul>
        {sops.map(sop => (
          <li key={sop.sop_id} className="border-b border-rule last:border-b-0">
            <button
              type="button"
              aria-label={`Open procedure ${sop.sop_id}, ${sop.title}`}
              onClick={event => onOpenSource(
                { kind: 'sop', id: sop.sop_id }, event.currentTarget)}
              className="flex min-h-[26px] w-full items-baseline gap-[7px] py-[4px]
                text-left hover:bg-accent-soft"
            >
              <span className="flex-none font-mono text-[11px] text-accent underline
                underline-offset-2">{sop.sop_id}</span>
              <span className="min-w-0 flex-1 text-[12.5px] leading-[1.45]">{sop.title}</span>
              <span className="flex-none font-mono text-[11px] text-ink-2">
                {sop.score.toFixed(2)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
