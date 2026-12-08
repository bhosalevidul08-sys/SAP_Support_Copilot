import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useProblem, useProblems } from '../api/problems'
import type { components } from '../api/schema'
import { Button } from '../components/Button'
import type { SourceTarget } from '../components/CitationChip'
import { ModuleTag } from '../components/ModuleTag'
import { SkeletonLines } from '../components/Skeleton'
import { readPreference, savePreference } from '../lib/preferences'
import { ProblemDetail, ProblemMeter } from './ProblemDetail'

type Sort = 'priority' | 'size' | 'effort' | 'coverage'
type Filters = { q: string; module: string; min_size: number; sort: Sort }
type Summary = components['schemas']['ProblemSummary']
const defaultFilters: Filters = { q: '', module: '', min_size: 4, sort: 'priority' }

export function ProblemsList({ items, selected, onSelect }: {
  items: Summary[]; selected: string | null; onSelect: (id: string) => void
}) {
  return <ul aria-label="Recurring-problem candidates" className="space-y-2"
    onKeyDown={event => {
      if (event.key === 'Enter' && event.target instanceof HTMLButtonElement) {
        event.preventDefault()
        event.target.click()
        return
      }
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
      const buttons = Array.from(event.currentTarget.querySelectorAll('button'))
      const current = buttons.findIndex(button => button === event.target)
      if (current < 0) return
      event.preventDefault()
      const next = current + (event.key === 'ArrowDown' ? 1 : -1)
      buttons[(next + buttons.length) % buttons.length]?.focus()
    }}>
    {items.map(item => <li key={item.id}>
      <button type="button" aria-current={selected === item.id}
        onClick={() => onSelect(item.id)}
        className="grid w-full gap-2 rounded-lg border border-rule-2 bg-sheet p-3 text-left
          hover:bg-accent-soft aria-[current=true]:border-accent aria-[current=true]:bg-accent-soft">
        <span className="font-semibold">{item.label}</span>
        <span className="flex flex-wrap items-center gap-2 text-xs"><ModuleTag module={item.dominant_module} />
          {item.size} incidents</span>
        <ProblemMeter label="Priority" value={item.priority} />
        <ProblemMeter label="SOP coverage" value={item.best_sop_similarity} />
      </button>
    </li>)}
  </ul>
}

