import type { ConfusionMatrix } from './metrics'
import { STEPS, bandOf, rampLevels } from './ramp'

/**
 * The 15x15 module confusion matrix as a CSS-grid heatmap.
 *
 * Sequential, so one hue light to dark: the accent, mixed over the sheet. The
 * ramp stops at 40% deliberately -- past that, 11px ink text drops under 4.5:1
 * on the dark sheet (measured: 13.0:1 and 10.5:1 at the two bands in use). The
 * count printed in the cell is the primary carrier, not the tint: every
 * non-zero cell prints it, the diagonal is the canary copy field rather than a
 * step of the ramp, and each cell carries a sentence naming true, predicted and
 * count. Zero cells stay blank; 183 printed zeros would bury the 42 that hold
 * something. A row's own total and recall sit at its right-hand end, so "which
 * module leaks" is a read along one row rather than a sum by eye.
 */
export function ConfusionGrid({ data }: { data: ConfusionMatrix | null }) {
  if (!data) {
    return <p className="py-[9px] text-[13px] text-ink-2">
      The confusion matrix has not been produced yet. Run{' '}
      <code className="font-mono">python -m eval.eval_routing</code>.
    </p>
  }
  const { labels, matrix } = data
  const levels = rampLevels(matrix)
  const total = matrix.flat().reduce((sum, cell) => sum + cell, 0)
  const correct = matrix.reduce((sum, row, index) => sum + (row[index] ?? 0), 0)

  return (
    <div>
      <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
        Rows are the true module, columns the predicted one.{' '}
        <b className="font-mono">{correct}</b> of <b className="font-mono">{total}</b>{' '}
        test tickets land on the diagonal; the other{' '}
        <b className="font-mono">{total - correct}</b> are off it. Every cell that holds
        a ticket prints its count — the shade only ranks them.
      </p>

      <ul className="flex flex-wrap items-center gap-x-[12px] gap-y-[3px] pb-[7px]
        text-[11px] text-ink-2">
        <li className="flex items-center gap-[5px]">
          <span aria-hidden="true" className="h-[11px] w-[11px] border border-rule-3"
            style={{ background: 'var(--copy-2)' }} />
          Correct (the diagonal)
        </li>
        {levels.map((level, index) => (
          <li key={level} className="flex items-center gap-[5px]">
            <span aria-hidden="true"
              className={`${STEPS[index]} h-[11px] w-[11px] border border-rule`} />
            {level} misroute{level === 1 ? '' : 's'}
          </li>
        ))}
      </ul>

      <div
        tabIndex={0}
        role="region"
        aria-label="Module confusion matrix, scrollable"
        className="overflow-x-auto"
      >
        <table className="border-collapse text-[11px]">
          <caption className="sr-only">
            Module routing confusion matrix, {labels.length} by {labels.length}.
            Rows are the true module, columns the predicted module; the last two
            columns give each row its total and its recall.
          </caption>
          <thead>
            <tr>
              <td />
              {labels.map(label => (
                <th key={label} scope="col"
                  className="h-[52px] w-[26px] border-b border-rule-3 p-0 align-bottom">
                  <span className="block origin-bottom-left translate-x-[17px]
                    -rotate-90 whitespace-nowrap pb-[3px] font-mono text-[11px]
                    leading-none text-ink-2">{label}</span>
                </th>
              ))}
              <th scope="col" className="lab border-b border-rule-3 pl-[11px]
                align-bottom text-right">n</th>
              <th scope="col" className="lab border-b border-rule-3 pl-[9px]
                align-bottom text-right">Recall</th>
            </tr>
          </thead>
          <tbody>
            {matrix.map((row, y) => {
              const rowTotal = row.reduce((sum, cell) => sum + cell, 0)
              const recall = rowTotal === 0 ? 0 : (row[y] ?? 0) / rowTotal
              return (
                <tr key={labels[y]}>
                  <th scope="row" className="border-r border-rule-3 pr-[6px] text-right
                    font-mono text-[11px] font-normal whitespace-nowrap">
                    {labels[y]}
                  </th>
                  {row.map((count, x) => {
                    const diagonal = x === y
                    return (
                      <td
                        key={labels[x]}
                        className={`h-[26px] w-[26px] border p-0 text-center font-mono
                          ${diagonal
                            ? 'border-rule-3 font-semibold'
                            : `border-rule ${count > 0
                                ? STEPS[bandOf(count, levels)] : ''}`}`}
                        style={diagonal && count > 0
                          ? { background: 'var(--copy-2)' } : undefined}
                      >
                        <span aria-hidden="true">{count === 0 ? '' : count}</span>
                        <span className="sr-only">
                          {count} {count === 1 ? 'ticket' : 'tickets'}, true {labels[y]},
                          predicted {labels[x]}
                        </span>
                      </td>
                    )
                  })}
                  <td className="pl-[11px] text-right font-mono text-ink-2">{rowTotal}</td>
                  <td className={`pl-[9px] text-right font-mono
                    ${recall < 0.7 ? 'font-semibold text-stamp' : ''}`}>
                    {(recall * 100).toFixed(0)}%
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
