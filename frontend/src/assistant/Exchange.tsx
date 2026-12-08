import { CopyText } from '../components/CopyText'
import type { ChatContextData, ChatFinalData, ChatKind } from '../api/events'
import { Badge } from '../components/Badge'
import type { SourceTarget } from '../components/CitationChip'
import { AnswerBody } from './AnswerBody'
import { Elapsed } from './Elapsed'
import { SopLinkList } from './SopLinkList'

/** One settled or in-flight turn pair. */
export type ExchangeData = {
  n: number
  question: string
  context: ChatContextData | null
  final: ChatFinalData | null
  error: string | null
  aborted: boolean
  streaming: boolean
  text: string
}

/** The pre-printed word for each kind. Never colour alone. */
const KIND_LABEL: Record<ChatKind, string> = {
  answer: 'Answer',
  clarify: 'Needs detail',
  not_covered: 'Not covered',
  declined_unsafe: 'Declined',
}

/**
 * One entry on the pad: the question as the inert carbon, the response as the
 * filled-in copy stepped 7px to its right. The four response kinds are four
 * different boxes rather than four tints of one bubble -- a declined request
 * gets the handstamp treatment the rest of the system uses for a box it cannot
 * vouch for, and a clarification gets tear-off options instead.
 */
export function Exchange({ data, titles, onAsk, onOpenSource }: {
  data: ExchangeData
  /** SOP id to title, so every procedure this turn names can be read. */
  titles: ReadonlyMap<string, string>
  onAsk: (question: string) => void
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const { final, context } = data
  const kind = final?.kind ?? null
  const declined = kind === 'declined_unsafe'
  const steps = final?.steps ?? []
  const grounded = steps.filter(step => !step.uncited).length
  const stripped = final?.stripped_count ?? 0
  const citations = final?.citations?.length ?? 0

  return (
    <li className="min-w-0 pb-[13px]">
        <div className="chat-question">
          <div className="flex items-center justify-between"><h3 className="lab">You</h3><CopyText text={data.question} label="Copy question" /></div>
          <p className="max-w-[72ch] pt-[2px] text-[13px] leading-[1.5]">{data.question}</p>
        </div>

        <div data-kind={kind ?? undefined} className={`chat-answer border
          ${declined ? 'unsigned' : 'border-rule-2 bg-sheet'}`}>
          <div className="mb-[5px] flex flex-wrap items-baseline gap-x-[7px] gap-y-[3px]
            border-b border-rule pb-[4px]">
            <h4 className="lab">{kind ? KIND_LABEL[kind] : 'Assistant'}</h4>
            <span className="flex-1" />
            {final && <CopyText text={final.answer} label="Copy answer" />}
            {/* The grounding ledger, in view: the product's first principle is
                that stripped citations are counted where the answer is read,
                not in a footer below the fold. */}
            <span className="text-[11px] leading-[1.4] text-ink-2">
              {final?.kind === 'answer' ? (
                <>
                  {/* The prompt asks for numbered steps and a 3B model does not
                      always oblige. When nothing numbered parsed, the ledger
                      counts the citations that survived checking instead --
                      "0/0 grounded" on an answer made entirely of cited SOP
                      text would be the screen misreading its own output. */}
                  {steps.length > 0 ? (
                    <><span className="font-mono">{grounded}/{steps.length}</span> grounded</>
                  ) : (
                    <><span className="font-mono">{citations}</span>{' '}
                      citation{citations === 1 ? '' : 's'}, not written as steps</>
                  )}
                  {' · '}
                  <span className={stripped > 0 ? 'font-semibold text-stamp' : 'font-mono'}>
                    <span className="font-mono">{stripped}</span> stripped
                  </span>
                </>
              ) : data.streaming ? <><Elapsed /> · writing</> : null}
            </span>
          </div>

          {data.streaming ? (
            <div
              aria-live="polite"
              aria-busy="true"
              className="stream-caret max-w-[72ch] text-[12.5px] leading-[1.6] whitespace-pre-wrap"
            >
              {data.text || (
                <span className="text-ink-2">
                  {context
                    ? 'Waiting for the first token…'
                    : 'Checking the request and searching the procedures…'}
                </span>
              )}
            </div>
          ) : null}

          {data.error ? (
            <div>
              <p className="mb-[3px]"><Badge tone="stamp">Model unavailable</Badge></p>
              <p className="max-w-[66ch] text-[13px] leading-[1.6]">{data.error}</p>
              <p className="pt-[4px] text-[12.5px] text-ink-2">
                Nothing was written. The procedures this question retrieved are
                deterministic and still stand — they are listed beside the thread.
              </p>
            </div>
          ) : null}

          {data.aborted && !final ? (
            <p className="text-[13px] text-ink-2">
              Stopped. Nothing was kept from the part that had been written.
            </p>
          ) : null}

          {final?.kind === 'answer'
            ? <AnswerBody final={final} onOpenSource={onOpenSource} /> : null}

          {final && final.kind !== 'answer' ? (
            <p className="max-w-[72ch] text-[13px] leading-[1.6]">{final.answer}</p>
          ) : null}

          {final?.kind === 'clarify' && final.suggestions?.length ? (
            <div className="pt-[7px]">
              <p className="lab pb-[4px]">Send one of these</p>
              <div className="flex flex-wrap gap-[5px]">
                {final.suggestions.map(suggestion => (
                  <button
                    key={suggestion}
                    type="button"
                    onClick={() => onAsk(suggestion)}
                    className="border border-l-0 border-rule-2 bg-sheet px-[7px] py-[2px]
                      text-left text-[12.5px] hover:border-accent hover:bg-accent-soft"
                    style={{ borderLeft: '1px dotted var(--rule-2)' }}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          {final?.kind === 'not_covered' ? (
            <SopLinkList
              sops={final.closest_sops ?? []}
              titles={titles}
              onOpenSource={onOpenSource}
              empty="Nothing in the 90-procedure catalog came close enough to name."
              label="Closest procedures"
            />
          ) : null}

        </div>

        {/* The refusal is stamped; the way forward is not. A reader who asked
            for access in good faith needs an unstamped surface to move to. */}
        {final?.kind === 'declined_unsafe' ? (
          <div className="ml-[7px] border border-t-0 border-rule-2 bg-sheet
            px-[9px] py-[7px]">
            <SopLinkList
              sops={(final.pointer_sop_ids ?? []).map(sop_id => ({ sop_id }))}
              titles={titles}
              onOpenSource={onOpenSource}
              empty="No procedure covers an approved route for this request."
              label="The approved route is here"
            />
          </div>
        ) : null}
    </li>
  )
}
