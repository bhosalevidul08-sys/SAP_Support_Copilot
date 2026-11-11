import { num } from './metrics'
import type { Metrics } from './metrics'

export type StageRow = {
  stage: string
  n: number
  model: number
  majority: number
  tfidf: number
  /** The stage's own target, where the project sets one. */
  target: number | null
}

/** The four routing stages, each read from the section that scores it. */
export function stageRows(metrics: Metrics | undefined): StageRow[] {
  const rows: StageRow[] = []
  const push = (
    stage: string, base: string, tfidfKey: string, target: number | null, nPath: string,
  ) => {
    const model = num(metrics, `${base}.accuracy`)
    if (model === null) return
    rows.push({
      stage,
      n: num(metrics, nPath) ?? 0,
      model,
      majority: num(metrics, `${base.replace(/\.model$/, '')}.baselines.majority.accuracy`)
        ?? num(metrics, 'routing.module.baselines.majority.accuracy') ?? 0,
      tfidf: num(metrics, tfidfKey) ?? 0,
      target,
    })
  }
  const moduleAccuracy = num(metrics, 'routing.module.overall.accuracy')
  if (moduleAccuracy !== null) {
    rows.push({
      stage: 'Module',
      n: num(metrics, 'routing.module.overall.n') ?? 0,
      model: moduleAccuracy,
      majority: num(metrics, 'routing.module.baselines.majority.accuracy') ?? 0,
      tfidf: num(metrics, 'routing.module.baselines.tfidf_lr.accuracy') ?? 0,
      target: num(metrics, 'routing.module.target'),
    })
  }
  push('Destination', 'routing.cascade.destination.model',
    'routing.cascade.destination.baselines.tfidf_lr.accuracy', null,
    'routing.cascade.destination.model.n')
  push('Tier', 'routing.cascade.tier.model',
    'routing.cascade.tier.baselines.tfidf_lr.accuracy', null,
    'routing.cascade.tier.model.n')
  push('Exact team', 'routing.cascade.team.model',
    'routing.cascade.team.baselines.tfidf_lr_cascade.accuracy',
    num(metrics, 'routing.cascade.team.target'), 'routing.cascade.team.model.n')
  return rows
}
