import type { ChatFinalData } from '../api/events'
import { CitationChip } from '../components/CitationChip'
import type { SourceTarget } from '../components/CitationChip'

/**
 * The `answer` kind's body: the same signed/unsigned treatment the resolution
 * panel uses, so a step that cites nothing looks the same wherever it appears.
 *
 * The chat prompt asks for numbered steps, but a 3B model does not always
 * oblige. When nothing numbered survives parsing, the checked prose is shown
 * as it arrived with its surviving citations beneath it, and the note row says
 * the answer was not written as steps -- rather than showing an empty list.
 */
export function AnswerBody({ final, onOpenSource }: {
  final: ChatFinalData
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const steps = final.steps ?? []
  const chip = (citation: { type: string; id: string; step?: number | null }) => (
    <CitationChip
      key={`${citation.type}-${citation.id}-${citation.step ?? 0}`}
      target={citation.type === 'SOP'
        ? { kind: 'sop', id: citation.id, step: citation.step ?? undefined }
        : { kind: 'incident', id: citation.id }}
      onOpen={onOpenSource}
    />
  )

  return (
    <div>
      {final.summary ? (
        <p className="mb-[7px] max-w-[72ch] text-[13px] font-semibold leading-[1.45]">
          {final.summary}
        </p>
      ) : null}

      {steps.length > 0 ? (
        <ol className="border-t border-rule-3">
          {steps.map(step => (
            <li
              key={step.n}
              className={`grid grid-cols-[18px_1fr] gap-x-[9px] border-b border-rule
                py-[6px] ${step.uncited ? 'unsigned mt-[-1px] px-[7px]' : ''}`}
            >
              <span className="font-mono text-[12.5px] font-bold">{step.n}</span>
              <div className="min-w-0">
                <p className="max-w-[70ch] text-[12.5px] leading-[1.55]">{step.text}</p>
                {step.uncited ? (
                  <p className="pt-[3px] text-[11px] font-semibold uppercase
                    tracking-[0.08em] text-stamp">
                    No valid citation — not grounded
                  </p>
                ) : (
                  <div className="flex flex-wrap">{step.citations.map(chip)}</div>
                )}
              </div>
            </li>
          ))}
        </ol>
      ) : (
        <div>
          <p className="max-w-[72ch] text-[12.5px] leading-[1.6] whitespace-pre-wrap">
            {final.answer}
          </p>
          {final.citations?.length ? (
            <div className="flex flex-wrap pt-[2px]">{final.citations.map(chip)}</div>
          ) : null}
        </div>
      )}

      {final.verify ? (
        <section className="mt-[9px] border-t border-rule-3 pt-[5px]">
          <h4 className="lab">Verify</h4>
          <p className="max-w-[72ch] pt-[3px] text-[12.5px] leading-[1.55]">
            {final.verify}
          </p>
        </section>
      ) : null}
    </div>
  )
}
