import type { Ref } from 'react'
import { Button } from '../components/Button'

/**
 * The guard on an unsaved edit.
 *
 * The editor holds typed text in local state, so selecting another article or
 * switching tab used to discard it with nothing said -- the most common gesture
 * on a review screen (comparing two drafts) destroyed the work. The screen now
 * refuses to leave until someone says which they meant.
 */
export function DiscardPrompt({ title, confirmRef, onKeep, onDiscard }: {
  title?: string
  confirmRef: Ref<HTMLButtonElement>
  onKeep: () => void
  /** null when nothing is being blocked, which is the ordinary case. */
  onDiscard: (() => void) | null
}) {
  if (!onDiscard) return null
  return (
    <div role="alertdialog" aria-label="Unsaved edit"
      className="unsigned mt-[9px] flex flex-wrap items-center gap-[9px]
        px-[11px] py-[7px]">
      <p className="text-[13px]">
        That would discard the unsaved edit to <b>{title ?? 'this article'}</b>.
      </p>
      <span className="flex-1" />
      <Button variant="ruled" onClick={onKeep}>Keep editing</Button>
      <Button variant="primary" ref={confirmRef} onClick={onDiscard}>
        Discard the edit
      </Button>
    </div>
  )
}
