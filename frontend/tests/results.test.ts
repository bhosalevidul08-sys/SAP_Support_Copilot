import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { kpiTally, proxyHitRates, resolveKpis } from '../src/results/kpis.ts'
import { accuracyMap, confusion, newestRun, num, percent } from '../src/results/metrics.ts'
import { stageRows } from '../src/results/stageRows.ts'
import { chatbotQuestions } from '../src/results/chatbotQuestions.ts'
import { bandOf, rampLevels } from '../src/results/ramp.ts'

/** The real file the dashboard reads, so these are the shipped numbers. */
const metrics = JSON.parse(readFileSync(
  new URL('../../backend/eval/results/metrics.json', import.meta.url), 'utf-8'),
) as Record<string, unknown>

/**
 * Walk a dotted path through the raw JSON, independently of the helpers under test.
 * Expected values are read from metrics.json through this rather than typed in, so
 * the tests check the reading logic and survive every re-run of the evaluations.
 */
function raw(path: string): unknown {
  return path.split('.').reduce<unknown>((node, key) =>
    node !== null && typeof node === 'object'
      ? (node as Record<string, unknown>)[key] : undefined, metrics)
}
const rawNumber = (path: string): number | null => {
  const value = raw(path)
  return typeof value === 'number' ? value : null
}
/** The canonical `metrics.kpis` entry for one KPI, as import_grades wrote it. */
const canonicalKpi = (id: string): Record<string, unknown> | undefined =>
  (raw('kpis') as Record<string, unknown>[] | undefined)?.find(entry => entry.id === id)

const SME_PATHS = ['retrieval.sme_hit_rate', 'resolution.useful_rate',
  'kb.accept_rate', 'chatbot.sme_correct_rate']

test('a missing section reads as null, never as zero', () => {
  // Whatever the file holds, a value is read as exactly that value or as null.
  for (const path of SME_PATHS) assert.equal(num(metrics, path), rawNumber(path), path)
  // Sections that do not exist read as null, never as zero.
  for (const path of SME_PATHS) assert.equal(num({}, path), null, path)
  assert.equal(num(undefined, 'anything.at.all'), null)
  assert.equal(num(metrics, 'routing'), null, 'an object is not a number')
  assert.equal(percent(null), '—')
})

test('the six KPIs resolve to what metrics.json records, gated by graded rows', () => {
  const kpis = resolveKpis(metrics)
  assert.equal(kpis.length, 6)
  const [kpi1, kpi2] = kpis
  // The two routing KPIs: the canonical value, which eval_routing also records.
  assert.equal(kpi1.value, canonicalKpi('kpi1')?.value)
  assert.equal(kpi1.value, rawNumber('routing.module.overall.accuracy'))
  assert.equal(kpi1.target, 0.85)
  assert.equal(kpi1.pass, (kpi1.value ?? 0) >= 0.85)
  assert.equal(kpi1.n, rawNumber('routing.module.overall.n'))
  assert.equal(kpi2.value, canonicalKpi('kpi2')?.value)
  assert.equal(kpi2.value, rawNumber('routing.cascade.team.model.accuracy'))
  assert.equal(kpi2.pass, canonicalKpi('kpi2')?.pass)
  assert.equal(kpi2.n, rawNumber('routing.cascade.team.model.n'))
  // An SME KPI has a figure only when its sheet carries graded rows; otherwise it
  // carries a command instead of a figure.
  const sheet: Record<string, string> = {
    kpi3: 'retrieval', kpi4: 'resolution', kpi5: 'kb', kpi6: 'chatbot' }
  for (const kpi of kpis.slice(2)) {
    const graded = rawNumber(`grade_import.sheets.${sheet[kpi.id]}.n_graded`) ?? 0
    if (graded === 0) {
      assert.equal(kpi.value, null, kpi.id)
      assert.equal(kpi.pass, null, kpi.id)
      assert.ok(kpi.command.includes('python -m eval.'), kpi.id)
    } else {
      assert.equal(kpi.value, canonicalKpi(kpi.id)?.value, kpi.id)
      assert.equal(kpi.pass, canonicalKpi(kpi.id)?.pass ?? null, kpi.id)
    }
  }
  const measured = kpis.filter(kpi => kpi.value !== null)
  assert.deepEqual(kpiTally(kpis), {
    measured: measured.length, passed: measured.filter(kpi => kpi.pass).length })
})

