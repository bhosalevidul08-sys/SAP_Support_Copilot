import { Bar, BarChart, CartesianGrid, LabelList, ReferenceLine, ResponsiveContainer,
  XAxis, YAxis } from 'recharts'
import { AXIS_LINE, GRID_LINE, SERIES, TICK, VALUE_LABEL, asPercent,
  asPercentTick } from './chartTheme'
import { CHART_HEIGHT, Y_TICKS, asPercent1 } from './chartTheme'
import type { StageRow } from './stageRows'

/**
 * Each cascade stage against the two baselines it has to beat.
 *
 * Grouped bars, one group per stage. The measured value is the solid accent
 * mark; the baselines are a hollow ruled box and a hatched one, so the three
 * series are told apart by mark and by their printed values, never by hue --
 * this palette cannot carry a categorical hue set (see `chartTheme.ts`).
 */
export function StageChart({ rows }: { rows: readonly StageRow[] }) {
  if (rows.length === 0) {
    return <p className="py-[9px] text-[13px] text-ink-2">
      Routing has not been scored yet. Run{' '}
      <code className="font-mono">python -m eval.eval_routing</code>.
    </p>
  }
  const targets = rows.filter(row => row.target !== null)
  return (
    <div>
      <Legend />
      {/* Sized to include the axis band, so the card never grows a nested
          scrollbar that clips the stage names. */}
      <div aria-hidden="true" style={{ height: CHART_HEIGHT }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={rows as StageRow[]}
            margin={{ top: 14, right: 8, bottom: 4, left: 2 }}
            accessibilityLayer={false}
            barCategoryGap="22%"
            barGap={2}
          >
            <CartesianGrid vertical={false} {...GRID_LINE} />
            <XAxis dataKey="stage" tick={TICK} axisLine={AXIS_LINE} tickLine={false} />
            <YAxis
              domain={[0, 1]}
              ticks={Y_TICKS}
              tickFormatter={asPercentTick}
              tick={TICK}
              axisLine={AXIS_LINE}
              tickLine={false}
              width={38}
            />
            {targets.map(row => (
              <ReferenceLine
                key={row.stage}
                y={row.target ?? 0}
                className="chart-target"
                ifOverflow="extendDomain"
              />
            ))}
            {/* The measured value leads its group: the baselines are the
                reference it is read against, not the subject. */}
            <Bar dataKey="model" name="This model"
              className={SERIES.model} isAnimationActive={false}>
              <LabelList dataKey="model" position="top"
                formatter={(value: unknown) =>
                  typeof value === 'number' ? asPercent(value) : ''}
                {...VALUE_LABEL} />
            </Bar>
            <Bar dataKey="majority" name="Majority baseline"
              className={SERIES.majority} isAnimationActive={false} />
            <Bar dataKey="tfidf" name="TF-IDF baseline"
              className={SERIES.tfidf} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <Table rows={rows} />
    </div>
  )
}

/** The marks, drawn as they appear in the plot. Identity is never hue here. */
function Legend() {
  return (
    <ul className="flex flex-wrap items-center gap-x-[14px] gap-y-[3px] pb-[6px]
      text-[11px]">
      {[
        { label: 'Measured value', className: 'bg-accent' },
        { label: 'Majority baseline', className: 'bg-sheet-2 border border-rule-3' },
        { label: 'TF-IDF baseline', className: 'border border-dashed border-rule-3' },
        { label: 'Target', target: true },
      ].map(item => (
        <li key={item.label} className="flex items-center gap-[5px]">
          <span
            aria-hidden="true"
            className={`h-[10px] w-[12px] flex-none ${item.className ?? ''}
              ${item.target ? 'h-0 border-t border-dashed border-ink' : ''}`}
          />
          {item.label}
        </li>
      ))}
    </ul>
  )
}

/**
 * How the measured value did against the two references it is read against.
 *
 * Scored on its own, not on whether the stage happens to carry a target: a
 * model that loses to a majority-class baseline is the most important fact a
 * stage can report, and Destination and Tier have no target to hang it on.
 */
function verdict(row: StageRow): { text: string; beaten: boolean } {
  const worse = [
    row.model < row.majority ? 'majority' : null,
    row.model < row.tfidf ? 'TF-IDF' : null,
  ].filter((name): name is string => name !== null)
  if (worse.length === 0) return { text: 'beats both', beaten: false }
  return { text: `beaten by ${worse.join(' and ')}`, beaten: true }
}

/** The table twin: every plotted value in text, so no value is hover-only. */
function Table({ rows }: { rows: readonly StageRow[] }) {
  return (
    <table className="mt-[9px] w-full border-t border-rule-3 text-[11px]">
      <caption className="lab pb-[4px] text-left">
        The same figures as text
      </caption>
      <thead>
        <tr className="border-b border-rule">
          <th scope="col" className="lab py-[3px] text-left">Stage</th>
          <th scope="col" className="lab py-[3px] text-right">n</th>
          <th scope="col" className="lab py-[3px] text-right">Model</th>
          <th scope="col" className="lab py-[3px] text-right">Majority</th>
          <th scope="col" className="lab py-[3px] text-right">TF-IDF</th>
          <th scope="col" className="lab py-[3px] text-right">Target</th>
          <th scope="col" className="lab py-[3px] pl-[9px] text-left">Against baselines</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(row => (
          <tr key={row.stage} className="border-b border-rule last:border-b-0">
            <th scope="row" className="py-[3px] text-left font-normal">{row.stage}</th>
            <td className="py-[3px] text-right font-mono text-ink-2">{row.n}</td>
            <td className={`py-[3px] text-right font-mono font-semibold ${
              row.target !== null && row.model < row.target ? 'text-stamp' : ''}`}>
              {asPercent1(row.model)}%
            </td>
            <td className="py-[3px] text-right font-mono">{asPercent1(row.majority)}%</td>
            <td className="py-[3px] text-right font-mono">{asPercent1(row.tfidf)}%</td>
            <td className="py-[3px] text-right font-mono text-ink-2">
              {row.target === null ? '—' : `${asPercent1(row.target)}%`}
            </td>
            <td className={`py-[3px] pl-[9px] text-left
              ${verdict(row).beaten ? 'font-semibold text-stamp' : ''}`}>
              {verdict(row).text}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}
