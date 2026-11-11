import { Fragment, isValidElement } from 'react'
import type { ReactNode } from 'react'
import Markdown from 'react-markdown'
import { CitationChip } from '../components/CitationChip'
import type { SourceTarget } from '../components/CitationChip'
import { splitCitations } from './citationTags'

/** The rendered article: markdown, with every citation tag as a tear-off tab. */
export function ArticleMarkdown({ markdown, onOpenSource }: {
  markdown: string
  onOpenSource?: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const withChips = (children: ReactNode): ReactNode => replaceTags(children, onOpenSource)
  return (
    <div className="prose-form max-w-[72ch] text-[13px] leading-[1.6]">
      <Markdown
        components={{
          // The article nests inside a page that already has an <h1>, so its
          // own headings shift down a level rather than opening a second one.
          // Real elements, not an <h1> wearing an aria-level override.
          h1: ({ children }) => <h2 className="article-h1">{children}</h2>,
          h2: ({ children }) => <h3 className="article-h2">{children}</h3>,
          h3: ({ children }) => <h4 className="article-h3">{children}</h4>,
          p: ({ children }) => <p>{withChips(children)}</p>,
          li: ({ children }) => <li>{withChips(children)}</li>,
          td: ({ children }) => <td>{withChips(children)}</td>,
        }}
      >
        {markdown}
      </Markdown>
    </div>
  )
}

/**
 * Walk the rendered children and swap each citation tag for a chip.
 *
 * Only strings are touched; nested elements (emphasis, code) recurse, so a tag
 * inside bold text still becomes a chip and nothing else is disturbed.
 */
function replaceTags(
  children: ReactNode,
  onOpenSource?: (target: SourceTarget, trigger: HTMLElement) => void,
): ReactNode {
  const walk = (node: ReactNode, key: string): ReactNode => {
    if (typeof node === 'string') {
      const pieces = splitCitations(node)
      if (pieces.length === 1 && pieces[0].kind === 'text') return node
      return pieces.map((piece, index) => piece.kind === 'text'
        ? <Fragment key={`${key}-${index}`}>{piece.value}</Fragment>
        : onOpenSource
        ? <CitationChip
            key={`${key}-${index}`}
            target={piece.target}
            onOpen={onOpenSource}
          />
        : <code key={`${key}-${index}`} className="font-mono text-[11px]">{piece.raw}</code>)
    }
    if (Array.isArray(node)) {
      return node.map((child, index) => walk(child as ReactNode, `${key}-${index}`))
    }
    if (isValidElement<{ children?: ReactNode }>(node) && node.props.children) {
      return { ...node, props: { ...node.props, children: walk(node.props.children, key) } }
    }
    return node
  }
  return walk(children, 'c')
}
