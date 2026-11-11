/**
 * Readers for `backend/eval/results/metrics.json`.
 *
 * The file is a free-form document that grows as evaluation scripts are added,
 * so `/api/metrics` documents it as an open object and every read here is
 * guarded. A section that has not been written yet reads as `null`, never as
 * zero -- "not run" and "scored zero" are different facts and the dashboard
 * must not blur them.
 */

export type Metrics = Record<string, unknown>

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown> : null
}

/** Follow a dotted path, returning null the moment anything is missing. */
export function at(metrics: Metrics | undefined, path: string): unknown {
  let node: unknown = metrics
  for (const key of path.split('.')) {
    const here = record(node)
    if (!here || !(key in here)) return null
    node = here[key]
  }
  return node ?? null
}

export function num(metrics: Metrics | undefined, path: string): number | null {
  const value = at(metrics, path)
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function str(metrics: Metrics | undefined, path: string): string | null {
  const value = at(metrics, path)
  return typeof value === 'string' ? value : null
}

export function bool(metrics: Metrics | undefined, path: string): boolean | null {
  const value = at(metrics, path)
  return typeof value === 'boolean' ? value : null
}

/** A `{name: number}` map, e.g. per-module accuracy or a hit rate by threshold. */
export function numberMap(
  metrics: Metrics | undefined, path: string,
): { key: string; value: number }[] {
  const here = record(at(metrics, path))
  if (!here) return []
  return Object.entries(here)
    .filter((entry): entry is [string, number] =>
      typeof entry[1] === 'number' && Number.isFinite(entry[1]))
    .map(([key, value]) => ({ key, value }))
}

/** A `{name: {accuracy, n}}` map, as the per-module routing sections carry. */
export function accuracyMap(
  metrics: Metrics | undefined, path: string,
): { key: string; accuracy: number; n: number }[] {
  const here = record(at(metrics, path))
  if (!here) return []
  const rows: { key: string; accuracy: number; n: number }[] = []
  for (const [key, value] of Object.entries(here)) {
    const row = record(value)
    const accuracy = typeof row?.accuracy === 'number' ? row.accuracy : null
    if (accuracy === null) continue
    rows.push({ key, accuracy, n: typeof row?.n === 'number' ? row.n : 0 })
  }
  return rows
}

export type ConfusionMatrix = { labels: string[]; matrix: number[][] }

/** The 15x15 module confusion matrix, or null until routing has been scored. */
export function confusion(metrics: Metrics | undefined, path: string): ConfusionMatrix | null {
  const here = record(at(metrics, path))
  const labels = here?.labels
  const matrix = here?.matrix
  if (!Array.isArray(labels) || !Array.isArray(matrix)) return null
  if (!labels.every((label): label is string => typeof label === 'string')) return null
  const rows: number[][] = []
  for (const row of matrix) {
    if (!Array.isArray(row) || !row.every(cell => typeof cell === 'number')) return null
    rows.push(row as number[])
  }
  if (rows.length !== labels.length) return null
  return { labels, matrix: rows }
}

/** The newest `generated_at` across every section, as an ISO string. */
export function newestRun(metrics: Metrics | undefined): string | null {
  let newest: string | null = null
  for (const value of Object.values(metrics ?? {})) {
    const section = record(value)
    const stamp = section?.generated_at
    if (typeof stamp !== 'string') continue
    if (newest === null || stamp > newest) newest = stamp
  }
  return newest
}

/** An ISO timestamp as a readable local date and time, or a plain dash. */
export function runTime(iso: string | null): string {
  if (!iso) return '—'
  const stamp = new Date(iso)
  if (Number.isNaN(stamp.getTime())) return iso
  return stamp.toLocaleString('en-GB', {
    day: '2-digit', month: 'short', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}

/** A 0..1 rate as a percentage, or an em dash when there is no number. */
export function percent(value: number | null, digits = 1): string {
  return value === null ? '—' : `${(value * 100).toFixed(digits)}%`
}
