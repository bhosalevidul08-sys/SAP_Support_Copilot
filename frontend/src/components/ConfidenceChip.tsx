/**
 * A copy's legibility box: how strong this stage's impression is.
 *
 * Confidence is carried three ways so none of them is colour alone -- the
 * printed figure, the bar's fill, and a hatched under-print plus the words
 * "Low confidence" under the threshold. WCAG 2.2 AA, 1.4.1.
 */

/** Below this, a stage is reported as a weak impression rather than an answer. */
export const LOW_CONFIDENCE = 0.5

export function ConfidenceChip({ value, invert = false, label = 'Confidence' }: {
  value: number
  /** On the ink team field, where the bar and figure invert to the rail's light. */
  invert?: boolean
  label?: string
}) {
  const percent = Math.round(value * 100)
  const low = value < LOW_CONFIDENCE
  return (
    <div className="pt-[5px]">
      <div className="flex items-center gap-[7px]">
        <b
          className={`text-[13px] font-bold ${invert ? 'text-rail-ink-strong' : 'text-ink'}`}
          aria-label={`${label} ${percent} per cent`}
        >
          {percent}%
        </b>
        <span
          aria-hidden="true"
          className={`h-[8px] min-w-0 flex-1 border
            ${invert ? 'border-rail-ink' : 'border-ink'}`}
          style={low ? {
            backgroundImage: `repeating-linear-gradient(135deg, ${
              invert ? 'var(--rail-ink)' : 'var(--ink-2)'} 0 2px, transparent 2px 5px)`,
          } : undefined}
        >
          <span
            className={`block h-full ${invert ? 'bg-rail-ink-strong' : 'bg-ink'}`}
            style={{ width: `${percent}%` }}
          />
        </span>
      </div>
      {/* Its own line, so a long team name can never push it out of its box. */}
      {low ? (
        <p className={`pt-[3px] text-[11px] font-semibold uppercase tracking-[0.08em]
          ${invert ? 'text-warn-on-ink' : 'text-stamp'}`}>
          Low confidence
        </p>
      ) : null}
    </div>
  )
}
