import { ModuleTag } from '../components/ModuleTag'
import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent as ReactKeyboardEvent } from 'react'
import { ChevronDown } from 'lucide-react'
import { useIncidents } from '../api/hooks'
import { Button } from '../components/Button'
import { SkeletonLines } from '../components/Skeleton'

/**
 * Pick a ticket from the held-out test split, so a demo never routes something
 * the classifier trained on.
 */
export function SamplePicker({ onPick, autoOpen }: {
  autoOpen: boolean
  onPick: (incident: { id: string; text: string }) => void
}) {
  const [open, setOpen] = useState(autoOpen)
  const [query, setQuery] = useState('')
  const [module, setModule] = useState('')
  const box = useRef<HTMLDivElement | null>(null)
  const trigger = useRef<HTMLButtonElement | null>(null)
  const { data, isPending, isError } = useIncidents(
    { split: 'test', page_size: 40, sort: 'id' },
  )

  useEffect(() => { if (autoOpen) setOpen(true) }, [autoOpen])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { setOpen(false); trigger.current?.focus() }
    }
    const onPointerDown = (event: MouseEvent) => {
      if (!box.current?.contains(event.target as Node)) setOpen(false)
    }
    // Focus the first ticket, so the menu is usable from the keyboard at all.
    requestAnimationFrame(() => {
      box.current?.querySelector<HTMLElement>('input')?.focus()
    })
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('mousedown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('mousedown', onPointerDown)
    }
  }, [open])

  const moveFocus = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp'
      && event.key !== 'Home' && event.key !== 'End') return
    if (event.target instanceof HTMLInputElement && event.key !== 'ArrowDown') return
    event.preventDefault()
    const found = box.current?.querySelectorAll<HTMLElement>('[data-sample-item]')
    const items = found ? Array.from(found) : []
    if (items.length === 0) return
    const current = items.indexOf(document.activeElement as HTMLElement)
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? items.length - 1
      : event.key === 'ArrowDown' ? Math.min(items.length - 1, current + 1)
      : Math.max(0, current - 1)
    items[next]?.focus()
  }

  return (
    <div ref={box} className="relative">
      <Button
        ref={trigger}
        full
        aria-expanded={open}

        onClick={() => setOpen(value => !value)}
        className="flex items-center justify-between"
      >
        Pick a sample
        <ChevronDown size={13} aria-hidden="true" />
      </Button>
      {open ? (
        <div
          role="region"
          aria-label="Test-split tickets"
          onKeyDown={moveFocus}
          className="mt-2 max-h-[340px] w-full rounded-xl
            overflow-y-auto border border-ink bg-sheet"
        >
          <p className="lab sticky top-0 border-b border-rule bg-sheet px-[9px]
            py-[5px]">
            Test split only — never seen in training
          </p>
          <div className="grid gap-2 p-2">
            <input type="search" aria-label="Search sample tickets" value={query}
              onChange={event => setQuery(event.target.value)} className="w-full border border-rule-2 p-2" />
            <div className="flex flex-wrap gap-1">
              {['', ...new Set(data?.items.map(item => item.module))].map(value => (
                <button key={value} type="button" aria-pressed={module === value}
                  className="border border-rule-2 px-2 py-1 aria-pressed:bg-accent-soft"
                  onClick={() => setModule(value)}>{value || 'All modules'}</button>
              ))}
            </div>
          </div>
          {isPending ? <div className="px-[9px] py-[7px]"><SkeletonLines lines={5} /></div> : null}
          {isError ? (
            <p className="px-[9px] py-[7px] text-[13px] text-stamp">
              The incident list could not be read. Is the API running on port 8000?
            </p>
          ) : null}
          {data?.items.filter(item => (!module || item.module === module) &&
            (item.id + " " + item.description).toLowerCase().includes(query.trim().toLowerCase())).map(item => (
            <button
              key={item.id}
              type="button"

              data-sample-item
              onClick={() => {
                onPick({ id: item.id, text: item.description })
                setOpen(false)
                trigger.current?.focus()
              }}
              className="block w-full border-b border-rule px-[9px] py-[6px] text-left
                last:border-b-0 hover:bg-accent-soft"
            >
              <span className="flex items-baseline gap-[8px]">
                <span className="font-mono text-[12.5px] font-semibold">{item.id}</span>
                <ModuleTag module={item.module} />
              </span>
              <span className="mt-[2px] block truncate text-[12.5px] text-ink-2">
                {item.description.slice(0, 80)}
              </span>
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
