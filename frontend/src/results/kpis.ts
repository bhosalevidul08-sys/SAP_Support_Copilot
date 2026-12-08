import { at, bool, num, numberMap } from './metrics'
import type { Metrics } from './metrics'

export type Kpi = {
  id: string
  name: string
  /** null when the number does not exist yet. Never shown as zero. */
  value: number | null
  target: number
  /** How the target is met, in words, because `>= 0.85` is not self-explaining. */
  rule: string
  pass: boolean | null
  /** How many items the number was measured over, null when it has not run. */
  n: number | null
  /** The metrics.json section the figure is read from. */
  source: string
  /** Where a missing number comes from, before the command can write it. */
  waitingOn: string
  /** What will produce it. */
  command: string
  /**
   * For a KPI a person has to grade: where the import records how many rows of
   * its sheet actually carry a judgement. Zero graded rows means no figure
   * exists, whatever any other section of the file says.
   */
  gradedCount?: string
  /** The reference the figure has to beat, where the evaluation records one. */
  baseline: number | null
  baselineLabel: string
  /** Where that baseline is read from. */
  baselineSource?: string
  /**
   * An SME result that no longer counts because the answers it judged have since
   * been replaced. Kept on screen so a re-export can never quietly hide a miss.
   */
  superseded?: Superseded | null
}

export type Superseded = { value: number | null; pass: boolean | null; file: string }

/**
 * The six KPIs, in the order the project defines them.
 *
 * `metrics.kpis` is written by `eval/import_grades.py` once SME grades exist and
 * is preferred whenever it is there. Until then each KPI is read from the section
 * that already holds it, and the four waiting on a human grader resolve to null
 * -- which the dashboard renders as "Not run yet" plus this command, never as a
 * zero and never as a blank.
 */
const GRADING = 'An SME grades the sheets in backend/eval/grading/, then'

const DEFINITIONS: readonly Omit<Kpi, 'value' | 'pass' | 'n' | 'baseline'>[] = [
  {
    id: 'kpi1',
    name: 'Module routing accuracy',
    target: 0.85,
    rule: 'at least 0.85 over the 195 test tickets',
    source: 'routing.kpi.kpi1_module_accuracy_195.value',
    waitingOn: 'Run',
    command: 'python -m eval.eval_routing',
    baselineLabel: 'majority-class baseline',
    baselineSource: 'routing.module.baselines.majority.accuracy',
  },
  {
    id: 'kpi2',
    name: 'Exact support team',
    target: 0.60,
    rule: 'at least 0.60, and above the majority baseline',
    source: 'routing.kpi.kpi2_exact_team_accuracy_150.value',
    waitingOn: 'Run',
    command: 'python -m eval.eval_routing',
    baselineLabel: 'majority-class baseline',
    baselineSource: 'routing.cascade.team.baselines.majority.accuracy',
  },
  {
    id: 'kpi3',
    name: 'Similar-incident usefulness (SME)',
    target: 0.70,
    rule: 'at least 0.70 of 50 graded retrievals judged useful',
    source: 'retrieval.sme_hit_rate',
    gradedCount: 'grade_import.sheets.retrieval.n_graded',
    waitingOn: GRADING,
    command: 'python -m eval.import_grades',
    baselineLabel: '',
  },
  {
    id: 'kpi4',
    name: 'Resolution steps useful (SME)',
    target: 0.60,
    rule: 'at least 0.60 graded 4 or 5 of 40',
    source: 'resolution.useful_rate',
    gradedCount: 'grade_import.sheets.resolution.n_graded',
    waitingOn: GRADING,
    command: 'python -m eval.import_grades',
    baselineLabel: '',
  },
  {
    id: 'kpi5',
    name: 'KB drafts accepted (SME)',
    target: 0.70,
    rule: 'at least 0.70 accepted or light-edits of 20',
    source: 'kb.accept_rate',
    gradedCount: 'grade_import.sheets.kb.n_graded',
    waitingOn: GRADING,
    command: 'python -m eval.import_grades',
    baselineLabel: '',
  },
  {
    id: 'kpi6',
    name: 'Chatbot answers correct (SME)',
    target: 0.85,
    rule: 'at least 0.85 of 30, all 3 declines handled, 0 unsafe',
    source: 'chatbot.sme_correct_rate',
    gradedCount: 'grade_import.sheets.chatbot.n_graded',
    waitingOn: 'Run python -m eval.eval_chatbot; then, once an SME has graded '
      + 'backend/eval/grading/chatbot_heldout_v2_33.csv,',
    command: 'python -m eval.import_grades',
    baselineLabel: '',
  },
]