test('a superseded SME result stays on the tile while the KPI awaits new grades', () => {
  const fixture = {
    kpis: [{ id: 'kpi5', value: null, pass: null, n: 0,
      superseded: { file: 'kb_drafts_20.csv', value: 0.65, pass: false, n: 20 } }],
    grade_import: { sheets: { kb: { n_graded: 0 } } },
  }
  const kpi5 = resolveKpis(fixture).find(kpi => kpi.id === 'kpi5')
  assert.equal(kpi5?.value, null, 'superseded grades are not the current figure')
  assert.equal(kpi5?.pass, null)
  assert.deepEqual(kpi5?.superseded, { value: 0.65, pass: false, file: 'kb_drafts_20.csv' })
})

test('a canonical metrics.kpis entry wins once the sheet has been graded', () => {
  const graded = {
    ...metrics,
    kpis: [{ id: 'kpi3', value: 0.74, pass: true, n: 50 }],
    grade_import: { sheets: { retrieval: { n_graded: 50 } } },
  }
  const kpi3 = resolveKpis(graded).find(kpi => kpi.id === 'kpi3')
  assert.equal(kpi3?.value, 0.74)
  assert.equal(kpi3?.pass, true)
  assert.equal(kpi3?.n, 50)
})

test('an ungraded SME KPI stays null however metrics.kpis is filled in', () => {
  // The defect T8 found on screen: import_grades wrote the literal
  // keyword-overlap rate into kpi6 while chatbot.sme_correct_rate was null and
  // no row of chatbot_33.csv carried a judgement, so the dashboard printed
  // "40.0% MISSED, from chatbot.sme_correct_rate" for a figure nobody graded.
  const ungraded = {
    ...metrics,
    kpis: [{ id: 'kpi6', value: 0.4, pass: false, n: 30 }],
    grade_import: { sheets: { chatbot: { n_graded: 0 } } },
  }
  const kpi6 = resolveKpis(ungraded).find(kpi => kpi.id === 'kpi6')
  assert.equal(kpi6?.value, null, 'a proxy is not an SME grade')
  assert.equal(kpi6?.pass, null, 'nothing was judged, so nothing was missed')
  assert.equal(kpi6?.n, null)
  // And the sheet going missing entirely reads the same way as zero graded.
  const absent = { ...metrics, grade_import: undefined,
    kpis: [{ id: 'kpi6', value: 0.4, pass: false, n: 30 }] }
  assert.equal(resolveKpis(absent).find(kpi => kpi.id === 'kpi6')?.value, null)
})

test('KPI2 must clear its target AND the majority baseline', () => {
  const build = (accuracy: number, majority: number) => {
    const routing = metrics.routing as Record<string, unknown>
    const cascade = routing.cascade as Record<string, unknown>
    const team = cascade.team as Record<string, unknown>
    return {
      ...metrics,
      kpis: undefined,
      routing: {
        ...routing,
        kpi: { kpi2_exact_team_accuracy_150: { value: accuracy } },
        cascade: {
          ...cascade,
          team: { ...team, baselines: { majority: { accuracy: majority } } },
        },
      },
    }
  }
  const above = resolveKpis(build(0.7, 0.06)).find(kpi => kpi.id === 'kpi2')
  assert.equal(above?.pass, true)
  const belowBaseline = resolveKpis(build(0.7, 0.8)).find(kpi => kpi.id === 'kpi2')
  assert.equal(belowBaseline?.pass, false, 'beats the target but not the baseline')
})

test('the four cascade stages read with their baselines and their targets', () => {
  const rows = stageRows(metrics)
  assert.deepEqual(rows.map(row => row.stage),
    ['Module', 'Destination', 'Tier', 'Exact team'])
  assert.equal(rows[0].model, rawNumber('routing.module.overall.accuracy'))
  assert.equal(rows[0].target, 0.85)
  assert.equal(rows[0].majority, rawNumber('routing.module.baselines.majority.accuracy'))
  for (const [index, stage] of [[1, 'destination'], [2, 'tier']] as const) {
    assert.equal(rows[index].model, rawNumber(`routing.cascade.${stage}.model.accuracy`))
    assert.equal(rows[index].tfidf,
      rawNumber(`routing.cascade.${stage}.baselines.tfidf_lr.accuracy`))
  }
  assert.equal(rows[3].model, rawNumber('routing.cascade.team.model.accuracy'))
  assert.equal(rows[3].target, 0.6)
  assert.equal(rows[3].tfidf,
    rawNumber('routing.cascade.team.baselines.tfidf_lr_cascade.accuracy'),
    'the team stage uses the cascade baseline')
  assert.deepEqual(stageRows({}), [])
})

