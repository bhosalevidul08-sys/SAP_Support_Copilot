import { useMemo, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import { Badge } from './Badge'
import { SubjectContext } from './headerSubject'
import type { Subject } from './headerSubject'
import { HealthIndicator } from './HealthIndicator'
import { NavRail } from './NavRail'
import { ThemeToggle } from './ThemeToggle'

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
  const setter = useMemo(() => setSubject, [])

  return (
    <div className="flex h-screen min-w-[1180px] overflow-hidden">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:left-[6px]
          focus:top-[6px] focus:z-[60] focus:border focus:border-ink
          focus:bg-sheet focus:px-[10px] focus:py-[6px] focus:text-[13px]"
      >
        Skip to content
      </a>
      <NavRail />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-[52px] flex-none items-center gap-[12px]
          border-b border-rule-3 bg-sheet px-[16px]">
          <h1 className="text-[20px] font-semibold">{title}</h1>
          {subject ? (
            <p className="flex items-baseline gap-[7px] border-l border-rule-2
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
          <HealthIndicator />
          <ThemeToggle />
        </header>
        <main
          id="main-content"
          tabIndex={-1}
          className="min-h-0 flex-1 overflow-hidden outline-none"
        >
          <SubjectContext.Provider value={setter}>
            <Outlet />
          </SubjectContext.Provider>
        </main>
      </div>
    </div>
  )
}
