import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { asResolveContext, asResolveFinal } from '../api/events'
import { useResolveStream } from '../api/hooks'
import { useHeaderSubject } from '../components/headerSubject'
import { Field } from '../components/Field'
import { SourceDrawer } from '../components/SourceDrawer'
import { useSourceDrawer } from '../components/useSourceDrawer'
import { ActionRail } from '../triage/ActionRail'
import { CarbonStack, CarbonStackSkeleton } from '../triage/CarbonStack'
import { CausesPanel } from '../triage/CausesPanel'
import { MessageCard, NoMessageCard } from '../triage/MessageCard'
import { ResolutionPanel } from '../triage/ResolutionPanel'
import { SimilarTable } from '../triage/SimilarTable'
import { TriageIntro } from '../triage/TriageIntro'
import { SkeletonLines } from '../components/Skeleton'

/** Navigation state the explorer uses to pre-fill this screen. */
type Prefill = { text?: string; incidentId?: string }

/**
 * The triage workspace. The deterministic half -- routing, message, causes,
 * neighbours -- arrives in the stream's first event and stays on screen
 * whatever the model does next.
 */
export default function Triage() {
  const navigate = useNavigate()
  const prefill = (useLocation().state ?? null) as Prefill | null
  const [text, setText] = useState(prefill?.text ?? '')
  const [incidentId, setIncidentId] = useState<string | null>(prefill?.incidentId ?? null)
  const [cause, setCause] = useState<string | null>(null)
  const area = useRef<HTMLTextAreaElement | null>(null)
  const setSubject = useHeaderSubject()

  const stream = useResolveStream()
  const context = asResolveContext(stream.context)
  const final = asResolveFinal(stream.final)
  const drawer = useSourceDrawer()

  // The text these results were produced from. Everything on screen describes
  // that text, not whatever is in the box now -- and naming the wrong team is
  // the most expensive mistake this screen can make, so a divergence is said
  // out loud rather than left to look current.
  const [ranText, setRanText] = useState<string | null>(null)

  const run = useCallback(() => {
    const value = text.trim()
    if (!value) { area.current?.focus(); return }
    setCause(null)
    setRanText(value)
    void stream.start({ text: value, train_only: false })
  }, [text, stream])

  const stale = ranText !== null && ranText !== text.trim()

  // The header strip names the record in hand, as the direction contract asks.
  useEffect(() => {
    setSubject(incidentId ? { id: incidentId, note: 'test split' } : null)
    return () => setSubject(null)
  }, [incidentId, setSubject])

  // Ctrl+Enter runs from anywhere on the screen, not only from the textarea.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
        event.preventDefault()
        run()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [run])

  const highlighted = useMemo(() => {
    if (!cause || !context) return null
    const match = context.causes.find(item => item.label === cause)
    return match ? new Set(match.evidence_ids) : null
  }, [cause, context])

  const waiting = stream.status === 'streaming' && !context
  const started = stream.status !== 'idle'

  return (
    <div className="pre-printed flex h-full min-h-0 flex-col gap-[11px] overflow-y-auto
      px-[16px] py-[13px]">
      <div className="flex flex-none gap-[11px]">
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
            className="h-[96px] w-full resize-y bg-transparent text-[13.5px]
              leading-[1.5] text-ink outline-none placeholder:text-ink-2"
          />
        </Field>
        <ActionRail
          status={stream.status}
          canRun={text.trim().length > 0}
          stale={stale}
          incidentId={incidentId}
          final={final}
          onRun={run}
          onCancel={stream.abort}
          onPick={picked => {
            setText(picked.text)
            setIncidentId(picked.id)
            stream.reset()
            setCause(null)
          }}
          onDraftKb={() => {
            if (incidentId) navigate('/knowledge', { state: { draftIncidentId: incidentId } })
          }}
        />
      </div>

      {!started ? (
        <TriageIntro onUse={example => { setText(example.text); setIncidentId(example.id) }} />
      ) : (
        <>
          {stale ? (
            <p role="status" className="unsigned flex-none px-[9px] py-[6px] text-[12.5px]">
              The ticket text has changed. Everything below the handstamp rule describes
              the previous text.
              Press <kbd>Ctrl</kbd>+<kbd>Enter</kbd>
              {' '}to re-run.
            </p>
          ) : null}
          <div className={`flex flex-none items-start gap-[11px]
            border-l-2 pl-[9px] ${stale ? 'border-l-stamp' : 'border-l-transparent'}`}>
            <div className="flex min-w-0 flex-1 flex-col">
              {context ? <CarbonStack triage={context.triage} /> : <CarbonStackSkeleton />}
              {context ? (
                <p className="pt-[7px] text-[11px] leading-[1.6] text-ink-2">
                  Deterministic stages took {context.context_seconds.toFixed(1)} s ·{' '}
                  {context.module_filter
                    ? `retrieval restricted to ${context.module_filter}`
                    : 'all 15 modules searched (stage-1 confidence below 50%)'} ·{' '}
                  {context.sops.length} procedure
                  {context.sops.length === 1 ? '' : 's'} in the prompt ·{' '}
                  {context.train_only ? 'train split only' : 'all 1,800 incidents searched'}
                </p>
              ) : null}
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

          <div className={`flex min-h-0 flex-1 items-stretch gap-[11px] pb-[2px]
            border-l-2 pl-[9px] ${stale ? 'border-l-stamp' : 'border-l-transparent'}`}>
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-[11px]">
              {context ? (
                <CausesPanel causes={context.causes} selected={cause} onSelect={setCause} />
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

          {waiting ? (
            <p role="status" className="sr-only">Routing and retrieving.</p>
          ) : null}
        </>
      )}

      <SourceDrawer target={drawer.target} onClose={drawer.close} />
    </div>
  )
}