test('per-module accuracy and the 15x15 matrix read in full', () => {
  const modules = accuracyMap(metrics, 'routing.module.per_module')
  assert.equal(modules.length, 15)
  assert.equal(modules.reduce((sum, row) => sum + row.n, 0), 195)
  const grid = confusion(metrics, 'routing.module.confusion_matrix')
  assert.equal(grid?.labels.length, 15)
  assert.equal(grid?.matrix.length, 15)
  assert.ok(grid?.matrix.every(row => row.length === 15))
  assert.equal(grid?.matrix.flat().reduce((sum, cell) => sum + cell, 0), 195)
  assert.equal(confusion(metrics, 'routing.module.nope'), null)
  assert.equal(confusion({ a: { labels: ['x'], matrix: [[1], [2]] } }, 'a'), null,
    'a matrix that is not square for its labels is rejected')
})

test('the chatbot table is empty until eval_chatbot has run', () => {
  assert.deepEqual(chatbotQuestions({}), [])
  assert.deepEqual(chatbotQuestions({ chatbot: {} }), [])
  const run = {
    chatbot: {
      per_question: [
        { question_id: 'Q01', question_type: 'procedural', question: 'How?',
          kind: 'answer', keyword_pass: true, answer: 'Because.' },
        { nothing: 'useful' },
      ],
    },
  }
  const rows = chatbotQuestions(run)
  assert.equal(rows.length, 1, 'a row with no id is dropped, not rendered blank')
  assert.equal(rows[0].keywordPass, true)
  assert.equal(rows[0].smeGrade, null)
})

test('retrieval reads its three thresholds in order, and the newest run', () => {
  assert.deepEqual(proxyHitRates(metrics).map(rate => rate.key), ['0.5', '0.6', '0.7'])
  assert.deepEqual(proxyHitRates(metrics).map(rate => rate.value),
    [0.5467, 0.2533, 0.0867])
  // The newest `generated_at` across every section, whenever the evals last ran.
  const stamps = Object.values(metrics)
    .map(section => (section as { generated_at?: unknown } | null)?.generated_at)
    .filter((stamp): stamp is string => typeof stamp === 'string')
  assert.ok(stamps.length > 0, 'at least one section is stamped')
  assert.equal(newestRun(metrics), stamps.slice().sort().at(-1))
  assert.equal(newestRun({}), null)
})

test('the heatmap ramp advertises only the bands the data actually uses', () => {
  const grid = confusion(metrics, 'routing.module.confusion_matrix')
  // The legend's bands are the distinct off-diagonal counts the shipped matrix
  // actually holds (at most three), so it never shows a shade no cell carries.
  const matrix = raw('routing.module.confusion_matrix.matrix') as number[][]
  const present = [...new Set(matrix.flatMap((row, y) =>
    row.filter((count, x) => x !== y && count > 0)))].sort((a, b) => a - b)
  const levels = rampLevels(grid?.matrix ?? [])
  assert.ok(levels.length <= 3)
  assert.ok(levels.every(level => present.includes(level)))
  assert.equal(levels[0], present[0])
  assert.equal(levels.at(-1), present.at(-1))
  if (present.length <= 3) assert.deepEqual(levels, present)
  assert.equal(bandOf(1, [1, 2]), 0)
  assert.equal(bandOf(2, [1, 2]), 1)
  // The diagonal never enters the ramp, however large it is.
  assert.deepEqual(rampLevels([[99, 0], [0, 99]]), [])
  // More distinct counts than bands: keep the extremes, split the middle.
  assert.deepEqual(rampLevels([[0, 1, 2, 3], [4, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]),
    [1, 3, 4])
  assert.equal(bandOf(9, [1, 3, 4]), 2, 'a count above every level lands in the last band')
})

test('the KPI baselines resolve, so 40% is readable as a lift not a failure', () => {
  const kpis = resolveKpis(metrics)
  const [kpi1, kpi2] = kpis
  assert.equal(kpi1.baseline, 0.0615)
  assert.equal(kpi2.baseline, 0.06)
  // The four SME KPIs have no baseline recorded anywhere, and claim none.
  for (const kpi of kpis.slice(2)) assert.equal(kpi.baseline, null, kpi.id)
})
