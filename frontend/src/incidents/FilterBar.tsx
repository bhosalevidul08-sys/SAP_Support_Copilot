import { useContext, useState } from 'react'
import { TableDensity } from '../components/tableDensity'
import { readPreference, savePreference } from '../lib/preferences'
import { Search, X } from 'lucide-react'
import { useFacets } from '../api/hooks'
import type { Filters } from './filters'

const FACET_LABELS = {
  module: 'Module', support_team: 'Team', source: 'Source', split: 'Split',
} as const

type FacetKey = keyof typeof FACET_LABELS

/**
 * Search and filters over the corpus. The option lists come from /api/facets,
 * read off the same frame the table pages, so a filter can never offer a value
 * no incident carries.
 *
 * An applied filter also appears as a removable chip: the selects say what is
 * available, the chips say what is currently narrowing the 1,800.
 */
export function FilterBar({ filters, total, onChange, onReset }: {
  filters: Filters
  total: number | undefined
  onChange: (next: Filters) => void
  onReset: () => void
}) {
  const facets = useFacets()
  const density = useContext(TableDensity)
  const [saved, setSaved] = useState(() => readPreference<Filters | null>('incident-saved-view', null))
  const applied = (Object.keys(FACET_LABELS) as FacetKey[])
    .filter(key => filters[key] !== '')

  return (
    <div className="flex flex-none flex-col gap-[7px] border-b border-rule-3
      bg-sheet px-[16px] py-[9px]">
      <div className="flex flex-wrap items-center gap-[8px]">
        <div className="flex items-center gap-[6px] border border-rule-2 bg-sheet
          px-[8px] py-[5px] focus-within:border-accent">
          <Search size={13} aria-hidden="true" className="text-ink-2" />
          <input
            type="search"
            spellCheck={false}
            value={filters.q}
            onChange={event => onChange({ ...filters, q: event.target.value })}
            placeholder="Search id, description, resolution"
            aria-label="Search incidents"
            className="w-[268px] bg-transparent text-[13px] text-ink outline-none
              placeholder:text-ink-2"
          />
        </div>

        {(Object.keys(FACET_LABELS) as FacetKey[]).map(key => (
          <label key={key} className="flex items-center gap-[6px] text-[12.5px]">
            <span className="lab">{FACET_LABELS[key]}</span>
            <select
              value={filters[key]}
              disabled={facets.isPending}
              onChange={event => onChange({ ...filters, [key]: event.target.value })}
              className="w-[152px] border border-rule-2 bg-sheet px-[6px] py-[4px]
                text-[12.5px] text-ink focus:border-accent disabled:opacity-60"
            >
              <option value="">Any</option>
              {(facets.data?.[key] ?? []).map(value => (
                <option key={value} value={value}>{value}</option>
              ))}
            </select>
          </label>
        ))}

        <button type="button" className="border border-rule-2 px-2 py-1 hover:bg-accent-soft"
          onClick={() => { savePreference('incident-saved-view', filters); setSaved(filters) }}>Save view</button>
        {saved && <button type="button" className="border border-rule-2 px-2 py-1 hover:bg-accent-soft"
          onClick={() => onChange(saved)}>Load saved view</button>}
        <button type="button" aria-pressed={density.compact} onClick={density.toggle}
          className="border border-rule-2 px-2 py-1 hover:bg-accent-soft">Compact rows</button>
        <span className="flex-1" />
        <span className="text-[12.5px] text-ink-2">
          {total === undefined ? 'Counting…' : (
            <><b className="text-ink">{total.toLocaleString('en-GB')}</b> of 1,800</>
          )}
        </span>
      </div>

      {applied.length || filters.q ? (
        <ul className="flex flex-wrap items-center gap-[5px]">
          {filters.q ? (
            <Chip label="Search" value={filters.q}
              onRemove={() => onChange({ ...filters, q: '' })} />
          ) : null}
          {applied.map(key => (
            <Chip
              key={key}
              label={FACET_LABELS[key]}
              value={filters[key]}
              onRemove={() => onChange({ ...filters, [key]: '' })}
            />
          ))}
          <li>
            <button type="button" onClick={onReset}
              className="px-[6px] py-[2px] text-[12.5px] text-accent underline
                hover:no-underline">
              Clear all
            </button>
          </li>
        </ul>
      ) : null}
    </div>
  )
}

function Chip({ label, value, onRemove }: {
  label: string
  value: string
  onRemove: () => void
}) {
  return (
    <li>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${label} filter: ${value}`}
        className="flex items-center gap-[6px] border border-l-0 border-accent
          bg-accent-soft pl-[7px] pr-[5px] py-[2px] text-[12.5px] text-accent
          hover:bg-sheet"
        style={{ borderLeft: '1px dotted var(--accent)' }}
      >
        <span className="lab text-accent">{label}</span>
        <span className="max-w-[210px] truncate text-ink">{value}</span>
        <X size={11} aria-hidden="true" />
      </button>
    </li>
  )
}
