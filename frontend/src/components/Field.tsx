import { useId } from 'react'
import type { ReactNode } from 'react'

/**
 * One boxed field of the form: a ruled edge, a pre-printed label across the
 * top, and the filled-in content beneath. The page is built from these, so the
 * label is a real field label rather than decoration -- `FICO` on its own says
 * nothing about which stage produced it.
 */
export function Field({ label, note, as = 'section', ground, pad = true, className = '', labelFor, children }: {
  label: string
  /** The right-hand side of the label row: a count, a scale, a provenance note. */
  note?: ReactNode
  as?: 'section' | 'div' | 'form'
  /** A copy colour, when this field is one of the carbon copies. */
  ground?: string
  pad?: boolean
  className?: string
  labelFor?: string
  children: ReactNode
}) {
  const Tag = as
  const labelId = useId()
  return (
    <Tag
      /* With `labelFor` the heading becomes a <label for> on the control, which
         names the control but leaves the region itself anonymous -- the same
         defect P7b closed for the heading branch. The region keeps its name. */
      aria-label={labelFor ? label : undefined}
      aria-labelledby={labelFor ? undefined : labelId}
      className={`field flex min-w-0 flex-col ${className}`}
      style={ground ? { background: ground } : undefined}
    >
      <div className="flex items-baseline justify-between gap-3 border-b border-rule
        px-[9px] pt-[5px] pb-[4px]">
        {labelFor
          ? <label className="lab" htmlFor={labelFor}>{label}</label>
          : <h2 className="lab" id={labelId}>{label}</h2>}
        {note ? (
          <span className="text-[11px] leading-[1.4] text-ink-2">{note}</span>
        ) : null}
      </div>
      <div className={`flex min-h-0 min-w-0 flex-1 flex-col ${pad ? 'px-[9px] py-[7px]' : ''}`}>
        {children}
      </div>
    </Tag>
  )
}
