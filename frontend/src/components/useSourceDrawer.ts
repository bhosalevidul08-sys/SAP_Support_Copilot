import { useCallback, useRef, useState } from 'react'
import type { SourceTarget } from './CitationChip'

/**
 * Owns which source the drawer is showing, and the element that asked for it.
 * Closing returns focus to that element, so a keyboard user who tore off a
 * citation tab lands back on the tab rather than at the top of the page.
 */
export function useSourceDrawer() {
  const [target, setTarget] = useState<SourceTarget | null>(null)
  const trigger = useRef<HTMLElement | null>(null)

  const open = useCallback((next: SourceTarget, from: HTMLElement) => {
    trigger.current = from
    setTarget(next)
  }, [])

  const close = useCallback(() => {
    setTarget(null)
    const from = trigger.current
    trigger.current = null
    // The drawer unmounts in this commit; restore after the browser has it.
    if (from?.isConnected) requestAnimationFrame(() => from.focus())
  }, [])

  return { target, open, close }
}
