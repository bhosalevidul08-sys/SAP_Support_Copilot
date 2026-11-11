import type { ResolveContext } from '../api/events'
import { Badge } from '../components/Badge'
import { ConfidenceChip } from '../components/ConfidenceChip'
import { Skeleton } from '../components/Skeleton'

type Triage = ResolveContext['triage']
type Stage = Triage['module']

/**
 * The signature move. One record, three copies, each going somewhere
 * different: module, then destination, then tier, stepped down the page like
 * the sheets of a carbonless set and resolving into the team they name.
 *
 * Each copy shows its own confidence and the alternatives it ranked below the
 * winner, because on this data the right module is in the top three far more
 * often than it is ranked first.
 */
export function CarbonStack({ triage }: { triage: Triage }) {
  return (
    <section aria-label="Routing" className="flex min-w-0 flex-1 items-start">
      <Copy n={1} stage="Module" result={triage.module} ground="var(--sheet)" ruled />
      <Copy n={2} stage="Destination" result={triage.destination} ground="var(--copy-2)" />
      <Copy n={3} stage="Tier" result={triage.tier} ground="var(--copy-3)" />
      <Team team={triage.team} />
    </section>
  )
}

/** Every copy is the same height, so the step down the stack stays readable. */
const COPY_HEIGHT = 'h-[128px]'

function Copy({ n, stage, result, ground, ruled = false }: {
  n: number
  stage: string
  result: Stage
  ground: string
  ruled?: boolean
}) {
  // Each copy steps down by one, the way a set fans when you lift it.
  const alternatives = result.top3.slice(1)
  // Figure first: a shared-team name is always truncated at this width, and a
  // percentage that survives the clip is worth more than a name that does not.
  const ranked = alternatives
    .map(alt => `${(alt.p * 100).toFixed(1)}% ${alt.label}`).join(' · ')
  return (
    <div
      className={`-mr-px flex ${COPY_HEIGHT} min-w-0 flex-1 basis-[180px] flex-col
        border px-[9px] pt-[6px] pb-[6px]
        ${ruled ? 'border-rule-2' : 'border-rule-3'}`}
      style={{ background: ground, marginTop: `${(n - 1) * 7}px` }}
    >
      <span className="lab">Copy {n} · {stage}</span>
      <strong className="mt-[2px] block overflow-hidden text-[21px] font-semibold
        leading-[1.3] tracking-[-0.015em]" title={result.label}
        style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
        {result.label}
      </strong>
      <p
        className="mt-auto truncate pb-[2px] text-[11px] leading-[1.5] text-ink-2"
        title={ranked || undefined}
      >
        {ranked || 'No other candidate'}
      </p>
      <div className="border-t border-rule-2">
        <ConfidenceChip value={result.confidence} label={`${stage} confidence`} />
      </div>
    </div>
  )
}

function Team({ team }: { team: Triage['team'] }) {
  return (
    <div
      className={`flex ${COPY_HEIGHT} min-w-0 flex-[1.6] basis-[272px] flex-col border
        border-ink bg-rail px-[10px] pt-[6px] pb-[6px]`}
      style={{ marginTop: '21px' }}
    >
      <div className="flex items-baseline justify-between gap-2">
        <span className="lab text-rail-ink">Routed to</span>
        {team.fallback ? (
          <Badge tone="canary" title={'This (module, destination, tier) combination was'
            + ' never seen in training; the team is the most frequent one for (module, tier).'}>
            Fallback
          </Badge>
        ) : null}
      </div>
      <strong className="mt-[3px] block overflow-hidden text-[16px] font-semibold
        leading-[1.35] text-rail-ink-strong" title={team.label}
        style={{ display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
        {team.label}
      </strong>
      <div className="mt-auto border-t border-rail-line">
        <ConfidenceChip value={team.confidence} invert label="Team confidence" />
      </div>
    </div>
  )
}

/** The stack while the first event is still in flight. */
export function CarbonStackSkeleton() {
  return (
    <section aria-hidden="true" className="flex min-w-0 flex-1 items-start">
      {[0, 1, 2].map(index => (
        <div
          key={index}
          className={`-mr-px ${COPY_HEIGHT} min-w-0 flex-1 basis-[180px] border
            border-rule-2 px-[9px] py-[7px]`}
          style={{ marginTop: `${index * 7}px`, background: 'var(--sheet-2)' }}
        >
          <Skeleton w={78} h={11} />
          <div className="mt-[9px] mb-[34px]"><Skeleton w="72%" h={21} /></div>
          <Skeleton w="54%" h={8} />
        </div>
      ))}
      <div className={`${COPY_HEIGHT} min-w-0 flex-[1.6] basis-[272px] border
        border-rule-2 bg-sheet-2 px-[10px] py-[7px]`} style={{ marginTop: '21px' }}>
        <Skeleton w={62} h={11} />
        <div className="mt-[9px] mb-[34px]"><Skeleton w="88%" h={16} /></div>
        <Skeleton w="54%" h={8} />
      </div>
    </section>
  )
}
