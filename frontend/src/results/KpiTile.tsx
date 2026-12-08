import { Badge } from '../components/Badge'
import { percent } from './metrics'
import type { Kpi } from './kpis'

/**
 * One KPI as a box on the results sheet: the figure, the target it is measured
 * against, the baseline that makes the figure mean something, and the verdict
 * spelled out in a word.
 *
 * A KPI whose number does not exist yet draws **no rail** -- an empty 0-100
 * track with a target notch on it reads as zero at demo distance, and "not
 * measured" and "measured zero" are different facts this screen must not blur.
 * It keeps its target, its rule and the route to producing it.
 */
export function KpiTile({ kpi }: { kpi: Kpi }) {
  const value = kpi.value
  const missing = value === null
  return (
    <li data-state={missing ? "pending" : kpi.pass ? "pass" : "fail"} className={`kpi-tile flex flex-col border border-rule bg-sheet
      ${kpi.pass === false ? 'border-l-2 border-l-stamp' : ''}
      ${missing ? 'bg-sheet-2' : ''}`}>
      <div className="flex items-baseline justify-between gap-[7px] border-b
        border-rule px-[9px] pt-[5px] pb-[4px]">
        <h3 className="lab">{kpi.id}</h3>
        {missing ? <Badge tone="plain">{kpi.superseded ? 'Awaiting SME' : 'Not run yet'}</Badge>
          : kpi.pass ? <Badge tone="good">Met</Badge>
          : <Badge tone="stamp">Missed</Badge>}
      </div>

      <div className="flex flex-1 flex-col px-[9px] py-[7px]">
        <p className="text-[13px] leading-[1.35] font-semibold">{kpi.name}</p>

        {missing ? (
          <p className="pt-[4px] text-[12.5px] leading-[1.5] text-ink-2">
            Target <span className="font-mono">{percent(kpi.target, 0)}</span>.
            No number exists for the current answers yet.
            {kpi.superseded ? (
              <>
                {' '}The previous SME grade,{' '}
                <span className="font-mono">{percent(kpi.superseded.value, 1)}</span>
                {kpi.superseded.pass === false ? ' (missed)'
                  : kpi.superseded.pass ? ' (met)' : ''}, judged answers the pipeline
                no longer produces and is kept on record in{' '}
                <code className="font-mono break-all">{kpi.superseded.file}</code>.
              </>
            ) : null}
          </p>
        ) : (
          <>
            <p className="flex items-baseline gap-[7px] pt-[5px]">
              <span className="font-mono text-[32px] leading-[1.2] font-semibold
                tracking-[-0.015em]">
                {percent(value, 1)}
              </span>
              <span className="text-[11px] text-ink-2">
                target <span className="font-mono">{percent(kpi.target, 0)}</span>
              </span>
            </p>

            {/* An absolute 0-100 rail, so a weak figure looks weak: the bar is
                the measured value, the ink notch is the target it is judged
                against, and the open notch is the baseline it has to beat --
                without which 40% looks like a failure rather than a 6.7x lift. */}
            <div className="kpi-track relative mt-2 h-[11px] border border-rule-2 bg-sheet-2">
              <div
                className={kpi.pass ? 'h-full bg-accent' : 'h-full'}
                style={{
                  width: `${Math.min(100, Math.max(0, value * 100))}%`,
                  ...(kpi.pass ? {} : {
                    // Hatched, not filled: an unmet target is a box the form
                    // leaves unsigned, carried by pattern as well as colour.
                    backgroundImage: 'repeating-linear-gradient(135deg,'
                      + ' var(--stamp) 0 2px, transparent 2px 5px)',
                  }),
                }}
              />
              {kpi.baseline !== null ? (
                <span
                  aria-hidden="true"
                  className="absolute inset-y-0 w-px bg-ink-2"
                  style={{ left: `${kpi.baseline * 100}%` }}
                />
              ) : null}
              <span
                aria-hidden="true"
                className="absolute inset-y-0 w-[2px] bg-ink"
                style={{ left: `${kpi.target * 100}%` }}
              />
            </div>

            {kpi.baseline !== null ? (
              <p className="pt-[4px] text-[11px] leading-[1.5]">
                <span className="text-ink-2">{kpi.baselineLabel} </span>
                <span className="font-mono">{percent(kpi.baseline, 1)}</span>
                <span className="text-ink-2">
                  {' — this model is '}
                  <b className="font-mono text-ink">
                    {(value / Math.max(kpi.baseline, 1e-9)).toFixed(1)}×
                  </b>
                  {' it'}
                </span>
              </p>
            ) : null}
          </>
        )}

        <p className="pt-[6px] text-[11px] leading-[1.5] text-ink-2">
          {kpi.rule}
          {kpi.n !== null ? <> · n = <span className="font-mono">{kpi.n}</span></> : null}
        </p>

        <p className="mt-auto pt-[5px] text-[11px] leading-[1.5] text-ink-2">
          {missing ? (
            <>
              {kpi.waitingOn}{' '}
              <code className="font-mono text-ink break-all">{kpi.command}</code>
              {' '}writes it.
            </>
          ) : (
            <>from <code className="font-mono break-all">{kpi.source}</code></>
          )}
        </p>
      </div>
    </li>
  )
}
