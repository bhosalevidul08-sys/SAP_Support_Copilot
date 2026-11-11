import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useGaps, useKb, useKbDraftStream } from '../api/hooks'
import { Field } from '../components/Field'
import { useHeaderSubject } from '../components/headerSubject'
import { SourceDrawer } from '../components/SourceDrawer'
import { useSourceDrawer } from '../components/useSourceDrawer'
import { ArticleEditor } from '../knowledge/ArticleEditor'
import { ArticleList } from '../knowledge/ArticleList'
import { DiscardPrompt } from '../knowledge/DiscardPrompt'
import { DraftStream } from '../knowledge/DraftStream'
import { GapsTab } from '../knowledge/GapsTab'
import { Tabs } from '../knowledge/Tabs'
import type { TabKey } from '../knowledge/Tabs'

/**
 * The knowledge base: what the model has drafted, what a person has approved,
 * and where the procedure library has nothing at all. Three ruled sections of
 * one form rather than three screens.
 */
export default function Knowledge() {
  const incidentId = (useLocation().state as { draftIncidentId?: string } | null)
    ?.draftIncidentId
  const [tab, setTab] = useState<TabKey>('drafts')
  const [selectedDraft, setSelectedDraft] = useState<number | null>(null)
  const [selectedApproved, setSelectedApproved] = useState<number | null>(null)
  // The editor holds typed text in local state, so leaving it discards the
  // edit. The screen refuses to leave silently instead.
  const [dirty, setDirty] = useState(false)
  const [blocked, setBlocked] = useState<(() => void) | null>(null)
  const drafts = useKb('draft')
  const approved = useKb('approved')
  const gaps = useGaps()
  const drawer = useSourceDrawer()
  const discard = useRef<HTMLButtonElement | null>(null)
  const setSubject = useHeaderSubject()
  const stream = useKbDraftStream()

  // `start` is a fresh closure every render, so it is held in a ref and the
  // effect depends on the incident alone. A ref guard against re-running is
  // wrong here: StrictMode's simulated unmount aborts the first request, and a
  // guard would then refuse the restart and leave the panel streaming forever.
  // `start` already cancels any request in flight, so running twice is safe.
  const start = useRef(stream.start)
  useEffect(() => { start.current = stream.start }, [stream.start])
  useEffect(() => { if (blocked) discard.current?.focus() }, [blocked])
  // The tab defaults to Drafts, which is where a new draft belongs, so there is
  // nothing to switch: a navigation carrying an incident always remounts this
  // screen from another route.
  useEffect(() => {
    if (!incidentId) return
    void start.current({ incident_id: incidentId })
  }, [incidentId])

  // The finished draft is saved by the server and comes back in the list; select
  // it during render, so the stream hands straight over to the editor it belongs
  // in without a frame of empty panel in between.
  const saved = stream.final && typeof stream.final.article === 'object'
    && stream.final.article !== null
    ? (stream.final.article as { id?: unknown }).id : undefined
  const [handedOver, setHandedOver] = useState<number | null>(null)
  if (typeof saved === 'number' && saved !== handedOver) {
    setHandedOver(saved)
    setSelectedDraft(saved)
  }

  const streaming = Boolean(incidentId) && stream.status !== 'idle'
    && typeof saved !== 'number'

  /** Run `go`, unless there is an unsaved edit that would be thrown away. */
  const guard = useCallback((go: () => void) => {
    if (dirty) setBlocked(() => go)
    else go()
  }, [dirty])

  /**
   * Follow an article across the approve boundary.
   *
   * Approving used to make the document vanish: the draft list refetched
   * without it, the editor unmounted, and the panel fell back to "choose an
   * article" with no confirmation and keyboard focus dropped to the body. The
   * one human act the product is built around now carries the reader with it.
   */
  const [justApproved, setJustApproved] = useState<number | null>(null)
  const onApproved = useCallback((id: number) => {
    setDirty(false)
    setSelectedApproved(id)
    setJustApproved(id)
    setTab('approved')
  }, [])

  /** The reverse crossing: an edit clears the approval and sends it back. */
  const onReturnedToDraft = useCallback((id: number) => {
    setDirty(false)
    setJustApproved(null)
    setSelectedDraft(id)
    setTab('drafts')
  }, [])

  const list = tab === 'approved' ? approved : drafts
  const selectedId = tab === 'approved' ? selectedApproved : selectedDraft
  const article = useMemo(
    () => list.data?.find(item => item.id === selectedId) ?? null,
    [list.data, selectedId])

  // Gaps is a different subject entirely: the header must stop naming an
  // article the reader is no longer looking at.
  useEffect(() => {
    setSubject(article && tab !== 'gaps'
      ? { id: article.incident_id, note: 'drafted from' } : null)
    return () => setSubject(null)
  }, [article, tab, setSubject])

  const empty = !list.isPending && (list.data?.length ?? 0) === 0
  const counts: Record<TabKey, string> = {
    drafts: drafts.data ? String(drafts.data.length) : '–',
    approved: approved.data ? String(approved.data.length) : '–',
    gaps: gaps.data
      ? `${gaps.data.gap_count} of ${gaps.data.clusters.length}` : '–',
  }

  return (
    <div className="pre-printed flex h-full min-h-0 flex-col px-[16px] py-[13px]">
      <Tabs active={tab} counts={counts}
        onSelect={next => guard(() => { setDirty(false); setTab(next) })} />

      <DiscardPrompt
        title={article?.title}
        confirmRef={discard}
        onKeep={() => setBlocked(null)}
        onDiscard={blocked ? () => { const go = blocked; setBlocked(null); go() } : null}
      />

      {tab === 'gaps' ? (
        <div
          id="panel-gaps"
          role="tabpanel"
          aria-labelledby="tab-gaps"
          tabIndex={0}
          className="min-h-0 flex-1 overflow-y-auto pt-[11px] outline-none"
        >
          <GapsTab onOpenSource={drawer.open} />
        </div>
      ) : (
        <div
          id="panel-article"
          role="tabpanel"
          aria-labelledby={`tab-${tab}`}
          className="flex min-h-0 flex-1 gap-[11px] pt-[11px]"
        >
          <Field
            label={tab === 'approved' ? 'Approved articles' : 'Drafts'}
            note={list.data ? `${list.data.length} local` : 'reading'}
            /* An empty register takes the width: a second panel beside it
               saying the same thing again is one message twice, 500px apart. */
            className={empty ? 'min-w-0 flex-1' : 'w-[352px] flex-none'}
            pad={false}
          >
            <div className="min-h-0 flex-1 overflow-y-auto">
              <ArticleList
                articles={list.data ?? []}
                loading={list.isPending}
                selectedId={selectedId}
                status={tab === 'approved' ? 'approved' : 'draft'}
                onSelect={id => guard(() => {
                  setDirty(false)
                  setJustApproved(null)
                  if (tab === 'approved') setSelectedApproved(id)
                  else setSelectedDraft(id)
                })}
              />
            </div>
          </Field>

          {streaming && incidentId ? (
            <DraftStream
              incidentId={incidentId}
              status={stream.status}
              text={stream.text}
              error={stream.error}
              onCancel={stream.abort}
            />
          ) : article ? (
            <ArticleEditor
              key={article.id}
              article={article}
              justApproved={justApproved === article.id}
              onDirtyChange={setDirty}
              onReturnedToDraft={onReturnedToDraft}
              onApproved={onApproved}
              onOpenSource={drawer.open}
            />
          ) : empty ? null : (
            <Field label="Article" className="min-h-0 flex-1">
              <p className="max-w-[62ch] py-[12px] text-[13px] leading-[1.6] text-ink-2">
                Choose an article on the left to read it against its citations,
                edit it, and approve it.
              </p>
            </Field>
          )}
        </div>
      )}

      <SourceDrawer target={drawer.target} onClose={drawer.close} />
    </div>
  )
}
