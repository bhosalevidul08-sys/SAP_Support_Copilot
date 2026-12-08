import type { ResolveContext } from '../api/events'
import { ArrowRight } from 'lucide-react'
import { SkeletonLines } from '../components/Skeleton'

type Routing = ResolveContext['triage']

export function RoutingPipeline({ triage }: { triage: Routing }) {
  const stages = [
    ['Module', triage.module],
    ['Destination', triage.destination],
    ['Tier', triage.tier],
    ['Routed to', triage.team],
  ] as const
  return <section aria-label="Routing" className="routing-pipeline">
    {stages.map(([name, stage], index) => (
      <article className="routing-node" key={name}>
        {index > 0 && <ArrowRight size={14} className="routing-link" aria-hidden />}
        <p className="lab">{name}</p>
        <h2 className="break-words text-base font-semibold">{stage.label}</h2>
        <div className="mt-auto flex items-center gap-2 pt-3">
          <svg className="confidence-ring" width="30" height="30" viewBox="0 0 32 32" aria-hidden>
            <circle cx="16" cy="16" r="12" fill="none" stroke="var(--rule)" strokeWidth="3" />
            <circle cx="16" cy="16" r="12" fill="none" stroke="currentColor" strokeWidth="3"
              pathLength="100" strokeDasharray={stage.confidence * 100 + ' 100'}
              transform="rotate(-90 16 16)" />
          </svg>
          <span className="font-mono font-semibold">{(stage.confidence * 100).toFixed(0)}%</span>
        </div>
        {stage.confidence < 0.5 && <span className="text-stamp">Low confidence</span>}
        {'fallback' in stage && stage.fallback && <span className="text-stamp">Fallback team</span>}
        {'top3' in stage && stage.top3.length > 1 && (
          <details className="mt-2 text-xs text-ink-2">
            <summary>Alternatives</summary>
            {stage.top3.slice(1).map(item => <div key={item.label}>{item.label} · {(item.p * 100).toFixed(1)}%</div>)}
          </details>
        )}
      </article>
    ))}
  </section>
}

export function RoutingSkeleton() {
  return <div className="routing-pipeline" aria-hidden>
    {[0, 1, 2, 3].map(index => <div className="routing-node" key={index}><SkeletonLines lines={3} /></div>)}
  </div>
}
