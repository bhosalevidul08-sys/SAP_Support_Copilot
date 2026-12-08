import { readPreference, savePreference } from '../lib/preferences'
import { useState } from 'react'
import { Badge } from '../components/Badge'
import type { Metrics } from './metrics'
import { chatbotQuestions } from './chatbotQuestions'
import type { ChatbotQuestion } from './chatbotQuestions'

/**
 * Every held-out chatbot question with its outcome, and the answer behind it.
 *
 * Until `eval_chatbot.py` has run there is nothing here but the command that
 * produces it. The 33 questions are the fresh held-out set (v2) and must
 * never be used for tuning, which is why nothing on this screen is derived from
 * them beyond what the evaluation already scored.
 */
export function ChatbotTable({ metrics }: { metrics: Metrics | undefined }) {
  const [open, setOpen] = useState<string | null>(null)
  const [filter, setFilter] = useState(() => readPreference('chatbot-question-type', ''))
  const rows = chatbotQuestions(metrics)
  const types = [...new Set(rows.map(row => row.type))]
  const visible = filter && types.includes(filter) ? rows.filter(row => row.type === filter) : rows

  if (rows.length === 0) {
    return (
      <p className="py-[9px] max-w-[76ch] text-[13px] leading-[1.6] text-ink-2">
        The 33 held-out chatbot questions have not been run yet.{' '}
        <code className="font-mono text-ink">python -m eval.eval_chatbot</code> would
        answer them and score the keyword pass;{' '}
        <code className="font-mono text-ink">python -m eval.import_grades</code> would
        add the SME grade once someone has filled{' '}
        <code className="font-mono text-ink">
          backend/eval/grading/chatbot_heldout_v2_33.csv</code>.{' '}
        The set is test-only and was frozen before it was first measured: no prompt or
        threshold in this project was tuned on it.
      </p>
    )
  }

  return (
    <div className="overflow-x-auto">
      <label className="mb-2 flex items-center gap-2">
        Question type
        <select value={types.includes(filter) ? filter : ''} className="border border-rule-2 bg-sheet p-1"
          onChange={event => { setFilter(event.target.value); savePreference('chatbot-question-type', event.target.value) }}>
          <option value="">All types</option>
          {types.map(type => <option key={type} value={type}>{type}</option>)}
        </select>
      </label>
      <p className="pb-[6px] text-[11px] text-ink-2">
        {visible.length} of {rows.length} questions · keyword pass is automatic, the SME grade is a person’s.
      </p>
      <table className="w-full border-t border-rule-3 text-[12.5px]">
        <thead>
          <tr className="border-b border-rule">
            <th scope="col" className="lab py-[4px] text-left">Id</th>
            <th scope="col" className="lab py-[4px] text-left">Type</th>
            <th scope="col" className="lab py-[4px] text-left">Question</th>
            <th scope="col" className="lab py-[4px] text-left">Kind</th>
            <th scope="col" className="lab py-[4px] text-left">Keyword</th>
            <th scope="col" className="lab py-[4px] text-left">SME</th>
            <th scope="col" className="lab py-[4px] text-left">Answer</th>
          </tr>
        </thead>
        <tbody>
          {visible.map(row => (
            <Row key={row.id} row={row} open={open === row.id}
              onToggle={() => setOpen(open === row.id ? null : row.id)} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Row({ row, open, onToggle }: {
  row: ChatbotQuestion
  open: boolean
  onToggle: () => void
}) {
  return (
    <>
      <tr className="border-b border-rule align-baseline">
        <th scope="row" className="py-[4px] pr-[7px] text-left font-mono text-[11px]
          font-normal whitespace-nowrap">{row.id}</th>
        <td className="py-[4px] pr-[7px] whitespace-nowrap">{row.type}</td>
        <td className="py-[4px] pr-[7px]">{row.question}</td>
        <td className="py-[4px] pr-[7px] font-mono text-[11px] whitespace-nowrap">
          {row.kind ?? '—'}
        </td>
        <td className="py-[4px] pr-[7px]">
          {row.keywordPass === null ? <span className="text-ink-2">—</span>
            : row.keywordPass ? <Badge tone="good">Pass</Badge>
            : <Badge tone="stamp">Fail</Badge>}
        </td>
        <td className="py-[4px] pr-[7px] whitespace-nowrap">
          {/* The form stamps the box it cannot vouch for and writes the rest
              in: an answer an SME marked unsafe is the one row KPI 6's "0
              unsafe" condition turns on, and set as plain text it was
              indistinguishable from "partly" at any distance. */}
          {row.smeGrade === 'unsafe' ? <Badge tone="stamp">Unsafe</Badge>
            : row.smeGrade ?? <span className="text-[11px] text-ink-2">Not graded</span>}
        </td>
        <td className="py-[4px]">
          {row.answer ? (
            <button
              type="button"
              aria-expanded={open}
              onClick={onToggle}
              className="min-h-[26px] px-[2px] text-[12.5px] text-accent underline
                underline-offset-2"
            >
              {open ? 'Hide' : 'See answer'}
            </button>
          ) : <span className="text-[11px] text-ink-2">—</span>}
        </td>
      </tr>
      {open && row.answer ? (
        <tr className="border-b border-rule">
          <td colSpan={7} className="bg-sheet-2 px-[9px] py-[7px]">
            <p className="max-w-[90ch] whitespace-pre-wrap text-[12.5px] leading-[1.6]">
              {row.answer}
            </p>
          </td>
        </tr>
      ) : null}
    </>
  )
}
