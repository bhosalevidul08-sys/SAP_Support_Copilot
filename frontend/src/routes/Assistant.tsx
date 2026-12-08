import { useLocation } from 'react-router-dom'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSops } from '../api/hooks'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import { SourceDrawer } from '../components/SourceDrawer'
import { useSourceDrawer } from '../components/useSourceDrawer'
import { AssistantIntro } from '../assistant/AssistantIntro'
import { CitedSteps } from '../assistant/CitedSteps'
import { Composer } from '../assistant/Composer'
import { Exchange } from '../assistant/Exchange'
import { buildStarters } from '../assistant/starters'
import { useThread } from '../assistant/useThread'

/**
 * The SOP assistant. A business user asks a procedural question; the guard runs
 * first, retrieval second, and the model only speaks when a procedure actually
 * covers the question. The thread is the pad; the evidence is the copy beside it.
 */
export default function Assistant() {
  const [draft, setDraft] = useState('')
  const [away, setAway] = useState(false)
  const follow = useRef(true)
  const location = useLocation()
  const newChat = Boolean((location.state as { newChat?: boolean } | null)?.newChat)
  const thread = useThread()
  const drawer = useSourceDrawer()
  const sops = useSops()
  const composer = useRef<HTMLTextAreaElement | null>(null)
  const pane = useRef<HTMLDivElement | null>(null)

  const starters = useMemo(() => buildStarters(sops.data ?? []), [sops.data])
  const titles = useMemo(() => {
    const map = new Map<string, string>()
    for (const sop of sops.data ?? []) map.set(sop.sop_id, sop.title)
    return map
  }, [sops.data])

  const askFn = thread.ask
  const resetFn = thread.reset
  const ask = useCallback((question: string) => {
    setDraft('')
    askFn(question)
  }, [askFn])
  const reset = useCallback(() => {
    resetFn()
    setDraft('')
    composer.current?.focus()
  }, [resetFn])
  const lastNewChat = useRef('')
  useEffect(() => {
    if (newChat && lastNewChat.current !== location.key) {
      lastNewChat.current = location.key
      reset()
    }
  }, [location.key, newChat, reset])

  const count = thread.exchanges.length
  useEffect(() => {
    const node = pane.current
    if (node && follow.current) node.scrollTop = node.scrollHeight
  }, [count, thread.text, thread.streaming])
  function jump() {
    const node = pane.current
    if (node) node.scrollTop = node.scrollHeight
    follow.current = true
    setAway(false)
  }

  return (
    <div className="assistant-workspace pre-printed flex h-full min-h-0 gap-4 p-4">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-[11px]">
        <Field
          label="Conversation"
          note={
            <span className="flex items-baseline gap-[9px]">
              <span>
                {count === 0 ? 'nothing asked yet'
                  : `${count} question${count === 1 ? '' : 's'}`}
              </span>
              {/* Sentence case, not the pre-printed label voice: a control in
                  the field's label row must not read as a second field label. */}
              {count > 0 || draft.length > 0 ? (
                <Button variant="quiet" onClick={reset} className="px-[5px] py-0
                  text-[11px] underline underline-offset-2">
                  New conversation
                </Button>
              ) : null}
            </span>
          }
          className="min-h-0 flex-1"
          pad={false}
        >
          <div
            ref={pane}
            onScroll={event => {
              const node = event.currentTarget
              follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 48
              setAway(!follow.current)
            }}
            /* A scrollable region needs a name and a tab stop, or a keyboard
               user can only reach it by landing on a link inside it -- and a
               long streaming answer contains none. */
            tabIndex={0}
            role="region"
            aria-label="Conversation thread"
            className="min-h-0 flex-1 overflow-y-auto px-[9px] py-[9px]"
          >
            {count === 0 ? (
              <AssistantIntro starters={starters} loading={sops.isPending} onAsk={ask} />
            ) : (
              /* Turns settle against the composer and grow upward, so the newest
                 answer and the box you reply in are never half a screen apart. */
              <ol className="flex min-h-full flex-col justify-end">
                {thread.exchanges.map(item => (
                  <Exchange
                    key={item.n}
                    data={item}
                    titles={titles}
                    onAsk={ask}
                    onOpenSource={drawer.open}
                  />
                ))}
              </ol>
            )}
          </div>
        </Field>

        {away && <Button onClick={jump} className="self-center">Jump to latest</Button>}
        <Composer
          value={draft}
          streaming={thread.streaming}
          onChange={setDraft}
          onSend={() => ask(draft)}
          onStop={thread.abort}
          inputRef={composer}
        />
      </div>

      <CitedSteps
        steps={thread.citedSteps}
        titles={titles}
        searched={thread.searched}
        onOpenSource={drawer.open}
      />

      {/* A live region that outlives each stream, so the settled answer is
          announced rather than silently replacing the streamed text. */}
      <p aria-live="polite" className="sr-only">{thread.announcement}</p>

      <SourceDrawer target={drawer.target} onClose={drawer.close} />
    </div>
  )
}
