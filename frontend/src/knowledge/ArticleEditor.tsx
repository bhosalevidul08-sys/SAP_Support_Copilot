import { toast } from '../components/ToastRegion'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useApproveKb, useSaveKb } from '../api/hooks'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import type { SourceTarget } from '../components/CitationChip'
import { MarkdownPanes } from './MarkdownPanes'
import { articleCitations } from './citationTags'
import { shortTime } from './articles'
import type { Article } from './articles'

/**
 * The two-up proof: the markup on the left, the printed copy on the right, in
 * one box, so a citation tag and the chip it becomes sit on the same line of
 * the page. Approval is a deliberate two-press act, and the screen says what
 * saving an approved article costs before it happens.
 */
export function ArticleEditor({ article, justApproved, onDirtyChange, onApproved,
  onReturnedToDraft, onOpenSource }: {
  article: Article
  /** True for the article the reader has just approved, held by the screen
   *  because this component remounts as the article crosses registers. */
  justApproved: boolean
  /** Reported up so the screen can refuse to leave an unsaved edit behind. */
  onDirtyChange: (dirty: boolean) => void
  /** Called with the article's id once approval succeeds, so it can be followed. */
  onApproved: (id: number) => void
  /** The same, for the reverse crossing: saving an approved article un-approves it. */
  onReturnedToDraft: (id: number) => void
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const [content, setContent] = useState(article.content_md)
  const [confirming, setConfirming] = useState(false)
  const save = useSaveKb()
  const approve = useApproveKb()
  const outcome = useRef<HTMLParagraphElement | null>(null)

  // No effect resets this state on a different article: the caller keys this
  // component by `article.id`, so a different document is a different mount.
  // Resetting here instead would also wipe the "Saved" line, because saving
  // changes `updated_at` and the refetch would re-run the reset.
  // Approval unmounts the button that was focused, so focus has to be placed
  // deliberately or it falls to <body> -- a WCAG 2.4.3 failure, and the reader
  // loses their place at the one moment the screen has something to tell them.
  useEffect(() => { if (justApproved) outcome.current?.focus() }, [justApproved])

  const dirty = content !== article.content_md
  useEffect(() => { onDirtyChange(dirty) }, [dirty, onDirtyChange])
  useEffect(() => () => { onDirtyChange(false) }, [onDirtyChange])

  const commit = useCallback(() => {
    if (content === article.content_md) return
    save.mutate({ id: article.id, content }, {
      // Saving an approved article un-approves it, so it leaves this register.
      // Follow it, rather than letting the panel empty under the reader.
      onError: () => toast('Article could not be saved', true),
      onSuccess: () => {
        toast('Article saved')
        if (article.status === 'approved') onReturnedToDraft(article.id)
      },
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mutation is stable
  }, [article.id, article.content_md, article.status, content, onReturnedToDraft])
  const citations = articleCitations(content)
  const approved = article.status === 'approved'
  const busy = save.isPending || approve.isPending
  const error = save.error ?? approve.error

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-[9px]">
      <div className="flex flex-none flex-wrap items-center gap-x-[9px] gap-y-[5px]">
        {approved
          ? <Badge tone="good">Approved {shortTime(article.approved_at)}</Badge>
          : <Badge tone="stamp">AI draft</Badge>}
        <span className="font-mono text-[12.5px]">{article.incident_id}</span>
        <span className="text-[11px] text-ink-2">
          {article.prompt_version} · {citations.length} citation
          {citations.length === 1 ? '' : 's'} · updated {shortTime(article.updated_at)}
        </span>
        <span className="flex-1" />
        {dirty ? <span className="lab text-stamp">Unsaved · Ctrl+S</span> : null}
        <Button onClick={commit} disabled={!dirty || busy}
          title="Ctrl+S, or Ctrl+Enter from the editor">
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
        <Button variant="primary" onClick={() => setConfirming(true)} disabled={approved || dirty || busy}>
          Approve
        </Button>
        {confirming && <ConfirmDialog onCancel={() => setConfirming(false)} onConfirm={() => {
          approve.mutate(article.id, {
            onSuccess: () => { onApproved(article.id); toast('Article approved') },
            onError: () => toast('Article could not be approved', true),
          })
          setConfirming(false)
        }} />}
      </div>

      {approved ? (
        <p
          ref={outcome}
          tabIndex={-1}
          role="status"
          className="flex-none border border-good bg-good-soft px-[9px] py-[5px]
            text-[12.5px] leading-[1.5] outline-offset-[-2px]"
        >
          {justApproved ? <b>Approved, and moved to the Approved register. </b> : null}
          This revision is approved. Editing and saving it returns it to draft and
          clears the approval — that is the server's rule, not a UI choice.
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="unsigned flex-none px-[9px] py-[6px] text-[13px]">
          {error instanceof Error ? error.message : 'That change could not be saved.'}
        </p>
      ) : null}
      {save.isSuccess && !dirty ? (
        <p role="status" className="flex-none px-[1px] text-[12.5px] text-ink-2">
          Saved. The article is a draft again and is waiting for approval.
        </p>
      ) : null}

      <MarkdownPanes content={content} setContent={setContent} onSave={commit}
        onOpenSource={onOpenSource} />
    </div>
  )
}
