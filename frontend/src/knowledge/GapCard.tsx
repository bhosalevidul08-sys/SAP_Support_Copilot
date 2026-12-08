import { useNavigate } from 'react-router-dom'
import type { GetResponse } from '../api/client'
import { Badge } from '../components/Badge'
import type { SourceTarget } from '../components/CitationChip'

export type Cluster = GetResponse<'/api/gaps'>['clusters'][number]

/** How the similarity figure was produced, in one sentence, as a tooltip. */
export const SIMILARITY_TOOLTIP =
  'Cosine similarity between this cluster’s centre and the text of its closest '
  + 'procedure, 0.00 to 1.00. It measures how near the topics are, not whether that '
  + 'procedure would resolve these tickets. Below the calibrated threshold the cluster '
  + 'is flagged for a human look.'

/**
 * One cluster as a finding on a register: the claim first, then the evidence
 * that supports it — the dominant module and its share, the nearest procedure
 * with its distance, and three incidents you can actually open.
 */
export function GapCard({ cluster, threshold, onOpenSource }: {
  cluster: Cluster
  threshold: number
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const navigate = useNavigate()
  const share = Math.round(cluster.dominant_module_share * 100)
  const gap = cluster.is_gap

  return (
    /* A gap is marked, not alarmed: the handstamp is a badge and a 2px left
       edge, never a filled red ground. Four non-colour carriers say the same
       thing -- the badge word, the heading clause, the figure's "below the
       threshold" note, and the gaps-first ordering. */
    <li className={`rounded-xl border border-rule bg-sheet p-4
      ${gap ? 'border-l-2 border-l-stamp' : ''}`}>
      <div className="flex items-start gap-[9px]">
        <h3 className="min-w-0 flex-1 text-[15px] leading-[1.35]">
          <b className="font-mono">{cluster.size}</b>
          {' mostly '}<b>{cluster.dominant_module}</b>{' incidents'}
          {gap ? ', no SOP covers this' : ', covered by a procedure'}
        </h3>
        <span className="flex-none">
          {gap ? <Badge tone="stamp">Gap</Badge> : <Badge tone="plain">Covered</Badge>}
        </span>
      </div>

      <dl className="mt-[7px] flex flex-wrap items-baseline gap-x-[16px] gap-y-[3px]
        border-y border-rule py-[4px] text-[12.5px]">
        <div className="flex items-baseline gap-[6px]">
          <dt className="lab">Dominant module</dt>
          <dd><b>{cluster.dominant_module}</b>{' '}
            <span className="font-mono text-ink-2">{share}%</span>
            <span className="text-ink-2"> of the cluster</span></dd>
        </div>
        <div className="flex items-baseline gap-[6px]">
          <dt className="lab">Closest SOP</dt>
          <dd className="flex items-baseline gap-[6px]">
            <button
              type="button"
              aria-label={`Open procedure ${cluster.best_sop.sop_id}`}
              onClick={event => onOpenSource(
                { kind: 'sop', id: cluster.best_sop.sop_id }, event.currentTarget)}
              className="inline-block min-h-[24px] py-[4px] font-mono text-[11px]
                text-accent underline underline-offset-2"
            >
              {cluster.best_sop.sop_id}
            </button>
            <span>{cluster.best_sop.title}</span>
          </dd>
        </div>
        <div className="flex items-baseline gap-[6px]">
          <dt className="lab" title={SIMILARITY_TOOLTIP}>Similarity</dt>
          <dd title={SIMILARITY_TOOLTIP}>
            <span className={`font-mono ${gap ? 'font-semibold text-stamp' : ''}`}>
              {cluster.best_sop_similarity.toFixed(3)}
            </span>
            <span className="text-ink-2">
              {' '}{gap ? 'below' : 'at or above'} the {threshold.toFixed(3)} threshold
            </span>
          </dd>
        </div>
      </dl>

      <meter className="coverage-meter my-2 w-full" aria-label="Closest SOP similarity"
        min={0} max={1} low={threshold} optimum={1}
        value={Math.max(0, cluster.best_sop_similarity)} />
      <div className="flex items-baseline gap-[8px] pt-[6px] pb-[2px]">
        <p className="lab flex-1">Three incidents nearest the centre</p>
        <p className="lab" title={SIMILARITY_TOOLTIP}>To centre</p>
      </div>
      <ul>
        {cluster.sample_incidents.map(sample => (
          <li key={sample.id} className="border-b border-rule last:border-b-0">
            <button
              type="button"
              onClick={() => navigate('/incidents', { state: { incidentId: sample.id } })}
              className="flex w-full items-baseline gap-[8px] py-[4px] text-left
                hover:bg-accent-soft"
            >
              <span className="w-[86px] flex-none font-mono text-[11px] text-accent
                underline underline-offset-2">{sample.id}</span>
              <span className="min-w-0 flex-1 truncate text-[12.5px] leading-[1.45]">
                {sample.description}
              </span>
              <span className="w-[38px] flex-none text-right font-mono text-[11px]
                text-ink-2">{sample.similarity.toFixed(2)}</span>
            </button>
          </li>
        ))}
      </ul>
    </li>
  )
}
