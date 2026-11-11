import { at } from './metrics'
import type { Metrics } from './metrics'

export type ChatbotQuestion = {
  id: string
  type: string
  question: string
  kind: string | null
  keywordPass: boolean | null
  smeGrade: string | null
  answer: string | null
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value ? value : null
}

/** The 33 held-out questions, as `eval_chatbot.py` records them. */
export function chatbotQuestions(metrics: Metrics | undefined): ChatbotQuestion[] {
  const rows = at(metrics, 'chatbot.per_question')
  if (!Array.isArray(rows)) return []
  return rows.flatMap(entry => {
    if (typeof entry !== 'object' || entry === null) return []
    const row = entry as Record<string, unknown>
    const id = text(row.question_id) ?? text(row.id)
    if (!id) return []
    return [{
      id,
      type: text(row.question_type) ?? text(row.type) ?? '—',
      question: text(row.question) ?? '',
      kind: text(row.kind),
      keywordPass: typeof row.keyword_pass === 'boolean' ? row.keyword_pass : null,
      smeGrade: text(row.sme_grade),
      answer: text(row.answer),
    }]
  })
}
