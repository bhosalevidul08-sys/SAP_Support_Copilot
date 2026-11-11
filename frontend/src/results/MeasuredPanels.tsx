import { Field } from '../components/Field'
import { Measure } from './Measure'
import { num, str } from './metrics'
import type { Metrics } from './metrics'

/** A share, or null when either side of it is missing. */
function ratio(part: number | null, whole: number | null): number | null {
  return part === null || whole === null || whole === 0 ? null : part / whole
}

/**
 * What was measured without waiting for a person.
 *
 * KPIs 4 and 5 ask an SME whether the generated steps and drafts are any good;
 * these are the parts of the same question a script can settle on its own --
 * whether the output parsed, carried its required sections and cited only ids
 * that were in its prompt. They are not a substitute for the SME's judgement
 * and the copy says so.
 */
export function MeasuredPanels({ metrics }: { metrics: Metrics | undefined }) {
  return (
      <div className="flex gap-[11px]">
        <Field
          label="Resolution steps · prompt validation"
          className="min-w-0 flex-1"
          note={str(metrics, 'resolve_tuning.prompt_version') ?? ''}
        >
          <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
            Measured on the validation split with the real model, train-only
            retrieval. A pass means the answer parsed, stayed inside the step
            range and cited only ids that were in its prompt — not that the
            steps would fix the ticket.
          </p>
          <Measure
            label="Answers passing the format and citation check"
            note={`target ${num(metrics, 'resolve_tuning.target_passes') ?? '—'} of `
              + `${num(metrics, 'resolve_tuning.n') ?? '—'}`}
            value={num(metrics, 'resolve_tuning.passes')}
            n={num(metrics, 'resolve_tuning.n')}
            raw
          />
          <Measure
            label="Mean share of steps carrying a valid citation"
            value={num(metrics, 'resolve_tuning.mean_cited_ratio')}
            n={num(metrics, 'resolve_tuning.n')}
          />
          <Measure
            label="Citations the model invented and the checker stripped"
            value={num(metrics, 'resolve_tuning.total_stripped')}
            n={num(metrics, 'resolve_tuning.n')}
            raw
          />
        </Field>

        <Field
          label="KB drafts · what was measured without an SME"
          className="min-w-0 flex-1"
          note="deterministic audit of the 20 local drafts"
        >
          <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
            KPI 5 asks whether a person would accept these drafts; that is the
            SME grade above, and nothing here stands in for it. What a script
            can settle on its own has been settled: whether each draft has its
            required sections, and whether every resolution step cites
            something that was in the prompt.
          </p>
          <Measure
            label="Drafts with all required sections"
            value={num(metrics, 'kb_acceptance.required_sections_count')}
            n={num(metrics, 'kb_acceptance.draft_count')}
            raw
          />
          <Measure
            label="Drafts whose every resolution step is cited"
            value={num(metrics, 'kb_acceptance.fully_cited_drafts')}
            n={num(metrics, 'kb_acceptance.draft_count')}
            raw
          />
          <Measure
            label="Resolution steps carrying a valid citation"
            note={`${num(metrics, 'kb_acceptance.cited_steps') ?? '—'} of `
              + `${num(metrics, 'kb_acceptance.resolution_steps') ?? '—'} steps`}
            value={ratio(num(metrics, 'kb_acceptance.cited_steps'),
              num(metrics, 'kb_acceptance.resolution_steps'))}
            n={num(metrics, 'kb_acceptance.draft_count')}
          />
          <Measure
            label="Mean seconds to write one draft on CPU"
            value={num(metrics, 'kb_acceptance.average_seconds')}
            n={num(metrics, 'kb_acceptance.draft_count')}
            raw
            digits={1}
          />
        </Field>
      </div>
  )
}
