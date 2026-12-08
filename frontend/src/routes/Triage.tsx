import { PasteAndRun } from '../triage/PasteAndRun'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { asResolveContext, asResolveFinal } from '../api/events'
import { useResolveStream } from '../api/hooks'
import { useHeaderSubject } from '../components/headerSubject'
import { Field } from '../components/Field'
import { SourceDrawer } from '../components/SourceDrawer'
import { useSourceDrawer } from '../components/useSourceDrawer'
import { ActionRail } from '../triage/ActionRail'
import { RoutingPipeline, RoutingSkeleton } from '../triage/RoutingPipeline'
import { PaneDivider } from '../triage/PaneDivider'
import { readPreference, savePreference } from '../lib/preferences'
import { CausesPanel } from '../triage/CausesPanel'
import { MessageCard, NoMessageCard } from '../triage/MessageCard'
import { ResolutionPanel } from '../triage/ResolutionPanel'
import { SimilarTable } from '../triage/SimilarTable'
import { TriageContextNotes } from '../triage/ProblemMatchBanner'
import { TriageIntro } from '../triage/TriageIntro'
import { SkeletonLines } from '../components/Skeleton'
type Prefill = { text?: string; incidentId?: string; sample?: boolean }
export default function Triage() {
  const navigate = useNavigate()
  const location = useLocation()
  const prefill = (location.state ?? null) as Prefill | null
  const [text, setText] = useState(prefill?.text ?? '')
  const [incidentId, setIncidentId] = useState<string | null>(prefill?.incidentId ?? null)
  const [width, setWidth] = useState(32)
  const [collapsed, setCollapsed] = useState(false)
  const [undo, setUndo] = useState<Prefill | null>(null)
  const [recent, setRecent] = useState(() => readPreference<Prefill[]>('recent', []))
  const [hovered, setHovered] = useState<string | null>(null)
  const [cause, setCause] = useState<string | null>(null)
  const area = useRef<HTMLTextAreaElement | null>(null)
  const runId = useRef(0)
  const setSubject = useHeaderSubject()
  const stream = useResolveStream()
  const context = asResolveContext(stream.context)
  const final = asResolveFinal(stream.final)
  const drawer = useSourceDrawer()
  const [ranText, setRanText] = useState<string | null>(null)
  const run = useCallback((input = text, id = incidentId) => {
    const value = input.trim()
    if (!value || stream.status === 'streaming') { area.current?.focus(); return }
    const next = [{ text: value, incidentId: id ?? undefined }, ...recent.filter(item => item.text !== value)].slice(0, 5)
    setRecent(next)
    savePreference('recent', next)
    setCause(null)
    setRanText(value)
    runId.current += 1
    void stream.start({ text: value, train_only: false })
  }, [text, stream, incidentId, recent])
  const [sampleRun, setSampleRun] = useState(false)
  useEffect(() => { if (prefill?.sample) { setCollapsed(false); setSampleRun(true) } }, [location.key, prefill?.sample])
  const stale = ranText !== null && ranText !== text.trim()
  useEffect(() => {
    setSubject(incidentId ? { id: incidentId, note: 'test split' } : null)
    return () => setSubject(null)
  }, [incidentId, setSubject])
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!document.querySelector('dialog[open],[aria-modal=true]') && event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        run()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [run])
  const highlighted = useMemo(() => {
    if (!(hovered ?? cause) || !context) return null
    const match = context.causes.find(item => item.label === (hovered ?? cause))
    return match ? new Set(match.evidence_ids) : null
  }, [cause, hovered, context])
  return (
    <div className="triage-workspace" data-input-collapsed={collapsed}>
      <aside className="triage-input" style={{ width: collapsed ? undefined : width + '%' }}>
        <button type="button" className="border border-rule-2 bg-sheet px-3 py-2"
          aria-expanded={!collapsed} onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? 'Show input' : 'Hide input'}
        </button>
        {!collapsed && <>
        <Field
          label="Ticket text"
          labelFor="ticket-text"
          note={`${text.length} characters`}
          className="min-w-0 flex-1 focus-within:outline focus-within:outline-2
            focus-within:outline-offset-[-1px] focus-within:outline-[var(--focus)]"
        >
          <textarea
            id="ticket-text"
            ref={area}
            value={text}
            spellCheck={false}
            onChange={event => {
              setText(event.target.value)
              setIncidentId(null)
            }}
            placeholder="Paste the ticket description. The full text routes better than a one-line summary."
            className="ticket-area w-full resize-y bg-transparent text-[14px]
              leading-[1.5] text-ink outline-none placeholder:text-ink-2"
          />
        </Field>
        <ActionRail
          status={stream.status}
          canRun={text.trim().length > 0}
          stale={stale}
          incidentId={incidentId}
          final={final}
          onRun={() => run()} sampleRun={sampleRun}
          onCancel={stream.abort}
          onPick={picked => {
            setText(picked.text)
            setIncidentId(picked.id)
            if (sampleRun) { setSampleRun(false); run(picked.text, picked.id); return }
            stream.reset()
            setCause(null)
          }}
          onDraftKb={() => {
            if (incidentId) navigate('/knowledge', { state: { draftIncidentId: incidentId } })
          }}
        />
        <div className="flex flex-wrap gap-2">
          <PasteAndRun disabled={stream.status === 'streaming'} onFallback={() => area.current?.focus()}
            onPaste={value => { setText(value); setIncidentId(null); run(value, null) }} />
          <button type="button" className="border border-rule-2 px-2 py-1" disabled={!text}
            onClick={() => { setUndo({ text, incidentId: incidentId ?? undefined }); setText(''); setIncidentId(null); area.current?.focus() }}>Clear</button>
          {undo && <button type="button" className="border border-rule-2 px-2 py-1"
            onClick={() => { setText(undo.text ?? ''); setIncidentId(undo.incidentId ?? null); setUndo(null) }}>Undo</button>}
        </div>
        {recent.length > 0 && <Field label="Recent tickets"><ul>
          {recent.map(item => <li key={item.text}><button type="button" className="block w-full truncate px-2 py-1 text-left hover:bg-accent-soft"
            onClick={() => { setText(item.text ?? ''); setIncidentId(item.incidentId ?? null) }}>
            {item.incidentId ?? item.text}
          </button></li>)}
        </ul></Field>}
        </>}
      </aside>
      {!collapsed && <PaneDivider width={width} onResize={setWidth} />}
      <div className="triage-results">
      {stream.status === 'idle' ? (
        <TriageIntro onUse={example => { setText(example.text); setIncidentId(example.id) }} />
      ) : (
        <>
          {stale ? (
            <p role="status" className="unsigned flex-none px-[9px] py-[6px] text-[12.5px]">
              These results describe the previous ticket text. Press <kbd>Ctrl</kbd>+<kbd>Enter</kbd>
              {' '}to re-run.
            </p>
          ) : null}
          <div className={`triage-band flex flex-none items-start gap-[11px]
            border-l-2 pl-[9px] ${stale ? 'border-l-stamp' : 'border-l-transparent'}`}>
            <div className="flex min-w-0 flex-1 flex-col">
              {context ? <RoutingPipeline triage={context.triage} /> : stream.status === "streaming" && <RoutingSkeleton />}
              {context && <TriageContextNotes key={runId.current} context={context} cancelled={stream.status === 'aborted'} />}
            </div>
            {context
              ? (context.message
                  ? <MessageCard message={context.message} onOpenSop={drawer.open} />
                  : <NoMessageCard />)
              : (
                <section aria-hidden="true" className="w-[272px] flex-none border
                  border-rule-2 bg-sheet-2 px-[10px] py-[8px]">
                  <SkeletonLines lines={4} />
                </section>
              )}
          </div>
          <div className={`triage-band flex min-h-0 items-stretch gap-[11px] pb-[2px]
            border-l-2 pl-[9px] ${stale ? 'border-l-stamp' : 'border-l-transparent'}`}>
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-[11px]">
              {context ? (
                <CausesPanel causes={context.causes} selected={cause} onSelect={setCause} onHover={setHovered} />
              ) : (
                <Field label="Likely causes"><SkeletonLines lines={2} /></Field>
              )}
              {context ? (
                <SimilarTable similar={context.similar} highlighted={highlighted} />
              ) : (
                <Field label="Similar incidents"><SkeletonLines lines={5} /></Field>
              )}
            </div>
            <ResolutionPanel
              status={stream.status}
              text={stream.text}
              final={final}
              error={stream.error}
              context={context}
              onOpenSource={drawer.open}
            />
          </div>
        </>
      )}
      </div>
      <SourceDrawer target={drawer.target} onClose={drawer.close} />
    </div>
  )
}
