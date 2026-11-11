import { useHealth } from '../api/hooks'

/**
 * The model's state: its name plus a reachable / fake / unreachable mark.
 * The dot is never the only carrier -- the state is spelled out beside it, and
 * the shape differs, because an unreachable model is the difference between a
 * screen that will stream and one that will not.
 */
export function HealthIndicator() {
  const { data, isPending, isError } = useHealth()

  const state = isPending ? 'checking'
    : isError || !data ? 'unreachable'
    : data.llm_fake ? 'fake'
    : data.llm_reachable ? 'reachable'
    : 'unreachable'

  const copy = {
    checking: { word: 'checking', hint: 'Asking the API for its status' },
    reachable: { word: 'reachable', hint: 'The local Ollama server answered' },
    fake: { word: 'fake', hint: 'LLM_FAKE=1: deterministic stand-in, no model runs' },
    unreachable: {
      word: 'unreachable',
      hint: 'Retrieval and routing still work; generated text will not',
    },
  }[state]

  const mark = {
    checking: 'border-ink-2 bg-transparent',
    reachable: 'border-good bg-good',
    fake: 'border-ink-2 bg-transparent',
    unreachable: 'border-stamp bg-stamp-soft',
  }[state]

  return (
    <span role="status" className="flex items-center gap-[6px] text-[12.5px] text-ink-2"
      title={copy.hint}>
      <span aria-hidden="true" className={`h-[8px] w-[8px] flex-none border ${mark}`}
        style={state === 'fake' ? {
          backgroundImage:
            'repeating-linear-gradient(135deg, var(--ink-2) 0 1.5px, transparent 1.5px 4px)',
        } : undefined} />
      <span className="font-mono">{data?.llm_model ?? 'model'}</span>
      <span aria-hidden="true">·</span>
      {copy.word}
      {data && data.status !== 'ok' ? (
        <span className="text-stamp"> · index degraded</span>
      ) : null}
    </span>
  )
}
