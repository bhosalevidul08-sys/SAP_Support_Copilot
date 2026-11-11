import { Bar, BarChart, CartesianGrid, Cell, LabelList, ReferenceLine,
  ResponsiveContainer, XAxis, YAxis } from 'recharts'
import { AXIS_LINE, CHART_HEIGHT, GRID_LINE, MISSED, SINGLE, TICK, VALUE_LABEL,
  Y_TICKS, asPercent, asPercent1, asPercentTick } from './chartTheme'

export type ModuleRow = { key: string; accuracy: number; n: number }

/**
 * Stage-1 accuracy per module, worst first.
 *
 * One series, so one mark for every bar: a value ramp here would double-encode
 * bar length as hue and burn the only free channel. The target is a dashed
 * reference rule, and the bars that fall short are hatched -- a pattern, not a
 * second colour, so the "missed" state survives a reader who sees no colour.
 */
export function ModuleChart({ rows, target }: {
  rows: readonly ModuleRow[]
  target: number | null
}) {
  if (rows.length === 0) {
    return <p className="py-[9px] text-[13px] text-ink-2">
      Per-module accuracy has not been scored yet. Run{' '}
      <code className="font-mono">python -m eval.eval_routing</code>.
    </p>
  }
  const sorted = [...rows].sort((a, b) => a.accuracy - b.accuracy || a.key.localeCompare(b.key))
  const below = target === null ? 0 : sorted.filter(row => row.accuracy < target).length

  return (
    <div>
      <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
        Sorted worst first.{' '}
        {target === null ? null : (
          <>
            <b className="font-mono">{below}</b> of {sorted.length} modules sit below the{' '}
            <span className="font-mono">{asPercent(target)}%</span> target (hatched).{' '}
          </>
        )}
        n is <span className="font-mono">
          {Math.min(...sorted.map(row => row.n))}–{Math.max(...sorted.map(row => row.n))}
        </span>{' '}per module, so a gap of less than roughly 20 points between two
        modules is not distinguishable at this sample size — read the ranking as
        rough bands, not an order.
      </p>
      <div aria-hidden="true" style={{ height: CHART_HEIGHT }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={sorted as ModuleRow[]}
            margin={{ top: 14, right: 6, bottom: 4, left: 2 }}
            barCategoryGap="20%"
            accessibilityLayer={false}
          >
            <defs>
              <pattern id="chart-hatch-stamp" width="5" height="5"
                patternTransform="rotate(135)" patternUnits="userSpaceOnUse">
                <rect width="5" height="5" fill="var(--stamp-soft)" />
                <line x1="0" y1="0" x2="0" y2="5" stroke="var(--stamp)" strokeWidth="2" />
              </pattern>
            </defs>
            <CartesianGrid vertical={false} {...GRID_LINE} />
            <XAxis dataKey="key" tick={TICK} axisLine={AXIS_LINE} tickLine={false}
              interval={0} />
            <YAxis domain={[0, 1]} ticks={Y_TICKS} tickFormatter={asPercentTick}
              tick={TICK} axisLine={AXIS_LINE} tickLine={false} width={38} />
            {target === null ? null : (
              <ReferenceLine y={target} className="chart-target" />
            )}
            <Bar dataKey="accuracy" className={SINGLE} isAnimationActive={false}>
              {sorted.map(row => (
                <Cell
                  key={row.key}
                  className={target !== null && row.accuracy < target ? MISSED : SINGLE}
                />
              ))}
              <LabelList dataKey="accuracy" position="top"
                formatter={(value: unknown) =>
                  typeof value === 'number' ? asPercent(value) : ''}
                {...VALUE_LABEL} />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      <table className="mt-[9px] w-full border-t border-rule-3 text-[11px]">
        <caption className="lab pb-[4px] text-left">The same figures as text</caption>
        <thead>
          <tr className="border-b border-rule">
            <th scope="col" className="lab py-[3px] text-left">Module</th>
            <th scope="col" className="lab py-[3px] text-right">n</th>
            <th scope="col" className="lab py-[3px] text-right">Accuracy</th>
            <th scope="col" className="lab py-[3px] text-left pl-[9px]">Against target</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map(row => {
            const missed = target !== null && row.accuracy < target
            return (
              <tr key={row.key} className="border-b border-rule last:border-b-0">
                <th scope="row" className="py-[3px] text-left font-normal">{row.key}</th>
                <td className="py-[3px] text-right font-mono text-ink-2">{row.n}</td>
                <td className={`py-[3px] text-right font-mono font-semibold
                  ${missed ? 'text-stamp' : ''}`}>{asPercent1(row.accuracy)}%</td>
                <td className="py-[3px] pl-[9px] text-left">
                  {target === null ? '—' : missed ? 'below' : 'at or above'}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
