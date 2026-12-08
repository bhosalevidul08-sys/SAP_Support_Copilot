import type { ResolveContext } from '../api/events'
import { Field } from '../components/Field'
import { ModuleTag } from '../components/ModuleTag'

type Similar = ResolveContext['similar'][number]

export function SimilarTable({ similar, highlighted }: {
  similar: Similar[]
  highlighted: Set<string> | null
}) {
  return <Field label="Similar incidents" note={similar.length + ' in the prompt'}>
    {!similar.length && <p className="text-ink-2">No similar incidents were retrieved.</p>}
    <ul className="grid gap-2">
      {similar.map(row => {
        const evidence = highlighted?.has(row.id)
        return <li key={row.id}>
          <details className="similar-card" data-evidence={Boolean(evidence)}>
            <summary className="cursor-pointer">
              <span className="font-mono font-semibold">{row.id}</span>{' '}
              <ModuleTag module={row.module} />
              <span className="ml-2 text-ink-2">{row.tier}</span>
              {evidence && <span className="ml-2 font-semibold text-accent">Evidence</span>}
              <span className="block pt-1 text-ink-2">{row.description.slice(0, 120)}{row.description.length > 120 ? '…' : ''}</span>
              <span className="flex items-center gap-2 pt-2">
                <meter min={0} max={1} value={Math.max(0, row.score)} className="coverage-meter flex-1" aria-label="Cosine similarity" />
                <span className="font-mono">{(row.score * 100).toFixed(1)}%</span>
                {row.score > .999 && <span className="text-stamp">This ticket</span>}
              </span>
            </summary>
            <dl className="mt-3 space-y-2 border-t border-rule pt-2">
              <div><dt className="lab">Ticket</dt><dd>{row.description}</dd></div>
              <div><dt className="lab">Team</dt><dd>{row.support_team} · {row.turnaround_hours} h</dd></div>
              {row.likely_root_cause && <div><dt className="lab">Likely root cause</dt><dd>{row.likely_root_cause}</dd></div>}
              {row.root_cause_category && <div><dt className="lab">Cause category</dt><dd>{row.root_cause_category}</dd></div>}
              {row.resolution && <div><dt className="lab">Resolution excerpt</dt><dd>{row.resolution}</dd></div>}
            </dl>
          </details>
        </li>
      })}
    </ul>
  </Field>
}
