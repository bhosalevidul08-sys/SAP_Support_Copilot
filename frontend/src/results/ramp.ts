/** The ramp's steps, lightest first. At most three are ever used. */
export const STEPS = ['cm-1', 'cm-2', 'cm-3'] as const

/**
 * The distinct off-diagonal counts actually present, lowest first, capped at
 * three bands.
 *
 * Built from the data rather than fixed, because advertising three shades when
 * the largest misroute count is 2 puts a swatch in the legend that no cell on
 * the screen carries.
 */
export function rampLevels(matrix: readonly (readonly number[])[]): number[] {
  const counts = new Set<number>()
  matrix.forEach((row, y) => row.forEach((count, x) => {
    if (x !== y && count > 0) counts.add(count)
  }))
  const sorted = [...counts].sort((a, b) => a - b)
  if (sorted.length <= STEPS.length) return sorted
  // More distinct counts than bands: keep the extremes and split the middle.
  return [sorted[0], sorted[Math.floor(sorted.length / 2)], sorted[sorted.length - 1]]
}

/** Which band a count falls in, as an index into STEPS. */
export function bandOf(count: number, levels: readonly number[]): number {
  for (let index = 0; index < levels.length; index++) {
    if (count <= levels[index]) return index
  }
  return levels.length - 1
}
