import { Badge } from '../components/Badge'
import { Field } from '../components/Field'
import { SkeletonLines } from '../components/Skeleton'
import type { Starter } from './starters'

/**
 * The unfilled assistant: six questions taken from the real catalog, and a
 * plain account of what this thing can and cannot do. The questions are built
 * from `/api/sops` rather than written here, so none of them can name a
 * procedure the catalog does not hold.
 */
export function AssistantIntro({ starters, loading, onAsk }: {
  starters: Starter[]
  loading: boolean
  onAsk: (question: string) => void
}) {
  return (
    <div className="flex flex-col gap-[11px]">
      <Field
        label="Start here"
        note={loading ? 'reading the catalog' : `${starters.length} of 90 procedures`}
      >
        {loading ? <SkeletonLines lines={6} /> : (
          <ul className="flex flex-col">
            {starters.map(starter => (
              <li key={starter.sopId} className="border-b border-rule last:border-b-0">
                <button
                  type="button"
                  onClick={() => onAsk(starter.question)}
                  className="group flex w-full items-baseline gap-[9px] px-[3px]
                    py-[7px] text-left hover:bg-accent-soft"
                >
                  <span className="lab w-[42px] flex-none">{starter.module}</span>
                  <span className="min-w-0 flex-1 text-[13px] leading-[1.5]
                    group-hover:underline">
                    {starter.question}
                  </span>
                  <span className="flex-none font-mono text-[11px] text-ink-2">
                    {starter.sopId}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Field>

      <Field label="What this assistant is" note="read only">
        <dl className="max-w-[78ch] text-[13px] leading-[1.6]">
          <div className="flex gap-[9px] border-b border-rule py-[5px]">
            <dt className="lab w-[72px] flex-none pt-[2px]">It can</dt>
            <dd>
              Answer from the 90 draft standard operating procedures, and show you the
              numbered step each sentence came from.
            </dd>
          </div>
          <div className="flex gap-[9px] border-b border-rule py-[5px]">
            <dt className="lab w-[72px] flex-none pt-[2px]">It can’t</dt>
            <dd>
              Read your tickets, change anything in SAP, or answer a question the
              procedures do not cover — it will say so rather than guess. It declines
              requests for broad authorisations, shared passwords, direct table edits
              and skipped approvals, and points at the access procedure instead.
            </dd>
          </div>
          <div className="flex items-start gap-[9px] py-[5px]">
            <dt className="lab w-[72px] flex-none pt-[2px]">Caveat</dt>
            <dd className="flex flex-wrap items-baseline gap-[6px]">
              <Badge tone="stamp">Draft SOP: SME validation required</Badge>
              <span>
                Every procedure here was constructed for this demo. No subject-matter
                expert has validated any of it, so treat an answer as a pointer to the
                procedure, not as authority.
              </span>
            </dd>
          </div>
        </dl>
      </Field>
    </div>
  )
}
