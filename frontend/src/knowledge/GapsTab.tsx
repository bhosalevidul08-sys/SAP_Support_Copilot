import { useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useGaps } from '../api/hooks'
import { Badge } from '../components/Badge'
import type { SourceTarget } from '../components/CitationChip'
import { SkeletonLines } from '../components/Skeleton'
import { GapCard, SIMILARITY_TOOLTIP } from './GapCard'

/**
 * Where the procedure library has nothing to say. Sixty clusters over the 1,500
 * TRN incidents, gaps first; the covered ones are kept but folded away, because
 * the finding is the gap and the rest is the control group that proves it.
 */
export function GapsTab({ onOpenSource }: {
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const [showCovered, setShowCovered] = useState(false)
  const report = useGaps()

  if (report.isPending) return <SkeletonLines lines={10} />
  if (report.isError || !report.data) {
    return (
      <p className="unsigned px-[9px] py-[7px] text-[13px]">
        {report.error instanceof Error ? report.error.message
          : 'The coverage report could not be read.'}
        {' '}Rebuild it with <code className="font-mono">python -m app.gaps --rebuild</code>.
      </p>
    )
  }

  const { clusters, threshold, gap_count: gapCount } = report.data
  const gaps = clusters.filter(cluster => cluster.is_gap)
  const covered = clusters.filter(cluster => !cluster.is_gap)
  const Chevron = showCovered ? ChevronDown : ChevronRight

  return (
    <div className="flex flex-col gap-[11px]">
      <p className="max-w-[88ch] border border-rule-2 bg-sheet-2 px-[11px] py-[7px]
        text-[12.5px] leading-[1.6]">
        The 1,500 TRN incidents were clustered into 60 groups, and each group's centre
        compared with all 90 procedures.{' '}
        <b>{gapCount} of 60</b> clusters sit below a similarity of{' '}
        <span className="font-mono" title={SIMILARITY_TOOLTIP}>
          {threshold.toFixed(3)}
        </span>
        {' '}and are flagged here. That threshold was calibrated to a review budget,
        not to ground truth: a flagged cluster is worth a human look, not a proven hole
        in the library. Cluster keywords are generated from the incidents' own words.
      </p>

      <p className="flex flex-wrap items-center gap-[7px] text-[12.5px] leading-[1.6]">
        <Badge tone="stamp">Draft SOP: SME validation required</Badge>
        <span className="max-w-[80ch]">
          All 90 procedures this coverage is measured against are drafts awaiting SME
          validation, so "no SOP covers this" is a statement about an unvalidated
          library.
        </span>
      </p>

      <section aria-labelledby="gaps-heading">
        <h2 id="gaps-heading" className="lab pb-[5px]">
          Uncovered · {gaps.length} cluster{gaps.length === 1 ? '' : 's'}
        </h2>
        <ul className="flex flex-col gap-[9px]">
          {gaps.map(cluster => (
            <GapCard
              key={cluster.cluster_id}
              cluster={cluster}
              threshold={threshold}
              onOpenSource={onOpenSource}
            />
          ))}
        </ul>
      </section>

      <section aria-labelledby="covered-heading">
        <h2 id="covered-heading">
          <button
            type="button"
            aria-expanded={showCovered}
            aria-controls="covered-list"
            onClick={() => setShowCovered(value => !value)}
            className="flex w-full items-center gap-[6px] border-y border-rule
              py-[5px] text-left hover:bg-accent-soft"
          >
            <Chevron size={13} aria-hidden="true" />
            <span className="lab">
              Covered · {covered.length} cluster{covered.length === 1 ? '' : 's'}
            </span>
            <span className="text-[11px] text-ink-2">
              {showCovered ? 'hide' : 'show'}
            </span>
          </button>
        </h2>
        <ul id="covered-list" hidden={!showCovered}
          className="flex flex-col gap-[9px] pt-[9px]">
          {covered.map(cluster => (
            <GapCard
              key={cluster.cluster_id}
              cluster={cluster}
              threshold={threshold}
              onOpenSource={onOpenSource}
            />
          ))}
        </ul>
      </section>
    </div>
  )
}
