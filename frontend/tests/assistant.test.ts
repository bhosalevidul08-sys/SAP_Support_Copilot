import assert from 'node:assert/strict'
import { test } from 'node:test'
import { buildStarters, starterQuestion } from '../src/assistant/starters.ts'
import { groupCitedSteps } from '../src/assistant/citedGroups.ts'

const MODULES = ['ABAP', 'BASIS', 'BW', 'CS', 'FICO', 'HCM', 'IDM', 'MM',
  'PLM', 'PP', 'PS', 'QM', 'SD', 'UAM', 'WM']

/** The real catalog's shape: 15 modules of 6 procedures each. */
const catalog = MODULES.flatMap(module => [1, 2, 3, 4, 5, 6].map(n => ({
  sop_id: `SOP-${module}-0${n}`,
  module,
  title: `${module} procedure ${n} (TX0${n})`,
})))

test('a starter question drops the transaction parenthetical and stays long enough', () => {
  assert.equal(
    starterQuestion('Opening & Closing GL Posting Periods (OB52)'),
    'What are the steps for Opening & Closing GL Posting Periods, '
    + 'and what approvals does it need?',
  )
  // The server asks for detail when a question is under eight words, so every
  // frame must clear that on its own or a starter would land in clarify.
  for (const frame of [0, 1, 2]) {
    assert.ok(starterQuestion('X', frame).split(' ').length >= 8, `frame ${frame}`)
  }
  // A title that is only a parenthetical keeps its text rather than vanishing.
  assert.ok(starterQuestion('(OB52)').includes('(OB52)'))
})

test('six starters favour the modules a business user actually asks about', () => {
  const starters = buildStarters(catalog)
  assert.equal(starters.length, 6)
  assert.equal(new Set(starters.map(item => item.module)).size, 6)
  assert.equal(new Set(starters.map(item => item.sopId)).size, 6)
  // PRODUCT.md's example reader asks about a blocked delivery, so SD, MM and
  // FICO come first rather than ABAP dumps and IDM codes.
  assert.deepEqual(starters.map(item => item.module),
    ['SD', 'MM', 'FICO', 'HCM', 'PP', 'QM'])
  // The procedure number advances, so they are not six copies of "-01".
  assert.deepEqual(starters.map(item => item.sopId.slice(-2)),
    ['01', '02', '03', '04', '05', '06'])
  // Three frames rotate, so the six do not share eleven words.
  assert.equal(new Set(starters.map(item =>
    item.question.slice(0, 12))).size, 3)
})

test('starters fall back to the rest of the catalog when the preferred list runs out', () => {
  const niche = catalog.filter(sop => ['ABAP', 'BW'].includes(sop.module))
  const starters = buildStarters(niche)
  assert.deepEqual(starters.map(item => item.module), ['BW', 'ABAP'])
})

test('starters degrade without throwing on a short or empty catalog', () => {
  assert.deepEqual(buildStarters([]), [])
  assert.equal(buildStarters(catalog.slice(0, 6)).length, 1)
  assert.equal(buildStarters(catalog, 0).length, 0)
  assert.equal(buildStarters(catalog, 1).length, 1)
})

test('cited steps group by procedure, newest first, with repeats collapsed', () => {
  const titles = new Map([['SOP-MM-01', 'Purchase Requisition Release Strategy']])
  const groups = groupCitedSteps([
    { sop_id: 'SOP-MM-01', n: 3, text: 'c', tx: 'ME53N' },
    { sop_id: 'SOP-FICO-01', n: 2, text: 'b', tx: 'OB52' },
    { sop_id: 'SOP-MM-01', n: 1, text: 'a', tx: 'ME53N' },
    { sop_id: 'SOP-MM-01', n: 3, text: 'c', tx: 'ME53N' },
  ], titles)
  assert.deepEqual(groups.map(group => group.sopId), ['SOP-FICO-01', 'SOP-MM-01'])
  assert.deepEqual(groups[1].steps.map(step => step.n), [1, 3])
  assert.equal(groups[1].title, 'Purchase Requisition Release Strategy')
  // A procedure with no title in the catalog map is named by its id downstream.
  assert.equal(groups[0].title, '')
})