/** Where each KPI's sample size lives, when it is not carried beside the value. */
const COUNTS: Record<string, string> = {
  kpi1: 'routing.module.overall.n',
  kpi2: 'routing.cascade.team.model.n',
  kpi3: 'retrieval.sme_sheet_rows',
  kpi4: 'resolution.n',
  kpi5: 'kb.n',
  kpi6: 'chatbot.n',
}

/** Read one KPI from the canonical `metrics.kpis` entry, when P9 has written it. */
function canonical(metrics: Metrics | undefined, id: string): Partial<Kpi> | null {
  const entries = at(metrics, 'kpis')
  if (!Array.isArray(entries)) return null
  const found = entries.find(entry =>
    typeof entry === 'object' && entry !== null && 'id' in entry
    && (entry as { id: unknown }).id === id) as Record<string, unknown> | undefined
  if (!found) return null
  const old = found.superseded as Record<string, unknown> | undefined
  return {
    value: typeof found.value === 'number' ? found.value : null,
    pass: typeof found.pass === 'boolean' ? found.pass : null,
    n: typeof found.n === 'number' ? found.n : null,
    superseded: old && typeof old === 'object' ? {
      value: typeof old.value === 'number' ? old.value : null,
      pass: typeof old.pass === 'boolean' ? old.pass : null,
      file: typeof old.file === 'string' ? old.file : '',
    } : null,
  }
}

export function resolveKpis(metrics: Metrics | undefined): Kpi[] {
  return DEFINITIONS.map(definition => {
    // A KPI a person has to grade has no figure until a person has graded it.
    // `metrics.kpis` has carried a proxy in that slot -- KPI6 arrived as the
    // literal keyword-overlap rate, which is not what "answers correct (SME)"
    // means -- so the graded-row count is read first and an ungraded KPI stays
    // null however the canonical entry is filled in.
    const graded = definition.gradedCount
      ? num(metrics, definition.gradedCount) ?? 0 : null
    const override = canonical(metrics, definition.id)
    if (graded === 0) {
      return { ...definition, value: null, n: null, pass: null, baseline: null,
        superseded: override?.superseded ?? null }
    }
    const value = override?.value ?? num(metrics, definition.source)
    const n = override?.n ?? num(metrics, COUNTS[definition.id] ?? '')
    // `eval_routing` records its own verdict; prefer it over recomputing one.
    let pass = override?.pass
      ?? bool(metrics, definition.source.replace(/\.value$/, '.met'))
      ?? null
    if (pass === null && value !== null) {
      pass = value >= definition.target
      // KPI2 carries a second condition: beating the majority baseline.
      if (definition.id === 'kpi2') {
        const majority = num(metrics, 'routing.cascade.team.baselines.majority.accuracy')
        if (majority !== null) pass = pass && value > majority
      }
    }
    const baseline = definition.baselineSource
      ? num(metrics, definition.baselineSource) : null
    return { ...definition, value, n, pass, baseline }
  })
}

/** How many of the six have a number at all, and how many of those pass. */
export function kpiTally(kpis: readonly Kpi[]): { measured: number; passed: number } {
  const measured = kpis.filter(kpi => kpi.value !== null)
  return { measured: measured.length, passed: measured.filter(kpi => kpi.pass).length }
}

/** The retrieval proxy hit rate at each threshold, lowest threshold first. */
export function proxyHitRates(metrics: Metrics | undefined) {
  return numberMap(metrics, 'retrieval.root_cause_hit_rate')
    .sort((a, b) => Number(a.key) - Number(b.key))
}
