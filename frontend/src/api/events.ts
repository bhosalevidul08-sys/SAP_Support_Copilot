import type { components } from './schema'

type Schema = components['schemas']
export type ResolveContext = Schema['ResolveContextEvent']
export type ResolveFinal = Schema['ResolveFinalEvent']
export type ResolveRequest = Schema['ResolveRequest']
export type ChatRequest = Schema['ChatRequest']
export type KbDraftRequest = Schema['KBDraftRequest']

// P6 chat/KB streams expose dynamic records in OpenAPI. Preserve unknown values
// until P7b consumers narrow them, while validating the shared event envelope here.
export type ContextEvent = { type: 'context'; [key: string]: unknown }
export type FinalEvent = { type: 'final'; answer?: string; [key: string]: unknown }
export type StreamEvent = ContextEvent | FinalEvent |
  { type: 'token'; text: string } | { type: 'error'; message: string }

/**
 * Narrow the generic context event to the resolve stream's typed shape.
 *
 * ``/api/resolve`` documents its events in OpenAPI, but the shared stream hook
 * is endpoint-agnostic, so the discriminating fields are checked here rather
 * than asserted: a malformed event becomes null and the screen keeps its
 * deterministic half instead of throwing mid-render.
 */
export function asResolveContext(event: ContextEvent | null): ResolveContext | null {
  if (!event || !('triage' in event) || !Array.isArray(event.similar)) return null
  return event as unknown as ResolveContext
}

/** The same narrowing for the final, parsed, citation-checked answer. */
export function asResolveFinal(event: FinalEvent | null): ResolveFinal | null {
  if (!event || !Array.isArray(event.steps) || typeof event.summary !== 'string') return null
  return event as unknown as ResolveFinal
}

export function parseStreamEvent(value: unknown): StreamEvent {
  if (typeof value !== 'object' || value === null || !('type' in value)) {
    throw new Error('Invalid stream event: missing type.')
  }
  if (value.type === 'context') return value as ContextEvent
  if (value.type === 'final') {
    if ('answer' in value && typeof value.answer !== 'string') {
      throw new Error('Invalid final event: answer must be text.')
    }
    return value as FinalEvent
  }
  if (value.type === 'token' && 'text' in value && typeof value.text === 'string') {
    return { type: 'token', text: value.text }
  }
  if (value.type === 'error' && 'message' in value && typeof value.message === 'string') {
    return { type: 'error', message: value.message }
  }
  throw new Error('Invalid stream event payload.')
}

// --------------------------------------------------------------------- chat events

/**
 * One retrieved procedure, as the chat context event carries it.
 *
 * `/api/chat` streams NDJSON, so its events are not in the OpenAPI document and
 * this shape is declared rather than generated. It is the backend's `SopBrief`
 * without the `via` field that only the resolve stream adds.
 */
export type ChatSop = {
  sop_id: string
  title: string
  module: string
  score: number
  status: string
  steps: Schema['SopStep'][]
}
/** The deterministic guard decision, taken before any retrieval or generation. */
export type ChatGuard = {
  blocked: boolean
  reason: string
  pointer_sop_ids: string[]
}
/** One cited SOP step, resolved by the server from the answer's citations. */
export type CitedSopStep = Schema['SopStep'] & { sop_id: string }
/** How the chat stream answered. Each kind is a different box on this screen. */
export type ChatKind = 'answer' | 'clarify' | 'not_covered' | 'declined_unsafe'
export type ClosestSop = { sop_id: string; title: string; score: number }

export type ChatContextData = {
  sops: ChatSop[]
  guard: ChatGuard
  prompt_version: string
}

export type ChatFinalData = {
  kind: ChatKind
  answer: string
  /** `answer` only: the parsed, citation-checked steps. */
  steps?: Schema['ResolutionStep'][]
  summary?: string
  verify?: string
  citations?: Schema['Citation'][]
  citation_steps?: CitedSopStep[]
  stripped_count?: number
  cited_ratio?: number
  /** `clarify` only: the questions to put back to the user. */
  suggestions?: string[]
  /** `not_covered` only: the nearest procedures, which may be empty. */
  closest_sops?: ClosestSop[]
  /** `declined_unsafe` only: where to go instead. */
  pointer_sop_ids?: string[]
  prompt_version?: string
}

const KINDS: readonly string[] = ['answer', 'clarify', 'not_covered', 'declined_unsafe']

/**
 * Narrow the chat stream's context event, which OpenAPI leaves dynamic.
 *
 * Same contract as :func:`asResolveContext`: a malformed event becomes null and
 * the screen keeps whatever it already had, rather than throwing mid-render.
 */
export function asChatContext(event: ContextEvent | null): ChatContextData | null {
  if (!event || !Array.isArray(event.sops)) return null
  const guard = event.guard
  if (typeof guard !== 'object' || guard === null || !('blocked' in guard)) return null
  return event as unknown as ChatContextData
}

/** The same narrowing for the final event, whose `kind` decides the treatment. */
export function asChatFinal(event: FinalEvent | null): ChatFinalData | null {
  if (!event || typeof event.answer !== 'string') return null
  if (typeof event.kind !== 'string' || !KINDS.includes(event.kind)) return null
  return event as unknown as ChatFinalData
}
