import { useEffect, useState } from 'react'

/**
 * Seconds since this element mounted, ticking while a stream is open.
 *
 * Mount-scoped on purpose: the caller keys it to the exchange, so each question
 * starts a fresh clock and the component never has to reset one. On a CPU-only
 * 3B model the wait is most of the interaction, so the screen reports a real
 * figure rather than a progress bar stuck at a made-up proportion.
 */
export function Elapsed({ intervalMs = 1000 }: { intervalMs?: number }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const started = Date.now()
    const timer = setInterval(() => setSeconds((Date.now() - started) / 1000), intervalMs)
    return () => clearInterval(timer)
  }, [intervalMs])
  return <span className="font-mono">{seconds.toFixed(0)} s</span>
}
