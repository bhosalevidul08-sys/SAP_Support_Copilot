import type { CitedSopStep } from '../api/events'

/** Cited steps for one procedure, in step order. */
export type CitedGroup = { sopId: string; title: string; steps: CitedSopStep[] }

/**
 * Collect every step the thread has cited, newest procedure first.
 *
 * A thread can lean on the same step twice; the panel is a record of the
 * evidence in play, not of how often it was used, so repeats collapse.
 */
export function groupCitedSteps(
  steps: readonly CitedSopStep[], titles: ReadonlyMap<string, string>,
): CitedGroup[] {
  const groups = new Map<string, CitedGroup>()
  for (const step of steps) {
    let group = groups.get(step.sop_id)
    if (!group) {
      group = { sopId: step.sop_id, title: titles.get(step.sop_id) ?? '', steps: [] }
      groups.set(step.sop_id, group)
    }
    if (!group.steps.some(existing => existing.n === step.n)) group.steps.push(step)
  }
  return [...groups.values()].reverse().map(group => ({
    ...group, steps: [...group.steps].sort((a, b) => a.n - b.n),
  }))
}
