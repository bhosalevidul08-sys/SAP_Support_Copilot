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
export function SamplePicker({ onPick }: {
  onPick: (incident: { id: string; text: string }) => void
}) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement | null>(null)
  const trigger = useRef<HTMLButtonElement | null>(null)
  const { data, isPending, isError } = useIncidents(
    { split: 'test', page_size: 40, sort: 'id' },
  )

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
      box.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus()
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
    event.preventDefault()
    const found = box.current?.querySelectorAll<HTMLElement>('[role="menuitem"]')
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
        aria-haspopup="menu"
        onClick={() => setOpen(value => !value)}
        className="flex items-center justify-between"
      >
        Pick a sample
        <ChevronDown size={13} aria-hidden="true" />
      </Button>
      {open ? (
        <div
          role="menu"
          aria-label="Test-split tickets"
          onKeyDown={moveFocus}
          className="absolute right-0 top-[calc(100%+3px)] z-30 max-h-[340px] w-[520px]
            overflow-y-auto border border-ink bg-sheet"
        >
          <p className="lab sticky top-0 border-b border-rule bg-sheet px-[9px]
            py-[5px]">
            Test split only — never seen in training
          </p>
          {isPending ? <div className="px-[9px] py-[7px]"><SkeletonLines lines={5} /></div> : null}
          {isError ? (
            <p className="px-[9px] py-[7px] text-[13px] text-stamp">
              The incident list could not be read. Is the API running on port 8000?
            </p>
          ) : null}
          {data?.items.map((item, index) => (
            <button
              key={item.id}
              type="button"
              role="menuitem"
              /* One tab stop for the whole menu; Up/Down move between items. */
              tabIndex={index === 0 ? 0 : -1}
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
                <span className="lab">{item.module}</span>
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
