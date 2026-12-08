import { readPreference, savePreference } from '../lib/preferences'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { ChevronLeft, ChevronRight, X } from 'lucide-react'
import type { GetQuery } from '../api/client'
import { useIncident, useIncidents } from '../api/hooks'
import { useHeaderSubject } from '../components/headerSubject'
import { Button } from '../components/Button'
import { EmptyState } from '../components/EmptyState'
import { IncidentRecord } from '../components/IncidentRecord'
import { SkeletonLines } from '../components/Skeleton'
import { FilterBar } from '../incidents/FilterBar'
import { EMPTY_FILTERS } from '../incidents/filters'
import type { Filters } from '../incidents/filters'
import { IncidentsTable } from '../incidents/IncidentsTable'
import { useDebounced } from '../lib/useDebounced'
type Sort = NonNullable<GetQuery<'/api/incidents'>['sort']>
const PAGE_SIZE = 50
/** The whole corpus, filterable and sortable, with a detail panel beside it. */
export default function Incidents() {
  const navigate = useNavigate()
  // A screen can send one incident here to be opened -- a gap cluster's sample,
  // for instance. The id is searched for as well as selected, so the row behind
  // the detail panel is the one being read rather than page 1 of 36.
  const location = useLocation()
  const incoming = (location.state as { incidentId?: string } | null)?.incidentId
  const [filters, setFilters] = useState<Filters>(
    () => incoming ? { ...EMPTY_FILTERS, q: incoming } : readPreference("incident-filters", EMPTY_FILTERS))
  const [page, setPage] = useState(1)
  const [sort, setSort] = useState<Sort | null>(null)
  const [order, setOrder] = useState<'asc' | 'desc'>('asc')
  const [selected, setSelected] = useState<string | null>(incoming ?? null)
  const setSubject = useHeaderSubject()
  useEffect(() => {
    if (!incoming) return
    setFilters({ ...EMPTY_FILTERS, q: incoming })
    setSelected(incoming)
    setPage(1)
  }, [incoming, location.key])
  const q = useDebounced(filters.q, 300)
  const query = useMemo(() => ({
    q: q || undefined,
    module: filters.module || undefined,
    support_team: filters.support_team || undefined,
    source: filters.source || undefined,
    split: filters.split || undefined,
    sort: sort ?? undefined,
    order: sort ? order : undefined,
    page,
    page_size: PAGE_SIZE,
  }), [q, filters.module, filters.support_team, filters.source, filters.split,
    sort, order, page])
  const list = useIncidents(query)
  const detail = useIncident(selected ?? undefined)
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1
  // The detail aside reads as a drawer, so it answers to Escape like one and
  // hands focus back to the row button that opened it.
  const opener = useRef<HTMLElement | null>(null)
  const select = useCallback((id: string) => {
    opener.current = document.activeElement as HTMLElement | null
    setSelected(id)
  }, [])
  const closeDetail = useCallback(() => {
    setSelected(null)
    const from = opener.current
    opener.current = null
    if (from?.isConnected) requestAnimationFrame(() => from.focus())
  }, [])
  useEffect(() => {
    if (!selected) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') closeDetail()
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [selected, closeDetail])
  useEffect(() => {
    setSubject(selected ? { id: selected } : null)
    return () => setSubject(null)
  }, [selected, setSubject])
  const changeFilters = (next: Filters) => { setFilters(next); savePreference("incident-filters", next); setPage(1) }
  const changeSort = (key: Sort) => {
    if (sort === key) setOrder(current => (current === 'asc' ? 'desc' : 'asc'))
    else { setSort(key); setOrder('asc') }
    setPage(1)
  }
  return (
    <div className="incidents-workspace flex h-full min-h-0">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <FilterBar
          filters={filters}
          total={list.data?.total}
          onChange={changeFilters}
          onReset={() => changeFilters(EMPTY_FILTERS)}
        />
        {list.isError ? (
          <div className="px-[16px] py-[13px]">
            <p className="unsigned max-w-[72ch] px-[9px] py-[7px] text-[13px]">
              {list.error instanceof Error ? list.error.message
                : 'The incident list could not be read.'}
              <Button className="ml-2" onClick={() => void list.refetch()}>Retry</Button>
            </p>
          </div>
        ) : list.data?.items.length === 0 ? (
          <div className="px-[16px]">
            <EmptyState
              title="No incident matches these filters"
              actions={<Button onClick={() => changeFilters(EMPTY_FILTERS)}>
                Clear all filters
              </Button>}
            >
              All 1,800 are still there — the current combination of search text and
              filters just excludes every one of them.
            </EmptyState>
          </div>
        ) : (
          <IncidentsTable
            page={list.data} search={q}
            onTriage={(id, text) => navigate("/", { state: { incidentId: id, text } })}
            onDraft={id => navigate("/knowledge", { state: { draftIncidentId: id } })}
            isFetching={list.isFetching}
            sort={sort}
            order={order}
            selected={selected}
            onSort={changeSort}
            onSelect={select}
          />
        )}
        <div className="flex flex-none items-center gap-[10px] border-t border-rule-3
          bg-sheet px-[16px] py-[7px] text-[12.5px]">
          <Button onClick={() => setPage(value => Math.max(1, value - 1))}
            disabled={page <= 1} className="flex items-center gap-[4px] px-[8px]">
            <ChevronLeft size={13} aria-hidden="true" /> Previous
          </Button>
          <span role="status">
            Page <b>{page}</b> of {pages}
            {list.data && list.data.total > 0 ? (
              <span className="text-ink-2">
                {' · rows '}
                {((page - 1) * PAGE_SIZE + 1).toLocaleString('en-GB')}–
                {Math.min(page * PAGE_SIZE, list.data.total).toLocaleString('en-GB')}
              </span>
            ) : null}
          </span>
          <Button onClick={() => setPage(value => Math.min(pages, value + 1))}
            disabled={page >= pages} className="flex items-center gap-[4px] px-[8px]">
            Next <ChevronRight size={13} aria-hidden="true" />
          </Button>
          <span className="flex-1" />
          <span className="lab">50 per page · server-side</span>
        </div>
      </div>
      {selected ? (
        <aside
          aria-label={`Incident ${selected}`}
          className="incident-detail drawer-in flex w-[480px] flex-none flex-col border-l border-rule-3 bg-sheet"
        >
          <header className="flex flex-none items-center gap-[9px] border-b
            border-rule-3 bg-ground px-[14px] py-[8px]">
            <span className="lab">Incident</span>
            <h2 className="font-mono text-[14px] font-semibold">{selected}</h2>
            <span className="flex-1" />
            <Button onClick={closeDetail} aria-label="Close detail panel (Escape)"
              className="flex items-center gap-[5px] px-[8px]">
              <X size={13} aria-hidden="true" /> Esc
            </Button>
          </header>
          <div className="flex flex-none gap-[6px] border-b border-rule px-[14px] py-[8px]">
            <Button
              variant="primary"
              onClick={() => navigate('/', {
                state: { text: detail.data?.description, incidentId: selected },
              })}
              disabled={!detail.data}
            >
              Open in Triage
            </Button>
            <Button
              onClick={() => navigate('/knowledge', { state: { draftIncidentId: selected } })}
            >
              Draft KB article
            </Button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-[14px] py-[11px]">
            {detail.isPending ? <SkeletonLines lines={8} /> : null}
            {detail.isError ? (
              <p className="unsigned px-[9px] py-[7px] text-[13px]">
                {detail.error instanceof Error ? detail.error.message
                  : 'That incident could not be read.'}
              </p>
            ) : null}
            {detail.data ? <IncidentRecord incident={detail.data} /> : null}
          </div>
        </aside>
      ) : null}
    </div>
  )
}
