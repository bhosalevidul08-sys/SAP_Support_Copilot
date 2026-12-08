import type { ResolveContext } from '../api/events'
import { Field } from '../components/Field'

type Cause = ResolveContext['causes'][number]

/**
 * Ranked likely causes, as weight bars on one absolute 0-100 axis.
 *
 * The axis is never rescaled to the set's maximum: a cause carrying 30% of the
 * evidence has to look like 30%, so a weak, split set of neighbours reads as
 * weak rather than as a confident winner.
 *
 * Selecting a cause highlights the incidents behind it in the table below.
 */
export function CausesPanel({ causes, selected, onSelect, onHover }: {
  causes: Cause[]
  selected: string | null
  onSelect: (label: string | null) => void
  onHover: (label: string | null) => void
}) {
  return (
    <Field
      label="Likely causes"
      note={causes.length
        ? `${causes[0].kind === 'category' ? 'Root-cause categories' : 'Recorded causes'}
           · share of evidence, absolute scale`
        : undefined}
    >
      {causes.length === 0 ? (
        <p className="py-[4px] text-[13px] text-ink-2">
          The retrieved neighbours record no root cause to rank.
        </p>
      ) : (
        <>
          <ul>
            {causes.map(cause => {
              const active = selected === cause.label
              const percent = cause.weight * 100
              return (
                <li key={cause.label}>
                  <button
                    type="button"
                    aria-pressed={active}
                    onPointerEnter={() => onHover(cause.label)}
                    onPointerLeave={() => onHover(null)}
                    onClick={() => onSelect(active ? null : cause.label)}
                    title={`Evidence: ${cause.evidence_ids.join(', ')}`}
                    className={`grid w-full grid-cols-[minmax(0,1.5fr)_minmax(30px,1fr)_44px]
                      items-center gap-[10px] border border-transparent px-[3px]
                      py-[4px] text-left hover:border-rule-2
                      ${active ? 'border-accent bg-accent-soft' : ''}`}
                  >
                    <span className="min-w-0 truncate text-[13px]">{cause.label}</span>
                    <span aria-hidden="true"
                      className="h-[11px] border border-rule-2 bg-sheet-2">
                      <span className="cause-fill block h-full bg-accent"
                        style={{ width: `${percent}%` }} />
                    </span>
                    <span className="text-right text-[13px] font-bold">
                      {percent.toFixed(1)}%
                      <span className="sr-only"> per cent of the evidence,
                        from {cause.evidence_ids.length} incidents</span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
          {/* The axis sits under the bar column exactly, so the absolute scale
              it claims is the scale the reader can check. */}
          <div className="mt-[3px] grid grid-cols-[minmax(0,1.5fr)_minmax(30px,1fr)_44px] gap-[10px] px-[3px]">
            <span />
            <span className="flex justify-between border-t border-rule pt-[2px]
              text-[11px] text-ink-2">
              <span>0</span><span>50</span><span>100%</span>
            </span>
            <span />
          </div>
          {/* The height is reserved whether or not a cause is selected: this
              panel sits above a table, and the table must not move. */}
          <p className="h-[19px] pt-[4px] text-[12.5px] text-ink-2">
            {selected ? (
              <>
                Marked the incidents behind {selected}.
                {' '}<button type="button" onClick={() => onSelect(null)}
                  className="text-accent underline hover:no-underline">Clear</button>
              </>
            ) : 'Select a cause to mark its evidence below.'}
          </p>
        </>
      )}
    </Field>
  )
}