export function ProblemsTab({ selected, onSelect, onOpenSource, onDirtyChange, onDraftKb, guard }: {
  selected: string | null
  onSelect: (id: string | null) => void
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
  onDirtyChange: (dirty: boolean) => void
  onDraftKb: (id: string) => void
  guard: (action: () => void) => void
}) {
  const navigate = useNavigate()
  const [filters, setFilters] = useState<Filters>(() => readPreference('problem-filters', defaultFilters))
  const [search, setSearch] = useState(filters.q)
  useEffect(() => {
    const timer = setTimeout(() => setSearch(filters.q), 250)
    return () => clearTimeout(timer)
  }, [filters.q])
  useEffect(() => { savePreference('problem-filters', filters) }, [filters])
  const [page, setPage] = useState(1)
  const panel = useRef<HTMLElement>(null)
  const focusRow = useRef<HTMLButtonElement | null>(null)
  useEffect(() => {
    if (!window.matchMedia('(max-width: 767px)').matches) return
    if (selected) panel.current?.querySelector<HTMLButtonElement>('[data-problem-back]')?.focus()
    else focusRow.current?.focus()
  }, [selected])
  const list = useProblems({ ...filters, q: search.trim(), page, page_size: 12 })
  const detail = useProblem(selected)
  const update = (patch: Partial<Filters>) => {
    setFilters(previous => ({ ...previous, ...patch }))
    setPage(1)
  }
  return <section ref={panel} id="panel-problems" role="tabpanel" aria-labelledby="tab-problems"
    className="min-h-0 flex-1 overflow-y-auto py-3" onKeyDown={event => {
      if (selected && event.key === 'Escape' && !event.defaultPrevented &&
          !document.querySelector('dialog[open]') && window.matchMedia('(max-width: 767px)').matches) {
        event.preventDefault()
        onSelect(null)
      }
    }}>
    <p className="mb-3 rounded-lg border border-rule-2 bg-sheet-2 px-3 py-2 text-sm text-ink-2">
      Candidates found automatically in synthetic data. Hours are illustrative.
    </p>
    <div className="mb-3 flex flex-wrap items-end gap-3 rounded-xl border border-rule-2 bg-sheet p-3">
      <label className="grid gap-1 text-sm">Search candidates
        <input type="search" maxLength={200} value={filters.q} onChange={e => update({ q: e.target.value })}
          className="rounded-lg border border-rule-2 bg-sheet p-2" />
      </label>
      <label className="grid gap-1 text-sm">Minimum size ({filters.min_size})
        <input type="range" min={4} max={Math.max(4, list.data?.largest_size ?? filters.min_size)}
          value={filters.min_size} onChange={e => update({ min_size: Number(e.target.value) })} />
      </label>
      <label className="grid gap-1 text-sm">Sort by
        <select value={filters.sort} onChange={e => update({ sort: e.target.value as Sort })}
          className="rounded-lg border border-rule-2 bg-sheet p-2">
          <option value="priority">Priority</option><option value="size">Size</option>
          <option value="effort">Synthetic effort</option><option value="coverage">Weakest SOP coverage</option>
        </select>
      </label>
      <div className="flex w-full flex-wrap gap-1" role="group" aria-label="Dominant module">
        <Button aria-pressed={!filters.module} variant={!filters.module ? 'primary' : 'ruled'}
          onClick={() => update({ module: '' })}>All modules</Button>
        {list.data?.modules.map(module => <Button key={module} aria-pressed={filters.module === module}
          variant={filters.module === module ? 'primary' : 'ruled'}
          onClick={() => update({ module })}>{module}</Button>)}
      </div>
    </div>
    <div aria-busy={list.isFetching} className="grid items-start gap-3 md:grid-cols-[minmax(15rem,1fr)_minmax(0,2fr)]">
      <div className={selected ? 'hidden md:block' : ''}>
        {list.isPending ? <div role="status" aria-label="Loading candidates"><SkeletonLines lines={5} /></div>
          : list.isError ? <p role="alert">Candidates could not be loaded. <Button onClick={() => void list.refetch()}>Retry</Button></p>
          : list.data.items.length === 0 ? <p>No recurring problems match these filters</p>
          : <>
              <ProblemsList items={list.data.items} selected={selected} onSelect={id => {
                if (document.activeElement instanceof HTMLButtonElement) focusRow.current = document.activeElement
                onSelect(id)
              }} />
              {list.data.total > list.data.page_size && <div className="mt-2 flex items-center gap-2">
                <Button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
                <span className="text-xs">Page {page} of {Math.ceil(list.data.total / list.data.page_size)}</span>
                <Button disabled={page * list.data.page_size >= list.data.total}
                  onClick={() => setPage(page + 1)}>Next</Button>
              </div>}
            </>}
      </div>
      {selected && <div className="min-w-0">
        <Button data-problem-back onClick={() => onSelect(null)} className="mb-2 md:hidden">Back to candidates</Button>
        {detail.isPending ? <div role="status" aria-label="Loading candidate"><SkeletonLines lines={5} /></div>
          : detail.isError ? <p role="alert">This candidate could not be loaded. <Button onClick={() => void detail.refetch()}>Retry</Button></p>
          : detail.data && <ProblemDetail key={selected} problem={detail.data}
            onIncident={id => guard(() => navigate('/incidents', { state: { incidentId: id } }))}
            onDraftKb={onDraftKb} onOpenSource={onOpenSource} onDirtyChange={onDirtyChange} />}
      </div>}
    </div>
  </section>
}
