import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import type { ResolveFinal } from '../api/events'
import type { StreamStatus } from '../api/useEventStream'
import { Button } from '../components/Button'
import { SamplePicker } from './SamplePicker'

/**
 * The actions, at coordinates they keep in every state. Run becomes Cancel in
 * place rather than appearing beside it, so nothing under the pointer moves
 * when a stream opens.
 */
export function ActionRail({
  status, canRun, stale, incidentId, final, onRun, onCancel, onPick, onDraftKb,
}: {
  status: StreamStatus
  canRun: boolean
  /** The answer on screen describes older text: it must not be exported. */
  stale: boolean
  incidentId: string | null
  final: ResolveFinal | null
  onRun: () => void
  onCancel: () => void
  onPick: (picked: { id: string; text: string }) => void
  onDraftKb: () => void
}) {
  const streaming = status === 'streaming'
  const [copied, setCopied] = useState(false)

  const copy = async () => {
    if (!final) return
    const body = [
      final.summary,
      '',
      ...final.steps.map(step => {
        const sources = step.citations
          .map(c => c.type === 'SOP' ? `[SOP:${c.id}#${c.step ?? ''}]` : `[INC:${c.id}]`)
          .join(' ')
        return `${step.n}. ${step.text}${sources ? ` ${sources}` : ' [no valid citation]'}`
      }),
      '',
      `Verify: ${final.verify}`,
      '',
      `Model ${final.model}, prompt ${final.prompt_version}, `
        + `${final.stripped_count} citations stripped. Synthetic demo data.`,
    ].join('\n')
    try {
      await navigator.clipboard.writeText(body)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch { /* A denied clipboard is not worth an error dialog. */ }
  }

  return (
    <div className="flex w-[232px] flex-none flex-col gap-[6px]">
      {streaming ? (
        <Button variant="primary" full onClick={onCancel}>Cancel</Button>
      ) : (
        <Button variant={canRun ? 'primary' : 'ruled'} full onClick={onRun}
          disabled={!canRun}>
          Run triage
        </Button>
      )}
      <p className="pl-[1px] text-[11px] tracking-[0.04em] text-ink-2">
        <kbd>Ctrl</kbd> + <kbd>Enter</kbd>
        {streaming ? ' · a new run replaces this one' : ''}
      </p>
      <SamplePicker onPick={onPick} />
      <Button
        full
        disabled={!final || stale}
        onClick={() => void copy()}
        className="flex items-center justify-between"
      >
        {copied ? 'Copied' : 'Copy as text'}
        {copied
          ? <Check size={13} aria-hidden="true" />
          : <Copy size={13} aria-hidden="true" />}
      </Button>
      <Button
        full
        disabled={!incidentId || stale}
        onClick={onDraftKb}
        title={stale ? 'Re-run first: the ticket text has changed'
          : incidentId ? `Draft a KB article from ${incidentId}`
          : 'Available once the ticket comes from a known incident id'}
      >
        Draft KB article
      </Button>
    </div>
  )
}
