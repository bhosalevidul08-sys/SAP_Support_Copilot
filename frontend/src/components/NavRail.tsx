import { NavLink } from 'react-router-dom'
import { Activity, BarChart3, FileText, MessageSquare, PanelLeft, Rows3, Table2 } from 'lucide-react'

export const ROUTES = [
  { to: '/', label: 'Triage', key: 't', icon: Rows3 },
  { to: '/incidents', label: 'Incidents', key: 'i', icon: Table2 },
  { to: '/assistant', label: 'Assistant', key: 'a', icon: MessageSquare },
  { to: '/knowledge', label: 'Knowledge', key: 'k', icon: FileText },
  { to: '/results', label: 'Results', key: 'r', icon: BarChart3 },
] as const

export function NavRail({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  return (
    <nav className="app-rail flex flex-col gap-2" data-collapsed={collapsed} aria-label="Main">
      <div className="flex min-h-12 items-center gap-2 px-2 font-semibold">
        <Activity size={20} className="text-accent" aria-hidden />
        <span className="rail-label">SAP Support Copilot</span>
      </div>
      {ROUTES.map(({ to, label, icon: Icon }) => (
        <NavLink key={to} to={to} end={to === '/'} aria-label={label} title={label}>
          <Icon size={18} aria-hidden />
          <span className="rail-label">{label}</span>
        </NavLink>
      ))}
      <button type="button" className="mt-auto" onClick={onToggle} aria-label="Toggle navigation rail" aria-expanded={!collapsed}>
        <PanelLeft size={18} aria-hidden />
        <span className="rail-label">Collapse rail</span>
      </button>
    </nav>
  )
}
