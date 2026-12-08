import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { matchProblem, problemUrl } from '../api/problems'
import type { components } from '../api/schema'
import type { ResolveContext } from '../api/events'
import { Badge } from '../components/Badge'

type Match = components['schemas']['ProblemMatch']

export function CandidateBanner({ match }: { match: Match | null }) {
  if (!match) return null
  return <aside className="mt-2 flex flex-wrap items-center gap-2 rounded-lg border border-rule-2 bg-sheet-2 p-2 text-xs">
    <span className="font-semibold">Recurring problem candidate</span>
    <Link className="underline" to={problemUrl(match.id)}>{match.label}</Link>
    <span>{match.size} incidents</span>
    <Badge>Priority {Math.round(match.priority * 100)}%</Badge>
  </aside>
}

export function ProblemMatchBanner({ incidentIds, cancelled }: {
  incidentIds: string[]
  cancelled: boolean
}) {
  const key = JSON.stringify(incidentIds)
  const [result, setResult] = useState<{ key: string; match: Match | null } | null>(null)
  useEffect(() => {
    if (cancelled) return
    const request = new AbortController()
    void Promise.resolve().then(() => request.signal.aborted
      ? null : matchProblem(JSON.parse(key) as string[], request.signal)).then(match => {
      if (!request.signal.aborted) setResult({ key, match })
    })
    return () => request.abort()
  }, [key, cancelled])
  return <CandidateBanner match={!cancelled && result?.key === key ? result.match : null} />
}

export function TriageContextNotes({ context, cancelled }: {
  context: ResolveContext; cancelled: boolean
}) {
  return <>
    <ProblemMatchBanner incidentIds={context.similar.map(incident => incident.id)} cancelled={cancelled} />
    <p className="pt-2 text-xs text-ink-2">
      {context.context_seconds.toFixed(1)} s for routing and retrieval · {context.module_filter ?? 'All modules'}
      {' · '}{context.sops.length} procedures · {context.train_only ? 'Train split' : 'Full corpus'}
    </p>
  </>
}
