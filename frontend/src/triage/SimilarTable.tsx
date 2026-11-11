import { Fragment, useState } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import type { ResolveContext } from '../api/events'
import { Field } from '../components/Field'

type Similar = ResolveContext['similar'][number]

/**
 * The neighbours that were actually put in the prompt, best score first.
 *
 * Fixed cells and tabular figures throughout: this table sits beside a
 * streaming panel, and a column that re-measures itself while tokens arrive
 * costs a repeat user their place.
 */
export function SimilarTable({ similar, highlighted }: {
  similar: Similar[]
  /** Incident ids behind the selected cause, if one is selected. */
  highlighted: Set<string> | null
}) {
  const [open, setOpen] = useState<string | null>(null)
  // The demo searches all 1,800, so running a corpus ticket retrieves itself.
  // Saying so is cheaper than letting a 1.000 read as a triumph.
  const retrievedItself = similar.some(row => row.score > 0.999)

  return (
    <Field
      label="Similar incidents"
      note={highlighted
        ? `${similar.filter(row => highlighted.has(row.id)).length} of ${similar.length}`
          + ' marked ▸ as evidence for the selected cause'
        : `${similar.length} in the prompt · cosine similarity, absolute scale${
            retrievedItself ? ' · the ticket itself is in the corpus' : ''}`}
      pad={false}
      className="min-h-0"
    >
      <div className="min-h-0 flex-1 overflow-y-auto">
        <table className="w-full table-fixed border-collapse">
          <thead>
            <tr className="sticky top-0 z-10 bg-sheet">
              <Th w="44px"><span className="sr-only">Evidence and expand</span></Th>
              <Th w="60px" right>Score</Th>
              <Th w="136px">Incident</Th>
              <Th w="62px">Module</Th>
              <Th w="150px">Team</Th>
              <Th w="52px" right>Hours</Th>
              <Th>Description</Th>
            </tr>
          </thead>
          <tbody>
            {similar.map(row => {
              const expanded = open === row.id
              const marked = highlighted?.has(row.id) ?? false
              return (
                <Fragment key={row.id}>
                  <tr
                    className={`border-b border-rule
                      ${marked ? 'bg-accent-soft font-semibold' : ''}`}
                  >
                    <Td>
                      {marked ? (
                        <span className="float-left pr-[2px] text-[11px] font-bold
                          text-accent" title="Evidence for the selected cause">
                          <span aria-hidden="true">&#9656;</span>
                          <span className="sr-only">Evidence for the selected cause.</span>
                        </span>
                      ) : null}
                      <button
                        type="button"
                        aria-expanded={expanded}
                        aria-label={`${expanded ? 'Hide' : 'Show'} cause and `
                          + `resolution for ${row.id}`}
                        onClick={() => setOpen(expanded ? null : row.id)}
                        className="flex h-[19px] w-[19px] items-center justify-center
                          border border-rule-2 bg-sheet hover:border-accent"
                      >
                        {expanded
                          ? <ChevronDown size={11} aria-hidden="true" />
                          : <ChevronRight size={11} aria-hidden="true" />}
                      </button>
                    </Td>
                    <Td right bold>{row.score.toFixed(3)}</Td>
                    <Td mono>{row.id}</Td>
                    <Td>{row.module}</Td>
                    <Td title={row.support_team}>{row.support_team}</Td>
                    <Td right bold>{row.turnaround_hours}</Td>
                    <Td title={row.description}>{row.description}</Td>
                  </tr>
                  {expanded ? (
                    <tr className="border-b border-rule-3">
                      <td colSpan={7} className="bg-sheet-2 px-[10px] py-[8px]">
                        <Detail label="Likely root cause" text={row.likely_root_cause} />
                        <Detail label="Resolution" text={row.resolution} />
                        {row.root_cause_category ? (
                          <Detail label="Cause category" text={row.root_cause_category} />
                        ) : null}
                        <p className="pt-[5px] text-[11px] text-ink-2">
                          Resolutions in the prompt are truncated to 90 words, exactly as
                          the model saw them.
                        </p>
                      </td>
                    </tr>
                  ) : null}
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
    </Field>
  )
}

function Th({ w, right, children }: { w?: string; right?: boolean; children: React.ReactNode }) {
  return (
    <th
      scope="col"
      style={w ? { width: w } : undefined}
      className={`lab border-b border-rule-3 px-[7px] pt-[5px] pb-[4px]
        ${right ? 'text-right' : 'text-left'}`}
    >
      {children}
    </th>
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
      className={`overflow-hidden text-ellipsis whitespace-nowrap px-[7px] py-[5px]
        text-[12.5px] ${right ? 'text-right' : ''} ${bold ? 'font-bold' : ''}
        ${mono ? 'font-mono' : ''}`}
    >
      {children}
    </td>
  )
}

function Detail({ label, text }: { label: string; text: string }) {
  if (!text) return null
  return (
    <p className="max-w-[66ch] pb-[4px] text-[12.5px] leading-[1.6]">
      <span className="lab mr-[7px]">{label}</span>{text}
    </p>
  )
}
