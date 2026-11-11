import type { SourceTarget } from '../components/CitationChip'

/**
 * The citation tag, written exactly as `backend/app/citations.py` writes it:
 * `[INC:TRN-FICO-015]` or `[SOP:SOP-FICO-02#4]`.
 */
export const TAG = /\[(INC|SOP):([A-Za-z0-9-]+)(?:#(\d+))?\]/g

export type TagPiece =
  | { kind: 'text'; value: string }
  | { kind: 'tag'; raw: string; target: SourceTarget }

/**
 * Split text into plain runs and citation tags, in order.
 *
 * The preview has to turn a tag into a chip without a markdown plugin: a new
 * remark dependency is not allowed here, and the tag is plain text to any
 * markdown parser anyway. So the split happens on the rendered text nodes.
 */
export function splitCitations(text: string): TagPiece[] {
  const pieces: TagPiece[] = []
  let index = 0
  for (const match of text.matchAll(TAG)) {
    const [raw, kind, id, step] = match
    if (match.index > index) {
      pieces.push({ kind: 'text', value: text.slice(index, match.index) })
    }
    pieces.push({
      kind: 'tag',
      raw,
      target: kind === 'SOP'
        ? { kind: 'sop', id, step: step ? Number(step) : undefined }
        : { kind: 'incident', id },
    })
    index = match.index + raw.length
  }
  if (index < text.length) pieces.push({ kind: 'text', value: text.slice(index) })
  return pieces
}

/** Every distinct citation in an article, in first-appearance order. */
export function articleCitations(markdown: string): SourceTarget[] {
  const seen = new Set<string>()
  const found: SourceTarget[] = []
  for (const piece of splitCitations(markdown)) {
    if (piece.kind !== 'tag' || seen.has(piece.raw)) continue
    seen.add(piece.raw)
    found.push(piece.target)
  }
  return found
}
