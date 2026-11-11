import { ArrowDown, ArrowUp } from 'lucide-react'
import type { GetQuery, GetResponse } from '../api/client'
import { Skeleton } from '../components/Skeleton'

type Page = GetResponse<'/api/incidents'>
type Sort = NonNullable<GetQuery<'/api/incidents'>['sort']>
type Order = 'asc' | 'desc'

const COLUMNS: readonly { key: Sort | null; label: string; w: string; right?: boolean }[] = [
  { key: 'id', label: 'Incident', w: '136px' },
  { key: 'module', label: 'Module', w: '66px' },
  { key: 'support_team', label: 'Team', w: '232px' },
  { key: 'tier', label: 'Tier', w: '52px' },
  { key: 'source', label: 'Source', w: '82px' },
  { key: 'split', label: 'Split', w: '80px' },
  { key: 'turnaround_hours', label: 'Hours', w: '62px', right: true },
  { key: null, label: 'Description', w: '' },
]

/**
 * The corpus, 50 rows at a time. Every column the API can sort is a sortable
 * header; Description is not, because the server sorts on the columns it
 * indexes and a prose sort would be a lie about what the page can do.
 */
export function IncidentsTable({ page, isFetching, sort, order, selected, onSort, onSelect }: {
  page: Page | undefined
  isFetching: boolean
  sort: Sort | null
  order: Order
  selected: string | null
  onSort: (key: Sort) => void
  onSelect: (id: string) => void
}) {
  return (
    <div className="min-h-0 flex-1 overflow-auto">
      <table aria-busy={isFetching}
        className="w-full min-w-[1000px] table-fixed border-collapse">
        <caption className="sr-only">
          Incidents, {page?.total ?? 0} matching, page {page?.page ?? 1}
        </caption>
        <thead>
          <tr className="sticky top-0 z-10 bg-sheet">
            {COLUMNS.map(column => (
              <th
                key={column.label}
                scope="col"
                style={column.w ? { width: column.w } : undefined}
                aria-sort={column.key && sort === column.key
                  ? (order === 'asc' ? 'ascending' : 'descending')
                  : undefined}
                className={`lab border-b-2 p-0
                  ${isFetching ? 'border-b-accent' : 'border-b-rule-3'}
                  ${column.right ? 'text-right' : 'text-left'}`}
              >
                {column.key ? (
                  <button
                    type="button"
                    onClick={() => onSort(column.key as Sort)}
                    className={`flex w-full items-center gap-[4px] px-[8px] pt-[6px]
                      pb-[5px] hover:text-ink ${column.right ? 'justify-end' : ''}`}
                  >
                    {column.label}
                    {sort === column.key ? (
                      order === 'asc'
                        ? <ArrowUp size={11} aria-hidden="true" />
                        : <ArrowDown size={11} aria-hidden="true" />
                    ) : null}
                  </button>
                ) : (
                  <span className="block px-[8px] pt-[6px] pb-[5px]">{column.label}</span>
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {page === undefined
            ? Array.from({ length: 12 }, (_, index) => (
                <tr key={index} className="border-b border-rule">
                  {COLUMNS.map(column => (
                    <td key={column.label} className="px-[8px] py-[6px]">
                      <Skeleton w="78%" h={11} />
                    </td>
                  ))}
                </tr>
              ))
            : page.items.map(row => {
                const active = selected === row.id
                return (
                  <tr
                    key={row.id}
                    onClick={() => onSelect(row.id)}
                    aria-current={active ? 'true' : undefined}
                    className={`cursor-pointer border-b border-rule
                      ${active ? 'bg-accent-soft' : 'hover:bg-sheet-2'}`}
                  >
                    <Td mono>
                      <button
                        type="button"
                        onClick={event => { event.stopPropagation(); onSelect(row.id) }}
                        className="font-semibold underline-offset-2 hover:underline"
                      >
                        {row.id}
                      </button>
                    </Td>
                    <Td>{row.module}</Td>
                    <Td title={row.support_team}>{row.support_team}</Td>
                    <Td>{row.tier}</Td>
                    <Td>{row.source}</Td>
                    <Td>{row.split}</Td>
                    <Td right bold>{row.turnaround_hours}</Td>
                    <Td title={row.description}>{row.description}</Td>
                  </tr>
                )
              })}
        </tbody>
      </table>
    </div>
  )
}

function Td({ right, bold, mono, title, children }: {
  right?: boolean
  bold?: boolean
  mono?: boolean
  title?: string
  children: React.ReactNode
}) {
  return (
    <td
      title={title}
      className={`overflow-hidden text-ellipsis whitespace-nowrap px-[8px] py-[6px]
        text-[12.5px] ${right ? 'text-right' : ''} ${bold ? 'font-bold' : ''}
        ${mono ? 'font-mono' : ''}`}
    >
      {children}
    </td>
  )
}
