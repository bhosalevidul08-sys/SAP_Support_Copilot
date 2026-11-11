import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'
import { useIncident, useSop } from '../api/hooks'
import { Badge } from './Badge'
import { Button } from './Button'
import { SkeletonLines } from './Skeleton'
import type { SourceTarget } from './CitationChip'
import { IncidentRecord } from './IncidentRecord'
import { SopRecord } from './SopRecord'

/**
 * The source behind a citation, as a right-side drawer: the incident in full,
 * or the procedure with all six steps and the cited one marked. Esc closes it.
 */
export function SourceDrawer({ target, onClose }: {
  target: SourceTarget | null
  onClose: () => void
}) {
  const panel = useRef<HTMLDivElement | null>(null)
  const incidentId = target?.kind === 'incident' ? target.id : undefined
  const sopId = target?.kind === 'sop' ? target.id : undefined
  const incident = useIncident(incidentId)
  const sop = useSop(sopId)

  useEffect(() => {
    if (!target) return
    panel.current?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.stopPropagation(); onClose(); return }
      // aria-modal only promises a trap; it does not build one. Without this,
      // Tab walks out of the open drawer and into the page behind it.
      if (event.key !== 'Tab' || !panel.current) return
      const focusable = panel.current.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])')
      if (focusable.length === 0) { event.preventDefault(); panel.current.focus(); return }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      const active = document.activeElement
      if (!event.shiftKey && (active === last || active === panel.current)) {
        event.preventDefault(); first.focus()
      } else if (event.shiftKey && (active === first || active === panel.current)) {
        event.preventDefault(); last.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [target, onClose])

  if (!target) return null
  const query = target.kind === 'incident' ? incident : sop
  const heading = target.kind === 'incident' ? target.id
    : `${target.id}${target.step ? ` · step ${target.step}` : ''}`

  return (
    <>
      <div
        className="scrim-in fixed inset-0 z-40"
        style={{ background: 'var(--scrim)' }}
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={`Source: ${heading}`}
        tabIndex={-1}
        className="drawer-in fixed inset-y-0 right-0 z-50 flex w-[560px] max-w-[94vw]
          flex-col border-l border-rule-3 bg-sheet outline-none"
      >
        <header className="flex flex-none items-center gap-3 border-b border-rule-3
          bg-ground px-[14px] py-[9px]">
          <span className="lab">{target.kind === 'incident' ? 'Incident' : 'Procedure'}</span>
          <h2 className="font-mono text-[15px] font-semibold">{heading}</h2>
          <Badge>Synthetic</Badge>
          <span className="flex-1" />
          <Button variant="ruled" onClick={onClose} aria-label="Close source (Escape)"
            className="flex items-center gap-[5px] px-[8px]">
            <X size={13} aria-hidden="true" /> Esc
          </Button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto px-[14px] py-[12px]">
          {query.isPending ? <SkeletonLines lines={7} /> : null}
          {query.isError ? (
            <p className="unsigned px-[9px] py-[7px] text-[13px]">
              {query.error instanceof Error ? query.error.message
                : 'That source could not be read.'}
            </p>
          ) : null}
          {target.kind === 'incident' && incident.data
            ? <IncidentRecord incident={incident.data} /> : null}
          {target.kind === 'sop' && sop.data
            ? <SopRecord sop={sop.data} citedStep={target.step} /> : null}
        </div>
      </div>
    </>
  )
}
