import assert from 'node:assert/strict'
import test from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fetchProblem, fetchProblems, matchProblem } from '../src/api/problems'
import type { components } from '../src/api/schema'
import { ProblemsTab } from '../src/knowledge/ProblemsTab'
import { CandidateBanner } from '../src/triage/ProblemMatchBanner'

type Candidate = components['schemas']['ProblemDetail']
const sample: Candidate = {
  id: 'PRB-MM-TRN-MM-001', label: 'material purchase order approval', size: 8,
  dominant_module: 'MM', dominant_module_share: 1, priority: 0.65,
  components: { size: 0.5, effort: 0.5, coverage_gap: 1, module_spread: 1 },
  total_hours: 32, median_hours: 4, best_sop_similarity: 0.2, is_gap: true,
  best_sop: { sop_id: 'SOP-MM-01', title: 'Review purchase order approval' },
  destinations: [{ label: 'Own module team', count: 8 }],
  teams: [{ label: 'SAP MM', count: 8 }], source_mix: [{ label: 'TRN', count: 8 }],
  module_counts: [{ label: 'MM', count: 8 }],
  themes: [{ text: 'Approval configuration', count: 5, example_ids: ['TRN-MM-001'], categories: [] }],
  medoid_id: 'TRN-MM-001', representatives: ['TRN-MM-001'],
  member_sop_ids: [], members: [], draft_md: '# Problem record (draft)',
}
const list = {
  items: [sample], page: 1, page_size: 12, total: 1, modules: ['MM'],
  candidate_count: 1, largest_size: 8,
}
const noop = () => undefined

test('Problems renders list, selected detail and synthetic-data note from mocked API', async t => {
  t.mock.method(globalThis, 'fetch', async (url: string) => Response.json(
    url.startsWith('/api/problems?') ? list : sample,
  ))
  const client = new QueryClient()
  const query = { q: '', module: '', min_size: 4, sort: 'priority' as const, page: 1, page_size: 12 }
  await client.prefetchQuery({ queryKey: ['problems', query], queryFn: () => fetchProblems(query) })
  await client.prefetchQuery({ queryKey: ['problem', sample.id], queryFn: () => fetchProblem(sample.id) })
  const markup = renderToStaticMarkup(h(MemoryRouter, null,
    h(QueryClientProvider, { client }, h(ProblemsTab, {
      selected: sample.id, onSelect: noop, onOpenSource: noop, onDirtyChange: noop,
      onDraftKb: noop, guard: noop,
    })),
  ))
  assert.match(markup, /Candidates found automatically in synthetic data\. Hours are illustrative\./)
  assert.match(markup, /aria-current="true"[^>]*><span[^>]*>material purchase order approval/)
  assert.match(markup, /Priority formula/)
  assert.match(markup, /Approval configuration/)
  assert.match(markup, /Effort \(synthetic hours\)/)
  assert.match(markup, /Create problem record/)
  client.clear()
})

test('Problems filters and pagination change the API request', async t => {
  const requests: string[] = []
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    requests.push(url)
    return Response.json(list)
  })
  await fetchProblems({ page_size: 12 })
  await fetchProblems({ q: 'purchase order', module: 'MM', min_size: 7, sort: 'effort', page: 2 })
  const params = new URL(requests[1], 'http://localhost').searchParams
  assert.equal(requests[0], '/api/problems?page_size=12')
  assert.deepEqual(Object.fromEntries(params), {
    q: 'purchase order', module: 'MM', min_size: '7', sort: 'effort', page: '2',
  })
})

test('Triage only renders a banner for a match and ignores cancelled requests', async t => {
  let simulated = { best: sample as Candidate | null, matches: {} }
  const fetch = t.mock.method(globalThis, 'fetch', async (url: string, options: RequestInit) => {
    assert.equal(url, '/api/problems/match')
    assert.equal(options.body, JSON.stringify({ incident_ids: ['TRN-MM-001'] }))
    return Response.json(simulated)
  })
  const render = (match: Awaited<ReturnType<typeof matchProblem>>) =>
    renderToStaticMarkup(h(MemoryRouter, null, h(CandidateBanner, { match })))
  const markup = render(await matchProblem(['TRN-MM-001']))
  assert.match(markup, /Recurring problem candidate/)
  assert.match(markup, /8 incidents/)
  assert.match(markup, /knowledge\?tab=problems&amp;problem=PRB-MM-TRN-MM-001/)
  simulated = { best: null, matches: {} }
  assert.equal(render(await matchProblem(['TRN-MM-001'])), '')
  const request = new AbortController()
  request.abort()
  assert.equal(render(await matchProblem(['TRN-MM-001'], request.signal)), '')
  assert.equal(fetch.mock.callCount(), 3)
})
