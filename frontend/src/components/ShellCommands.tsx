import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { problemUrl } from '../api/problems'
import { ROUTES } from './NavRail'

export function ShellCommands({ onDensity, onTheme }: { onDensity: () => void; onTheme: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [mode, setMode] = useState<'search' | 'help'>('search')
  const [query, setQuery] = useState('')
  const navigate = useNavigate()
  const open = (next: typeof mode) => {
    setQuery('')
    setMode(next)
    if (!dialog.current?.open) dialog.current?.showModal()
  }

  useEffect(() => {
    let navigationUntil = 0
    function handle(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        open('search')
        return
      }
      if (event.ctrlKey || event.metaKey || event.altKey || document.querySelector('dialog[open],[aria-modal="true"]')) return
      if (event.target instanceof HTMLElement &&
          (event.target.matches('input, textarea, select') || event.target.isContentEditable)) return
      if (event.key === '?') { event.preventDefault(); open('help'); return }
      if (event.key === '/') {
        const search = document.querySelector<HTMLElement>('main input[type="search"], main #ticket-text, main input[type="text"]')
        if (search) { event.preventDefault(); search.focus() }
      }
      if (Date.now() < navigationUntil) {
        navigationUntil = 0
        if (event.key === 'p') { event.preventDefault(); navigate(problemUrl()); return }
        const route = ROUTES.find(item => item.key === event.key)
        if (route) { event.preventDefault(); navigate(route.to); return }
      }
      if (event.key === 'g') navigationUntil = Date.now() + 1200
    }
    document.addEventListener('keydown', handle)
    return () => document.removeEventListener('keydown', handle)
  }, [navigate])

  const commands = [
    ...ROUTES.map(({ label, to, key }) => ({ label, key: 'g ' + key, run: () => navigate(to) })),
    { label: 'Go to Problems', key: 'g p', run: () => navigate(problemUrl()) },
    { label: 'Run a sample ticket', run: () => navigate('/', { state: { sample: true } }) },
    { label: 'Start a new chat', run: () => navigate('/assistant', { state: { newChat: true } }) },
    { label: 'Toggle theme', run: onTheme },
    { label: 'Toggle table density', run: onDensity },
  ].filter(item => item.label.toLowerCase().includes(query.trim().toLowerCase()))
  const incident = /^(?:TRN|SYN)-[\w-]+$/i.test(query.trim())
  if (incident) commands.push({
    label: 'Open ' + query.trim().toUpperCase(),
    run: () => navigate('/incidents', { state: { incidentId: query.trim().toUpperCase() } }),
  })
  if (/^PRB-[\w-]+$/i.test(query.trim())) commands.push({
    label: 'Open problem ' + query.trim(),
    run: () => navigate(problemUrl(query.trim())),
  })

  return <>
    <button type="button" className="shell-detail border border-rule-2 px-2 py-1" onClick={() => open('search')}>
      Commands <kbd>Ctrl K</kbd>
    </button>
    <dialog ref={dialog} className="shell-dialog" aria-labelledby="command-title">
      <div className="flex items-center justify-between">
        <h2 id="command-title" className="text-base font-semibold">{mode === 'help' ? 'Keyboard shortcuts' : 'Command palette'}</h2>
        <button type="button" onClick={() => dialog.current?.close()}>Close <kbd>Esc</kbd></button>
      </div>
      {mode === 'help' ? (
        <ul className="grid gap-2">
          {ROUTES.map(route => <li key={route.to}><kbd>g</kbd> <kbd>{route.key}</kbd> {route.label}</li>)}
          <li><kbd>g</kbd> <kbd>p</kbd> Go to Problems</li>
          <li>Enter a problem ID in the command palette to open it</li>
          <li><kbd>/</kbd> Focus search or ticket input</li>
          <li><kbd>Ctrl</kbd> <kbd>Enter</kbd> Run triage</li>
          <li><kbd>Ctrl</kbd> <kbd>K</kbd> Open commands</li>
        </ul>
      ) : (
        <form onSubmit={event => { event.preventDefault(); dialog.current?.close(); commands[0]?.run() }}>
          <input autoFocus type="search" aria-label="Search commands" placeholder="Search commands or enter an incident or problem ID"
            className="my-2 w-full border border-rule-2" value={query} onChange={event => setQuery(event.target.value)} />
          <ul>{commands.map(item => <li key={item.label}>
            <button type="button" onClick={() => { dialog.current?.close(); item.run() }}>
              {item.label}{'key' in item ? <kbd>{item.key}</kbd> : null}
            </button>
          </li>)}</ul>
          {commands.length === 0 && <p className="p-2 text-ink-2">No matching command.</p>}
        </form>
      )}
    </dialog>
  </>
}
