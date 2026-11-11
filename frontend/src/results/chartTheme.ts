/**
 * Chart parameters for the Carbon Set.
 *
 * This design system is, by its own documentation, "paper and ink, not brand
 * colour": every token sits below the chroma floor a categorical palette needs.
 * Running the colour validator over the three candidate series
 * (`#19606f, #4a5a66, #6aa3b4`) FAILS the chroma floor, the CVD separation
 * (worst adjacent ΔE 1.5, protan) and the normal-vision floor (ΔE 4.8) on the
 * light sheet, and fails again on the dark one. Inventing three chromatic hues
 * to pass that check would break the system's own palette rules, which reserve
 * canary and pink for whole regions and allow exactly one accent.
 *
 * So series identity is never carried by hue here. Each series has a different
 * MARK -- a solid ink fill, a hollow ruled box, a hatched field -- and a legend
 * that draws those marks, and a value printed on every bar, and a table view of
 * the same numbers underneath. A reader who perceives no colour at all can read
 * every series.
 *
 * Every mark is painted from a CSS class rather than a prop, so the chart
 * repaints with the theme instead of needing the tokens read in JavaScript.
 */

/** Marks for the per-stage comparison: the measured value and its two baselines. */
export const SERIES = {
  model: 'chart-model',
  majority: 'chart-baseline-majority',
  tfidf: 'chart-baseline-tfidf',
} as const

/** The one-series mark, used where a chart shows a single measure. */
export const SINGLE = 'chart-single'
/** The same mark for a value that misses its target: hatched rather than tinted. */
export const MISSED = 'chart-missed'

/**
 * One chrome for every chart on the sheet.
 *
 * Two charts of the same units in one row with different heights and different
 * tick sets invite a comparison the eye cannot make. Both are sized to include
 * the axis band, so neither grows a nested scrollbar that clips its labels.
 */
export const CHART_HEIGHT = 224
export const Y_TICKS = [0, 0.25, 0.5, 0.75, 1]

/** Axis, grid and tick chrome: hairline, solid, one shade off the surface. */
export const AXIS_LINE = { stroke: 'var(--rule-2)', strokeWidth: 1 }
export const GRID_LINE = { stroke: 'var(--rule)', strokeWidth: 1 }
export const TICK = {
  fill: 'var(--ink-2)',
  fontSize: 11,
  fontFamily: 'var(--font-mono)',
}
export const VALUE_LABEL = {
  fill: 'var(--ink)',
  fontSize: 11,
  fontFamily: 'var(--font-mono)',
}

/** A 0..1 rate as a short percentage with no sign, for a direct label. */
export const asPercent = (value: number): string => `${(value * 100).toFixed(0)}`

/**
 * The same figure with one decimal, for anywhere it is compared with a target.
 *
 * At zero decimals a module on 0.8462 prints "85%" and is then marked below an
 * "85%" target -- the display contradicts itself. One decimal makes the
 * comparison legible: 84.6% against 85%.
 */
export const asPercent1 = (value: number): string => `${(value * 100).toFixed(1)}`

/** The same figure with its unit, for an axis tick. */
export const asPercentTick = (value: number): string => `${(value * 100).toFixed(0)}%`
