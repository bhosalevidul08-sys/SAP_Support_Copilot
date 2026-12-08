import type { GetResponse } from '../api/client'
import { useIncidents } from '../api/hooks'
import { Field } from '../components/Field'
import { SkeletonLines } from '../components/Skeleton'

type Brief = GetResponse<'/api/incidents'>['items'][number]

/**
 * The unfilled form: what this screen does, in the order it does it, and three
 * real test-split tickets to run it with. The examples are read from the corpus
 * rather than written here, so they cannot drift from the data.
 */
export function TriageIntro({ onUse }: {
  onUse: (example: { id: string; text: string }) => void
}) {
  const { data, isPending } = useIncidents({ split: 'test', page_size: 100, sort: 'id' })

  // One ticket from each of the first three modules in the test split.
  const examples = (data?.items ?? []).reduce<Brief[]>((picked, item) => {
    if (picked.length < 3 && !picked.some(seen => seen.module === item.module)) {
      picked.push(item)
    }
    return picked
  }, [])

  return (
    <div className="triage-band flex min-h-0 flex-1 gap-[11px]">
      <Field label="What this screen does" className="min-w-0 flex-1">
        <svg className="mb-4 text-accent" viewBox="0 0 136 32" width="136" height="32" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M30 16h23m30 0h23"/><rect x="2" y="3" width="28" height="26" rx="6"/><rect x="54" y="3" width="28" height="26" rx="6"/><rect x="106" y="3" width="28" height="26" rx="6"/></svg>
        <ol className="max-w-[72ch] text-[13px] leading-[1.7]">
          <Point n={1}>
            <b>Routing</b> runs a three-stage cascade — module, then destination, then
            L2 or L3 — and shows what each stage ranked below its winner. Deterministic:
            no model is involved.
          </Point>
          <Point n={2}>
            <b>The message, causes and neighbours</b> arrive in the same first event,
            about a second in. They stay on screen even if the local model is down.
          </Point>
          <Point n={3}>
            <b>The steps</b> are written afterwards by the local model, and every one
            cites an incident or a procedure step you can open. A step with no valid
            citation is marked, not hidden.
          </Point>
        </ol>
      </Field>

      <Field
        label="Try one of these"
        note="test split"
        className="w-[448px] flex-none"
      >
        {isPending ? <SkeletonLines lines={6} /> : null}
        <ul className="flex min-h-0 flex-col overflow-y-auto">
          {examples.map(item => (
            <li key={item.id} className="border-b border-rule last:border-b-0">
              <button
                type="button"
                onClick={() => onUse({ id: item.id, text: item.description })}
                className="block w-full px-[3px] py-[6px] text-left hover:bg-accent-soft"
              >
                <span className="flex items-baseline gap-[8px]">
                  <span className="font-mono text-[12.5px] font-semibold">{item.id}</span>
                  <span className="lab">{item.module}</span>
                  <span className="lab tracking-[0.04em]">{item.tier}</span>
                </span>
                <span className="mt-[2px] block max-w-[58ch] text-[12.5px]
                  leading-[1.5] text-ink-2">
                  {item.description.slice(0, 120)}
                  {item.description.length > 120 ? '…' : ''}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Field>
    </div>
  )
}

function Point({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="grid grid-cols-[17px_1fr] gap-x-[8px] pb-[7px]">
      <span className="font-mono text-[12.5px] font-bold text-ink-2">{n}</span>
      <span>{children}</span>
    </li>
  )
}
