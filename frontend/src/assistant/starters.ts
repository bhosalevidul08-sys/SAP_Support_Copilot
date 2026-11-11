import type { GetResponse } from '../api/client'

type SopListItem = GetResponse<'/api/sops'>[number]

export type Starter = {
  sopId: string
  module: string
  title: string
  question: string
}

/** How many starter questions the empty state offers. */
const STARTER_COUNT = 6

/**
 * The modules a business user's own question lands in, in preference order.
 *
 * PRODUCT.md's example of this reader is "how do I release a blocked delivery?"
 * -- SD. An even spread across the alphabet put ABAP runtime dumps and IDM
 * first and left SD, MM and FICO out entirely, which is the support analyst's
 * world rather than the reader's. The remaining modules still appear once the
 * business-facing ones are exhausted, so no catalog is unservable.
 */
const BUSINESS_FIRST = ['SD', 'MM', 'FICO', 'HCM', 'PP', 'QM', 'WM', 'PS',
  'CS', 'PLM', 'IDM', 'UAM', 'BW', 'Basis', 'ABAP']

/**
 * Three frames, so six starters do not share eleven words.
 *
 * Every title in the catalog is a noun phrase ("Opening & Closing GL Posting
 * Periods (OB52)"), so each frame fits all 90, and each is at least eight words
 * on its own -- the server asks for more detail below that, and a starter that
 * triggered a clarification would be a poor first impression.
 */
const FRAMES: readonly ((subject: string) => string)[] = [
  subject => `What are the steps for ${subject}, and what approvals does it need?`,
  subject => `Who do I need to involve before I can change ${subject}?`,
  subject => `Walk me through ${subject} from the beginning — what do I check first?`,
]

/** Drop the trailing transaction parenthetical: a hint for support, not a question. */
function subjectOf(title: string): string {
  return title.replace(/\s*\([^)]*\)\s*$/, '').trim() || title
}

/** Turn a SOP title into a question a business user would actually type. */
export function starterQuestion(title: string, frame = 0): string {
  return FRAMES[frame % FRAMES.length](subjectOf(title))
}

/**
 * Pick one procedure from each of six modules, business-facing ones first.
 *
 * Deterministic on purpose: the same six questions every time, so the empty
 * state is a stable part of the screen rather than a shuffle. The procedure
 * number advances with each pick and the frame rotates, so the six read as six
 * questions rather than as one template run six times.
 */
export function buildStarters(
  sops: readonly SopListItem[], count = STARTER_COUNT,
): Starter[] {
  const byModule = new Map<string, SopListItem[]>()
  for (const sop of sops) {
    const bucket = byModule.get(sop.module)
    if (bucket) bucket.push(sop)
    else byModule.set(sop.module, [sop])
  }
  const present = new Set(byModule.keys())
  const preferred = BUSINESS_FIRST.filter(module => present.has(module))
  const rest = [...present].filter(module => !preferred.includes(module)).sort()
  const order = [...preferred, ...rest]
  if (order.length === 0 || count <= 0) return []

  const picked: Starter[] = []
  for (const module of order) {
    if (picked.length >= count) break
    const group = byModule.get(module) ?? []
    const sop = group[picked.length % group.length]
    if (!sop) continue
    picked.push({
      sopId: sop.sop_id,
      module: sop.module,
      title: sop.title,
      question: starterQuestion(sop.title, picked.length),
    })
  }
  return picked
}
