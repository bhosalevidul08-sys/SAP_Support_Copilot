import { useCallback, useEffect, useId, useRef, useState } from 'react'
import { useApproveKb, useSaveKb } from '../api/hooks'
import { Badge } from '../components/Badge'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import type { SourceTarget } from '../components/CitationChip'
import { ArticleMarkdown } from './ArticleMarkdown'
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
  const sourceId = useId()
  const confirm = useRef<HTMLButtonElement | null>(null)
  const outcome = useRef<HTMLParagraphElement | null>(null)

  // No effect resets this state on a different article: the caller keys this
  // component by `article.id`, so a different document is a different mount.
  // Resetting here instead would also wipe the "Saved" line, because saving
  // changes `updated_at` and the refetch would re-run the reset.
  useEffect(() => { if (confirming) confirm.current?.focus() }, [confirming])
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
      onSuccess: () => {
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
        {/* The slot reserves the confirmation's width, so revealing it does not
            reflow the header row and nudge the editor body down. */}
        <span className="flex min-w-[262px] justify-end">
        {confirming ? (
          <span className="flex items-center gap-[5px] border
            border-accent bg-accent-soft px-[7px] py-[2px]">
            <span className="text-[12.5px]">Approve it?</span>
            <Button
              ref={confirm}
              variant="primary"
              onClick={() => {
                approve.mutate(article.id, { onSuccess: () => onApproved(article.id) })
                setConfirming(false)
              }}
              className="py-[2px]"
            >
              Yes, approve
            </Button>
            <Button variant="quiet" onClick={() => setConfirming(false)}
              className="py-[2px]">Cancel</Button>
          </span>
        ) : (
          <Button
            variant="primary"
            onClick={() => setConfirming(true)}
            disabled={approved || dirty || busy}
            title={dirty ? 'Save the edit first; approval applies to a saved revision.'
              : approved ? 'Already approved. Editing it returns it to draft.' : undefined}
          >
            Approve
          </Button>
        )}
        </span>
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

      <div className="flex min-h-0 flex-1 gap-[9px]">
        <Field
          label="Markdown"
          labelFor={sourceId}
          note={`${content.length.toLocaleString('en-GB')} characters`}
          className="min-h-0 min-w-0 flex-1 focus-within:outline focus-within:outline-2
            focus-within:outline-offset-[-1px] focus-within:outline-[var(--focus)]"
          pad={false}
        >
          <textarea
            id={sourceId}
            value={content}
            spellCheck={false}
            onChange={event => setContent(event.target.value)}
            onKeyDown={event => {
              // The product's keyboard contract is Ctrl+Enter to commit; an
              // editor also owes Ctrl+S, because that is what a hand reaches for.
              if ((event.ctrlKey || event.metaKey)
                  && (event.key === 's' || event.key === 'Enter')) {
                event.preventDefault()
                commit()
              }
            }}
            className="min-h-0 w-full flex-1 resize-none bg-transparent px-[9px]
              py-[7px] font-mono text-[12.5px] leading-[1.6] text-ink outline-none"
          />
        </Field>
        <Field
          label="Preview"
          note="citation tags as tear-off tabs"
          className="min-h-0 min-w-0 flex-1"
          pad={false}
        >
          <div className="min-h-0 flex-1 overflow-y-auto px-[9px] py-[7px]">
            <ArticleMarkdown markdown={content} onOpenSource={onOpenSource} />
          </div>
        </Field>
      </div>
    </div>
  )
}
