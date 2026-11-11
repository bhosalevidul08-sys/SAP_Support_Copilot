import { Badge } from '../components/Badge'
import { EmptyState } from '../components/EmptyState'
import { SkeletonLines } from '../components/Skeleton'
import { articleCitations } from './citationTags'
import { moduleOf, shortTime } from './articles'
import type { Article } from './articles'

/**
 * The register of articles in one status. Rows are fixed cells in the table
 * voice the explorer already uses, so a reviewer scanning twenty drafts is
 * reading a column, not twenty cards.
 */
export function ArticleList({ articles, loading, selectedId, status, onSelect }: {
  articles: readonly Article[]
  loading: boolean
  selectedId: number | null
  status: 'draft' | 'approved'
  onSelect: (id: number) => void
}) {
  if (loading) return <div className="px-[9px] py-[7px]"><SkeletonLines lines={6} /></div>
  if (articles.length === 0) {
    return (
      <div className="px-[6px]">
        <EmptyState title={status === 'draft'
          ? 'No drafts waiting'
          : 'Nothing approved yet'}>
          {status === 'draft'
            ? <>A draft is written by the local model from one incident. Start one from
              the Triage screen or the Incident explorer with <b>Draft KB article</b>.</>
            : <>Approval is a human act: open a draft, read it against its citations,
              and approve it. Until someone does, this register stays empty — the
              screen will not fill it for you.</>}
        </EmptyState>
      </div>
    )
  }
  return (
    <ul role="list">
      {articles.map(article => {
        const selected = article.id === selectedId
        // The one field that orders the work: twenty rows otherwise differ only
        // by the minute the batch script happened to write them.
        const citations = articleCitations(article.content_md).length
        return (
          <li key={article.id}>
            <button
              type="button"
              aria-current={selected ? 'true' : undefined}
              onClick={() => onSelect(article.id)}
              className={`w-full border-b border-rule px-[9px] py-[6px] text-left
                ${selected ? 'bg-accent-soft' : 'hover:bg-sheet-2'}`}
            >
              <span className="flex items-baseline gap-[7px]">
                {/* A non-colour carrier for selection: the mark, not the ground. */}
                <span aria-hidden="true" className="w-[8px] flex-none font-mono
                  text-[11px] text-accent">{selected ? '▸' : ''}</span>
                <span className={`min-w-0 flex-1 truncate text-[13px] leading-[1.4]
                  ${selected ? 'font-semibold' : ''}`}>
                  {article.title}
                </span>
                {article.status === 'draft'
                  ? <Badge tone="stamp">AI draft</Badge> : null}
              </span>
              <span className="flex items-baseline gap-[7px] pt-[2px] pl-[15px]
                text-[11px] text-ink-2">
                <span className="font-mono">{article.incident_id}</span>
                <span className="lab">{moduleOf(article.incident_id)}</span>
                <span className={citations === 0 ? 'font-semibold text-stamp' : ''}>
                  <span className="font-mono">{citations}</span>
                  {citations === 1 ? ' citation' : ' citations'}
                </span>
                <span className="flex-1" />
                <span>{article.status === 'approved' ? 'approved' : 'updated'}{' '}
                  {shortTime(article.status === 'approved'
                    ? article.approved_at : article.updated_at)}</span>
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
