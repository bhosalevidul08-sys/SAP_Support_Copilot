import { NavLink, useLocation } from 'react-router-dom'
import { BarChart3, FileText, MessageSquare, Rows3, Table2 } from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

/** The five destinations, down the form's binding margin. */
const ROUTES: readonly { to: string; label: string; icon: LucideIcon }[] = [
  { to: '/', label: 'Triage', icon: Rows3 },
  { to: '/incidents', label: 'Incidents', icon: Table2 },
  { to: '/assistant', label: 'Assistant', icon: MessageSquare },
  { to: '/knowledge', label: 'Knowledge', icon: FileText },
  { to: '/results', label: 'Results', icon: BarChart3 },
]

/**
 * The published legend, per destination: only the marks that actually appear on
 * that screen. The business user named in PRODUCT.md opens the assistant and
 * nothing else, so a key published only on Triage is a key they never see.
 */
const LEGENDS: Record<string, readonly LegendItem[]> = {
  '/': [
    { swatch: 'var(--sheet)', ruled: true, text: 'Copy 1 — module' },
    { swatch: 'var(--copy-2)', text: 'Copy 2 — destination' },
    { swatch: 'var(--copy-3)', text: 'Copy 3 — tier' },
    { hatched: true, text: 'Not vouched for' },
  ],
  '/assistant': [
    { swatch: 'var(--copy-2)', text: 'Cited procedure step' },
    { tab: true, text: 'Tear off to open its source' },
    { hatched: true, text: 'Not vouched for' },
  ],
  '/knowledge': [
    { swatch: 'var(--copy-2)', text: 'The section you are in' },
    { tab: true, text: 'Tear off to open its source' },
    { edge: true, text: 'Gap: no SOP covers it' },
  ],
  '/results': [
    { swatch: 'var(--accent)', text: 'Measured value' },
    { hatched: true, text: 'Target not met' },
    { swatch: 'var(--copy-2)', text: 'Correct, on the diagonal' },
    { ramp: true, text: 'More misroutes, darker' },
  ],
}

export function NavRail() {
  const legend = LEGENDS[useLocation().pathname] ?? null
  return (
    <nav
      data-rail
      aria-label="Main"
      className="flex w-[168px] flex-none flex-col border-r border-rule-3 bg-rail
        text-rail-ink"
    >
      <div className="border-b border-rail-line px-[15px] pt-[13px] pb-[11px]">
        <b className="block text-[14px] font-semibold text-rail-ink-strong">
          SAP Support Copilot
        </b>
        <span className="mt-[3px] block text-[11px] uppercase tracking-[0.1em]">
          Local · read only
        </span>
      </div>
      <ul>
        {ROUTES.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === '/'}
              /* The active destination inverts to the canary copy field: the
                 form stamps the box it is on, rather than tinting its edge. */
              className={({ isActive }) => `flex items-center gap-[9px] border-b
                border-rail-line px-[15px] py-[9px] text-[13px] no-underline
                ${isActive
                  ? 'bg-copy-2 font-semibold text-ink'
                  : 'hover:bg-rail-line hover:text-rail-ink-strong'}`}
            >
              {({ isActive }) => (
                <>
                  <Icon size={14} strokeWidth={1.8} aria-hidden="true" />
                  {label}
                  {isActive ? <span className="sr-only">(current page)</span> : null}
                </>
              )}
            </NavLink>
          </li>
        ))}
      </ul>

      {/* The published legend, for the marks this destination actually draws. */}
      {legend ? (
      <div className="mt-auto border-t border-rail-line px-[15px] py-[11px]">
        <p className="text-[11px] font-semibold uppercase tracking-[0.1em]
          text-rail-ink-strong">Legend</p>
        <ul className="mt-[6px] flex flex-col gap-[5px] text-[11px] leading-[1.4]">
          {legend.map(item => <LegendRow key={item.text} {...item} />)}
        </ul>
      </div>
      ) : null}
    </nav>
  )
}

type LegendItem = {
  text: string
  swatch?: string
  ruled?: boolean
  hatched?: boolean
  /** A card marked by a handstamp left edge rather than a filled ground. */
  edge?: boolean
  /** The confusion matrix's sequential step, drawn at its darkest. */
  ramp?: boolean
  tab?: boolean
}

function LegendRow({ swatch, ruled, hatched, edge, ramp, tab, text }: LegendItem) {
  return (
    <li className="flex items-center gap-[7px]">
      <span
        aria-hidden="true"
        className={`h-[9px] w-[9px] flex-none ${ruled ? 'border border-rule-2' : ''}
          ${hatched ? 'border border-stamp' : ''}
          ${edge ? 'border border-rail-line border-l-2 border-l-stamp' : ''}
          ${ramp ? 'cm-3 border border-rule' : ''}
          ${tab ? 'border border-l-0 border-accent bg-accent-soft' : ''}`}
        style={{
          background: hatched
            ? 'repeating-linear-gradient(135deg, var(--stamp) 0 2px, transparent 2px 5px)'
            : edge ? 'var(--sheet)'
            : ramp ? undefined
            : tab ? 'var(--accent-soft)' : swatch,
          ...(tab ? { borderLeft: '1px dotted var(--accent)' } : {}),
        }}
      />
      {text}
    </li>
  )
}
