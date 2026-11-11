import { Field } from '../components/Field'
import { Measure } from './Measure'
import { proxyHitRates } from './kpis'
import { num, str } from './metrics'
import type { Metrics } from './metrics'

/**
 * The two evaluations a script has already scored end to end: how well the
 * neighbour search agrees with itself, and how reliably a message code is found
 * and linked. Both say in the body what the figure is and is not.
 */
export function EvaluationPanels({ metrics }: { metrics: Metrics | undefined }) {
  return (
      <div className="flex gap-[11px]">
        <Field label="Similar-incident retrieval" className="min-w-0 flex-1"
          note={str(metrics, 'retrieval.split')
            ? `${str(metrics, 'retrieval.split')} split · train-only index` : ''}>
          <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
            The proxy hit rate asks whether a neighbour's recorded root cause is
            within a cosine threshold of the query's — scored by the same
            embedding model that did the retrieval, so it measures agreement with
            itself, not correctness. The SME hit rate is the one a person judges.
          </p>
          {proxyHitRates(metrics).map(rate => (
            <Measure
              key={rate.key}
              label={`Proxy hit rate at cosine ≥ ${rate.key}`}
              value={rate.value}
              n={num(metrics, 'retrieval.n_queries')}
            />
          ))}
          <Measure
            label="Mean top-1 similarity"
            value={num(metrics, 'retrieval.mean_top1_score')}
            n={num(metrics, 'retrieval.n_queries')}
            raw
          />
          <Measure
            label="SME hit rate"
            note="a person judging whether the neighbour was useful"
            value={num(metrics, 'retrieval.sme_hit_rate')}
            n={num(metrics, 'retrieval.sme_sheet_rows')}
            command="python -m eval.import_grades"
          />
        </Field>

        <Field label="SAP message lookup" className="min-w-0 flex-1"
          note={`${num(metrics, 'messages.catalog_codes') ?? '—'} codes, all unverified`}>
          <p className="max-w-[66ch] pb-[6px] text-[12.5px] leading-[1.55] text-ink-2">
            Detection is exact-code matching inside the ticket text. The SOP link
            was computed once at index time from the message text, so its accuracy
            is a property of the catalog, not of any one ticket.
          </p>
          <Measure
            label="Code detection rate, test split"
            value={num(metrics, 'messages.test.detection_rate')}
            n={num(metrics, 'messages.test.n')}
          />
          <Measure
            label="SOP-link accuracy, test split"
            note={`target ${num(metrics, 'messages.target_sop_link_accuracy') ?? '—'}`}
            value={num(metrics, 'messages.test.sop_link_accuracy')}
            n={num(metrics, 'messages.test.n')}
          />
          <Measure
            label="SOP-link accuracy, train and validation"
            value={num(metrics, 'messages.train_validation.sop_link_accuracy')}
            n={num(metrics, 'messages.train_validation.n')}
          />
          <Measure
            label="False positives on TRN tickets"
            note="TRN descriptions carry no catalog code, so this should stay at zero"
            value={num(metrics, 'messages.trn_test_false_positives.false_positive_rate')}
            n={num(metrics, 'messages.trn_test_false_positives.n')}
          />
          <Measure
            label="Identifiers that are not T100 message keys"
            note="dump names, transaction markers and IDM codes"
            value={num(metrics, 'messages.non_message_identifiers')}
            raw
          />
        </Field>
      </div>
  )
}
