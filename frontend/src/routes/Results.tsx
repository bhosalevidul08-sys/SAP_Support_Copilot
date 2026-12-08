import { useMetrics } from '../api/hooks'
import { Field } from '../components/Field'
import { Button } from '../components/Button'
import { SkeletonLines } from '../components/Skeleton'
import { ChatbotTable } from '../results/ChatbotTable'
import { ConfusionGrid } from '../results/ConfusionGrid'
import { KpiTile } from '../results/KpiTile'
import { EvaluationPanels } from '../results/EvaluationPanels'
import { MeasuredPanels } from '../results/MeasuredPanels'
import { ModuleChart } from '../results/ModuleChart'
import { StageChart } from '../results/StageChart'
import { stageRows } from '../results/stageRows'
import { kpiTally, resolveKpis } from '../results/kpis'
import { accuracyMap, confusion, newestRun, num, runTime, str } from '../results/metrics'

/**
 * The results sheet. It reads `/api/metrics` and nothing else, so every figure
 * here is one a script actually wrote. Two routing targets are currently
 * missed and four KPIs have no number at all; both facts are shown rather than
 * styled around.
 */
export default function Results() {
  const query = useMetrics()
  const metrics = query.data
  const kpis = resolveKpis(metrics)
  const tally = kpiTally(kpis)
  const generated = newestRun(metrics)
  const beatsBaseline = kpis.filter(kpi =>
    kpi.value !== null && kpi.baseline !== null && kpi.value > kpi.baseline).length
  const empty = !query.isPending && Object.keys(metrics ?? {}).length === 0

  return (
    <div className="results-workspace pre-printed h-full min-h-0 overflow-y-auto p-4">
      <div className="mx-auto flex max-w-[1320px] flex-col gap-4">
        {/* The sheet's own masthead. The statement keeps its reading measure;
            the run stamp sits out on the label row, where the width the box
            actually has is, rather than trailing the prose at 66ch and
            leaving half an 1180px field empty. */}
        <section aria-labelledby="provenance" className="results-provenance">
          <div className="flex items-baseline justify-between gap-[16px] border-b
            border-rule px-[11px] pt-[6px] pb-[5px]">
            <h2 id="provenance" className="text-[13px] font-semibold">
              Synthetic data: smoke test
            </h2>
            {/* Each label stays tight to the figure it names; the pairs sit
                apart, so the row reads as two stamps and not one run-on. */}
            <p className="flex flex-none items-baseline gap-[18px] text-[11px] text-ink-2">
              <span className="flex items-baseline gap-[6px]">
                <span className="lab">Newest run</span>
                <span className="font-mono text-ink">{runTime(generated)}</span>
              </span>
              {str(metrics, 'routing.model.embed_model')
                ? <span className="flex items-baseline gap-[6px]">
                  <span className="lab">Embeddings</span>
                  <span className="font-mono">
                    {str(metrics, 'routing.model.embed_model')}
                  </span>
                </span>
                : null}
            </p>
          </div>
          <p className="max-w-[66ch] px-[11px] py-[7px] text-[12.5px]
            leading-[1.55] text-ink-2">
            Every ticket, procedure and message code behind these numbers was
            constructed for this demo. A score here says the pipeline ran end to end
            and produced something measurable — it says nothing about how the same
            pipeline would behave on real SAP incidents.
          </p>
        </section>

        {query.isError ? (
          <p className="unsigned px-[9px] py-[7px] text-[13px]">
            {query.error instanceof Error ? query.error.message
              : 'The metrics file could not be read.'}
            <Button className="ml-2" onClick={() => void query.refetch()}>Retry</Button>
          </p>
        ) : null}

        {empty ? (
          <Field label="Nothing measured yet">
            <p className="max-w-[76ch] py-[9px] text-[13px] leading-[1.6]">
              <code className="font-mono">backend/eval/results/metrics.json</code> is
              missing or empty, so there is nothing to report. Run{' '}
              <code className="font-mono">python -m eval.run_all</code> from the{' '}
              <code className="font-mono">backend</code> directory to produce it: it chains{' '}
              <code className="font-mono">eval_routing</code>,{' '}
              <code className="font-mono">eval_retrieval</code>,{' '}
              <code className="font-mono">eval_messages</code>,{' '}
              <code className="font-mono">eval_chatbot</code> and{' '}
              <code className="font-mono">import_grades</code>.
            </p>
          </Field>
        ) : null}

        <Field
          label="Project KPIs"
          note={query.isPending ? 'reading' : (
            <>
              {tally.passed} of {tally.measured} targets met
              {beatsBaseline > 0 ? <>, {beatsBaseline === tally.measured ? 'both' : beatsBaseline}
                {' '}well clear of the majority baseline</> : null}
              {/* Only said while it is true: once every sheet is graded, a
                  trailing "0 waiting on an SME" is noise on the one line
                  that has to carry the verdict. */}
              {kpis.length - tally.measured > 0
                ? <>{' · '}{kpis.length - tally.measured} waiting on an SME</>
                : null}
            </>
          )}
        >
          {query.isPending ? <SkeletonLines lines={5} /> : (
            <ul className="kpi-grid">
              {kpis.map(kpi => <KpiTile key={kpi.id} kpi={kpi} />)}
            </ul>
          )}
        </Field>

        {!query.isPending && !empty ? (
          <>
            <div className="results-charts">
              <Field label="Routing · each stage against its baselines"
                note={str(metrics, 'routing.model.trained_at')
                  ? `trained ${runTime(str(metrics, 'routing.model.trained_at'))}` : ''}
                className="min-w-0 flex-1">
                <StageChart rows={stageRows(metrics)} />
              </Field>
              <Field label="Routing · module accuracy, by module"
                note="stage 1 of the cascade" className="min-w-0 flex-1">
                <ModuleChart
                  rows={accuracyMap(metrics, 'routing.module.per_module')}
                  target={num(metrics, 'routing.module.target')}
                />
              </Field>
            </div>

            <Field label="Routing · module confusion matrix"
              note="15 × 15, test split">
              <ConfusionGrid data={confusion(metrics, 'routing.module.confusion_matrix')} />
            </Field>

            <EvaluationPanels metrics={metrics} />

            <MeasuredPanels metrics={metrics} />

            <Field label="Chatbot · the 33 fresh held-out questions (v2)"
              note="frozen before measurement: never used to tune a prompt or a threshold">
              <ChatbotTable metrics={metrics} />
            </Field>
          </>
        ) : null}
      </div>
    </div>
  )
}
