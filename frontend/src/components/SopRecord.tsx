import type { GetResponse } from '../api/client'
import { Badge } from './Badge'

type Sop = GetResponse<'/api/sops/{sop_id}'>

/**
 * A procedure with all six steps. The cited step is marked by the canary copy
 * field, a "Cited" badge and an aria-current -- the citation is the reason the
 * drawer is open, so it has to be findable without reading every step.
 */
export function SopRecord({ sop, citedStep }: { sop: Sop; citedStep?: number }) {
  return (
    <div>
      <h3 className="text-[15px] font-semibold leading-[1.35]">{sop.title}</h3>
      <div className="mt-[8px] mb-[4px] flex flex-wrap items-center gap-[5px]">
        <Badge tone="canary">{sop.module}</Badge>
        <Badge tone="stamp">Draft SOP: SME validation required</Badge>
      </div>
      <dl className="mt-[9px] max-w-[72ch] text-[13px] leading-[1.6]">
        <div className="flex gap-[8px] border-b border-rule py-[3px]">
          <dt className="lab w-[118px] flex-none pt-[1px]">Document</dt>
          <dd>{sop.document_available}</dd>
        </div>
        <div className="flex gap-[8px] border-b border-rule py-[3px]">
          <dt className="lab w-[118px] flex-none pt-[1px]">Step content</dt>
          <dd>{sop.content_status}</dd>
        </div>
        <div className="flex gap-[8px] py-[3px]">
          <dt className="lab w-[118px] flex-none pt-[1px]">Topic match</dt>
          <dd>{sop.reference_status}</dd>
        </div>
      </dl>

      <ol className="mt-[12px] border-t border-rule-3">
        {sop.steps.map(step => {
          const cited = step.n === citedStep
          return (
            <li
              key={step.n}
              aria-current={cited ? 'true' : undefined}
              className="grid grid-cols-[26px_1fr] gap-x-[9px] border-b border-rule
                px-[7px] py-[8px]"
              style={cited ? { background: 'var(--copy-2)' } : undefined}
            >
              <span className="font-mono text-[13px] font-bold">{step.n}</span>
              <div className="min-w-0">
                {cited ? (
                  <span className="mb-[4px] inline-block"><Badge tone="plain">Cited</Badge></span>
                ) : null}
                <p className="max-w-[70ch] text-[13px] leading-[1.6]">{step.text}</p>
                {step.tx ? (
                  <p className="pt-[4px]">
                    <span className="lab mr-[6px]">Transactions</span>
                    <span className="font-mono text-[12.5px]">{step.tx}</span>
                  </p>
                ) : null}
              </div>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
