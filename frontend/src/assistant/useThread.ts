import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { asChatContext, asChatFinal } from '../api/events'
import type { ChatSop, CitedSopStep } from '../api/events'
import { useChatStream } from '../api/hooks'
import { MAX_QUESTION } from './Composer'
import type { ExchangeData } from './Exchange'

/** Messages sent back as history. The API accepts 40; the server uses four turns. */
const HISTORY_LIMIT = 12

/** Stream states that mean the exchange is finished, whatever the outcome. */
const TERMINAL = ['complete', 'error', 'aborted']

/**
 * The conversation: settled exchanges plus the one in flight.
 *
 * The stream hook owns a single request, so a finished exchange has to be moved
 * into the thread before the next question can start. That commit happens
 * during render rather than from an effect -- React's own pattern for adjusting
 * state when an input changes. In an effect the settled answer would paint one
 * frame later, after the live turn had already been torn down, which is a
 * visible flash on every question.
 */
export function useThread() {
  const [settled, setSettled] = useState<ExchangeData[]>([])
  const [pending, setPending] = useState<string | null>(null)
  const stream = useChatStream()

  const context = asChatContext(stream.context)
  const final = asChatFinal(stream.final)

  // `start` is a fresh closure every render; the send path reads it from a ref
  // so `ask` stays stable for the keyboard handler and the suggestion chips.
  const start = useRef(stream.start)
  useEffect(() => { start.current = stream.start }, [stream.start])

  const ask = useCallback((question: string) => {
    const text = question.trim()
    if (!text || text.length > MAX_QUESTION) return
    const history = settled.flatMap(item => item.final
      ? [{ role: 'user' as const, content: item.question.slice(0, MAX_QUESTION) },
         { role: 'assistant' as const, content: item.final.answer.slice(0, MAX_QUESTION) }]
      : [])
    setPending(text)
    void start.current({
      messages: [...history.slice(-HISTORY_LIMIT), { role: 'user', content: text }],
    })
  }, [settled])

  if (pending !== null && TERMINAL.includes(stream.status)) {
    setSettled(previous => [...previous, {
      n: previous.length + 1,
      question: pending,
      context,
      final,
      error: stream.error,
      aborted: stream.status === 'aborted',
      streaming: false,
      text: stream.text,
    }])
    setPending(null)
  }

  const live: ExchangeData | null = pending === null ? null : {
    n: settled.length + 1,
    question: pending,
    context,
    final,
    error: stream.error,
    aborted: false,
    streaming: stream.status === 'streaming',
    text: stream.text,
  }
  const exchanges = live ? [...settled, live] : settled

  const reset = useCallback(() => {
    stream.reset()
    setSettled([])
    setPending(null)
  }, [stream])

  // The in-flight final counts only while it IS in flight. After the commit the
  // same exchange sits in `settled` and the hook's `final` still holds it, so
  // adding both counted every cited step twice -- invisible in the panel, which
  // dedupes, but the live region announced "12 cited steps" over a list of six.
  const liveFinal = pending === null ? null : final
  const citedSteps = useMemo<CitedSopStep[]>(() => [
    ...settled.flatMap(item => item.final?.citation_steps ?? []),
    ...(liveFinal?.citation_steps ?? []),
  ], [settled, liveFinal])

  // The panel lists what was retrieved only while nothing is cited AND the turn
  // itself is not already printing the same ids -- not_covered and the declined
  // kinds carry their own list, 700px away, and two copies read as two findings.
  const lastFinal = live?.final ?? settled.at(-1)?.final ?? null
  const repeatsInThread = lastFinal !== null
    && (lastFinal.kind === 'not_covered' || lastFinal.kind === 'declined_unsafe')
  const searched: ChatSop[] = repeatsInThread ? []
    : context?.sops ?? settled.at(-1)?.context?.sops ?? []

  const last = live ?? settled.at(-1)
  const announcement = last?.final
    ? ANNOUNCEMENTS[last.final.kind](last.final.steps?.length ?? 0, citedSteps.length)
    : last?.error
    ? 'The local model could not be reached. The procedures found for the question '
      + 'are listed beside the thread.'
    : ''

  return {
    exchanges,
    citedSteps,
    searched,
    announcement,
    streaming: stream.status === 'streaming',
    text: stream.text,
    ask,
    reset,
    abort: stream.abort,
  }
}

/** What assistive tech hears when each kind settles. */
const ANNOUNCEMENTS: Record<string, (steps: number, cited: number) => string> = {
  answer: (steps, cited) => steps > 0
    ? `Answer ready. ${steps} step${steps === 1 ? '' : 's'}, ${cited} cited procedure `
      + `step${cited === 1 ? '' : 's'} listed beside the thread.`
    : `Answer ready. It was not written as numbered steps; ${cited} cited procedure `
      + `step${cited === 1 ? '' : 's'} are listed beside the thread.`,
  clarify: () => 'The assistant needs more detail. Two suggested questions are offered.',
  not_covered: () => 'No procedure covers that question. The closest ones are listed.',
  declined_unsafe: () => 'The assistant declined that request and pointed at the '
    + 'approved procedure instead.',
}
