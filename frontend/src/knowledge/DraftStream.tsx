import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { Elapsed } from '../assistant/Elapsed'
import type { StreamStatus } from '../api/useEventStream'
import { ArticleMarkdown } from './ArticleMarkdown'

/**
 * A draft arriving from the model, in the Drafts tab where it will live.
 *
 * It renders as markdown while it streams rather than as raw text: a KB article
 * is a document, and watching its headings form is the honest preview of what
 * is being written. Citation tags stay as tags until the article is saved and
 * their ids have been checked, so a tag here is never dressed up as a chip.
 */
export function DraftStream({ incidentId, status, text, error, onCancel }: {
  incidentId: string
  status: StreamStatus
  text: string
  error: string | null
  onCancel: () => void
}) {
  const streaming = status === 'streaming'
  return (
    <Field
      label="New draft"
      note={<span className="font-mono">{incidentId}</span>}
      className="min-h-0 flex-1"
      pad={false}
    >
      <div className="flex flex-none items-center gap-[7px] border-b border-rule
        px-[9px] py-[5px]">
        <Badge tone="stamp">AI draft</Badge>
        <span className="text-[12.5px] text-ink-2">
          {streaming ? <><Elapsed /> · writing from the incident and its procedure</>
            : status === 'complete' ? 'Saved locally. It is selected in the list.'
            : status === 'aborted' ? 'Cancelled. Nothing was saved.'
            : 'Starting…'}
        </span>
        <span className="flex-1" />
        {streaming ? <Button onClick={onCancel}>Cancel</Button> : null}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-[9px] py-[7px]">
        {error ? (
          <div className="unsigned mb-[9px] px-[9px] py-[7px]">
            <p className="mb-[3px]"><Badge tone="stamp">Model unavailable</Badge></p>
            <p className="max-w-[66ch] text-[13px] leading-[1.6]">{error}</p>
            <p className="pt-[4px] text-[12.5px] text-ink-2">
              Nothing was saved. The drafts already in the list are unaffected.
            </p>
          </div>
        ) : null}
        <div aria-live="polite" aria-busy={streaming}>
          {text
            ? <ArticleMarkdown markdown={text} />
            : <p className="text-[13px] text-ink-2">Waiting for the first token…</p>}
        </div>
      </div>
    </Field>
  )
}
