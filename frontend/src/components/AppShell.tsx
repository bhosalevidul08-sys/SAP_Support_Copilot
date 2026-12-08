import { TableDensity } from './tableDensity'
import { ToastRegion } from './ToastRegion'
import { OfflineBanner } from './OfflineBanner'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Badge } from './Badge'
import { SubjectContext } from './headerSubject'
import type { Subject } from './headerSubject'
import { HealthIndicator } from './HealthIndicator'
import { NavRail } from './NavRail'
import { ThemeToggle } from './ThemeToggle'
import { ShellCommands } from './ShellCommands'
import { readPreference, savePreference } from '../lib/preferences'

const TITLES: Record<string, string> = {
  '/': 'Triage',
  '/incidents': 'Incidents',
  '/assistant': 'Assistant',
  '/knowledge': 'Knowledge',
  '/results': 'Results',
}

/**
 * The shell: the ink rail down the binding margin, a header strip carrying the
 * page title, the record in hand, and the three things that are true on every
 * screen -- the data is synthetic, this is the model, this is the theme.
 */
export function AppShell() {
  const { pathname } = useLocation()
  const title = TITLES[pathname] ?? 'Not found'
  const [subject, setSubject] = useState<Subject>(null)
  const [collapsed, setCollapsed] = useState(() => readPreference('rail', false))
  const [compact, setCompact] = useState(() => readPreference('compact', false))
  const toggleDensity = () => { savePreference("compact", !compact); setCompact(!compact) }
  const theme = useRef<HTMLSpanElement>(null)
  useEffect(() => { document.title = title + ' | SAP Support Copilot' }, [title])
  const setter = useMemo(() => setSubject, [])

  return (
    <div className="app-shell" data-density={compact ? "compact" : "comfortable"}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-[6px]
          focus:top-[6px] focus:z-[60] focus:border focus:border-ink
          focus:bg-sheet focus:px-[10px] focus:py-[6px] focus:text-[13px]"
      >
        Skip to content
      </a>
      <NavRail collapsed={collapsed} onToggle={() => { savePreference("rail", !collapsed); setCollapsed(!collapsed) }} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="app-header">
          <h1 className="text-[20px] font-semibold">{title}</h1>
          {subject ? (
            <p className="shell-detail flex items-baseline gap-[7px] border-l border-rule-2
              pl-[12px] text-[12.5px] text-ink-2">
              <span className="font-mono text-[13px] font-semibold text-ink">
                {subject.id}
              </span>
              {subject.note ? <span className="lab">{subject.note}</span> : null}
            </p>
          ) : null}
          <span className="flex-1" />
          <Badge tone="accent" title="Every ticket, SOP and score in this demo is constructed.">
            Synthetic demo data
          </Badge>
          <span className="shell-detail"><HealthIndicator /></span>
          <ShellCommands onDensity={toggleDensity} onTheme={() => theme.current?.querySelector("button")?.click()} />
          <span ref={theme}><ThemeToggle /></span>
        </header>
        <OfflineBanner />
        <ToastRegion />
        <main
          id="main-content"
          tabIndex={-1}
          className="min-h-0 flex-1 overflow-hidden outline-none"
        >
          <SubjectContext.Provider value={setter}>
            <TableDensity.Provider value={{ compact, toggle: toggleDensity }}><Outlet /></TableDensity.Provider>
          </SubjectContext.Provider>
        </main>
      </div>
    </div>
  )
}
