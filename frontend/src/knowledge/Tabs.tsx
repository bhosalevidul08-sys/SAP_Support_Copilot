import { useRef } from 'react'
import type { ReactNode } from 'react'

export type TabKey = 'drafts' | 'approved' | 'gaps' | 'problems'

/**
 * The form's three ruled sections, selected by the canary copy field -- the
 * same device the nav rail uses for the active destination, so "where am I"
 * reads the same way at both scales. Arrow keys move between tabs; the count
 * beside each one is a non-colour carrier for which section holds what.
 */
export function Tabs({ active, counts, onSelect }: {
  active: TabKey
  counts: Record<TabKey, ReactNode>
  onSelect: (key: TabKey) => void
}) {
  const list = useRef<HTMLDivElement | null>(null)
  const keys: TabKey[] = ['drafts', 'approved', 'gaps', 'problems']
  const labels: Record<TabKey, string> = {
    drafts: 'Drafts', approved: 'Approved', gaps: 'Gaps', problems: 'Problems',
  }

  return (
    <div
      ref={list}
      role="tablist"
      aria-label="Knowledge base sections"
      className="flex flex-none overflow-x-auto border-b border-rule-3"
      onKeyDown={event => {
        const step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0
        if (step === 0) return
        event.preventDefault()
        const next = keys[(keys.indexOf(active) + step + keys.length) % keys.length]
        onSelect(next)
        requestAnimationFrame(() =>
          list.current?.querySelector<HTMLElement>(`#tab-${next}`)?.focus())
      }}
    >
      {keys.map(key => {
        const selected = key === active
        return (
          <button
            key={key}
            id={`tab-${key}`}
            role="tab"
            type="button"
            aria-selected={selected}
            /* Only the open panel is in the document, so only the selected tab
               names one. An unselected tab pointing at an id nothing carries is
               a dangling reference, which is worse than no reference at all. */
            aria-controls={selected
              ? (key === 'gaps' || key === 'problems' ? `panel-${key}` : 'panel-article') : undefined}
            tabIndex={selected ? 0 : -1}
            onClick={() => onSelect(key)}
            className={`flex items-baseline gap-[7px] border border-b-0 px-[13px]
              py-[6px] text-[13px] ${selected
                ? 'border-rule-3 bg-copy-2 font-semibold text-ink'
                : 'border-transparent text-ink-2 hover:bg-sheet-2 hover:text-ink'}`}
          >
            {labels[key]}
            <span className="font-mono text-[11px]">{counts[key]}</span>
          </button>
        )
      })}
    </div>
  )
}
