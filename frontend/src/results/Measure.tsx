import type { ReactNode } from 'react'
import { percent } from './metrics'

/**
 * One measured figure on a ruled row: what it is, what it came out at, over how
 * many items. A figure that does not exist yet says "Not run yet" and prints the
 * command — never a zero, never an empty cell.
 */
export function Measure({ label, value, n, note, command, raw,
  digits = 4 }: {
  label: string
  value: number | null
  n?: number | null
  note?: ReactNode
  /** Shown instead of the figure when `value` is null. */
  command?: string
  /** Render the number as-is rather than as a percentage. */
  raw?: boolean
  /** Decimal places for a raw number. A count wants none, a mean wants one. */
  digits?: number
}) {
  const missing = value === null
  return (
    <div className="flex items-baseline gap-[9px] border-b border-rule py-[4px]
      last:border-b-0">
      <span className="min-w-0 flex-1 text-[12.5px] leading-[1.45]">
        {label}
        {note ? <span className="block pt-[1px] text-[11px] text-ink-2">{note}</span> : null}
        {missing && command ? (
          <span className="block pt-[2px] text-[11px] text-ink-2">
            <code className="font-mono text-ink break-all">{command}</code>
            {' '}writes it.
          </span>
        ) : null}
      </span>
      {n !== undefined && n !== null ? (
        <span className="w-[46px] flex-none text-right font-mono text-[11px] text-ink-2">
          n={n}
        </span>
      ) : null}
      <span className={`w-[90px] flex-none whitespace-nowrap text-right
        font-mono text-[13px]
        ${missing ? 'text-[11px] text-ink-2' : 'font-semibold'}`}>
        {missing ? 'Not run yet'
          : raw ? <span className="text-ink-2">
              {value.toLocaleString('en-GB', { maximumFractionDigits: digits })}
            </span>
          : percent(value, 1)}
      </span>
    </div>
  )
}
