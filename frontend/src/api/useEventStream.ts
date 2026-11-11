import { useCallback, useEffect, useRef, useState } from 'react'
import { streamNdjson } from './client'
import { parseStreamEvent } from './events'
import type { ContextEvent, FinalEvent } from './events'

export type StreamStatus = 'idle' | 'streaming' | 'complete' | 'error' | 'aborted'
export type StreamState = {
  context: ContextEvent | null
  text: string
  final: FinalEvent | null
  error: string | null
  status: StreamStatus
}
const initialState: StreamState = {
  context: null, text: '', final: null, error: null, status: 'idle',
}

/** Own one request; cancellation and sequence checks prevent stale stream updates. */
export function useEventStream<Body>(url: string, onComplete?: () => void) {
  const [state, setState] = useState<StreamState>(initialState)
  const controller = useRef<AbortController | null>(null)
  const sequence = useRef(0)
  const completedCallback = useRef(onComplete)
  useEffect(() => { completedCallback.current = onComplete }, [onComplete])
  useEffect(() => () => { sequence.current++; controller.current?.abort() }, [])

  const abort = useCallback(() => {
    if (!controller.current) return
    sequence.current++
    controller.current.abort()
    controller.current = null
    setState(previous => ({ ...previous, status: 'aborted' }))
  }, [])
  const reset = useCallback(() => {
    sequence.current++
    controller.current?.abort()
    controller.current = null
    setState(initialState)
  }, [])
  const start = useCallback(async (body: Body) => {
    controller.current?.abort()
    const requestId = ++sequence.current
    const active = new AbortController()
    controller.current = active
    setState({ ...initialState, status: 'streaming' })
    let terminal = false
    try {
      await streamNdjson(url, body, raw => {
        if (sequence.current !== requestId) return
        if (terminal) throw new Error('Stream continued after its terminal event.')
        const event = parseStreamEvent(raw)
        if (event.type === 'context') {
          setState(previous => ({ ...previous, context: event }))
        } else if (event.type === 'token') {
          setState(previous => ({ ...previous, text: previous.text + event.text }))
        } else if (event.type === 'final') {
          terminal = true
          setState(previous => ({ ...previous, final: event,
            text: event.answer ?? previous.text, status: 'complete' }))
          completedCallback.current?.()
        } else {
          terminal = true
          setState(previous => ({ ...previous, error: event.message, status: 'error' }))
        }
      }, active.signal)
      if (!terminal && sequence.current === requestId) {
        throw new Error('The stream ended before a final or error event.')
      }
    } catch (error: unknown) {
      if (sequence.current !== requestId) return
      setState(previous => ({ ...previous,
        status: active.signal.aborted ? 'aborted' : 'error',
        error: active.signal.aborted ? null :
          error instanceof Error ? error.message : 'Streaming request failed.',
      }))
    } finally {
      if (sequence.current === requestId) controller.current = null
    }
  }, [url])

  return { ...state, start, abort, reset }
}
