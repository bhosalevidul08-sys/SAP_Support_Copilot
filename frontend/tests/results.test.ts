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

test('a missing section reads as null, never as zero', () => {
  assert.equal(num(metrics, 'retrieval.sme_hit_rate'), null)
  assert.equal(num(metrics, 'resolution.useful_rate'), null)
  assert.equal(num(metrics, 'kb.accept_rate'), null)
  assert.equal(num(metrics, 'chatbot.sme_correct_rate'), null)
  assert.equal(num(undefined, 'anything.at.all'), null)
  assert.equal(num(metrics, 'routing'), null, 'an object is not a number')
  assert.equal(percent(null), '—')
})

test('the two routing KPIs resolve, and report their targets as missed', () => {
  const kpis = resolveKpis(metrics)
  assert.equal(kpis.length, 6)
  const [kpi1, kpi2] = kpis
  assert.equal(kpi1.value, 0.8103)
  assert.equal(kpi1.target, 0.85)
  assert.equal(kpi1.pass, false)
  assert.equal(kpi1.n, 195)
  assert.equal(kpi2.value, 0.4)
  assert.equal(kpi2.pass, false)
  assert.equal(kpi2.n, 150)
  // The four waiting on a grader carry a command instead of a figure.
  for (const kpi of kpis.slice(2)) {
    assert.equal(kpi.value, null, kpi.id)
    assert.equal(kpi.pass, null, kpi.id)
    assert.ok(kpi.command.includes('python -m eval.'), kpi.id)
  }
  assert.deepEqual(kpiTally(kpis), { measured: 2, passed: 0 })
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
  const absent = { ...metrics, kpis: [{ id: 'kpi6', value: 0.4, pass: false, n: 30 }] }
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
  assert.equal(rows[0].model, 0.8103)
  assert.equal(rows[0].target, 0.85)
  assert.equal(rows[0].majority, 0.0615)
  assert.equal(rows[3].model, 0.4)
  assert.equal(rows[3].target, 0.6)
  assert.equal(rows[3].tfidf, 0.4067, 'the team stage uses the cascade baseline')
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
  // The largest off-diagonal count in this corpus is 2, so a three-swatch
  // legend would show a shade no cell on screen carries.
  assert.deepEqual(rampLevels(grid?.matrix ?? []), [1, 2])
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
