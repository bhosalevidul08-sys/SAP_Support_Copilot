import { useId, useState } from 'react'
import { Button } from '../components/Button'
import { Field } from '../components/Field'
import type { SourceTarget } from '../components/CitationChip'
import { ArticleMarkdown } from './ArticleMarkdown'

export function MarkdownPanes({ content, setContent, onSave, onOpenSource }: {
  content: string
  setContent: (value: string) => void
  onSave: () => void
  onOpenSource: (target: SourceTarget, trigger: HTMLElement) => void
}) {
  const [mobilePreview, setMobilePreview] = useState(false)
  const sourceId = useId()
  return <>
      <Button onClick={() => setMobilePreview(!mobilePreview)} className="editor-toggle self-start">
        {mobilePreview ? 'Edit markdown' : 'Show preview'}
      </Button>
      <div className="article-panes flex min-h-0 flex-1 gap-3" data-preview={mobilePreview}>
        <Field
          label="Markdown"
          labelFor={sourceId}
          note={`${content.length.toLocaleString('en-GB')} characters`}
          className="min-h-0 min-w-0 flex-1 focus-within:outline focus-within:outline-2
            focus-within:outline-offset-[-1px] focus-within:outline-[var(--focus)]"
          pad={false}
        >
          <textarea
            id={sourceId}
            value={content}
            spellCheck={false}
            onChange={event => setContent(event.target.value)}
            onKeyDown={event => {
              // The product's keyboard contract is Ctrl+Enter to commit; an
              // editor also owes Ctrl+S, because that is what a hand reaches for.
              if ((event.ctrlKey || event.metaKey)
                  && (event.key === 's' || event.key === 'Enter')) {
                event.preventDefault()
                onSave()
              }
            }}
            className="min-h-0 w-full flex-1 resize-none bg-transparent px-[9px]
              py-[7px] font-mono text-[12.5px] leading-[1.6] text-ink outline-none"
          />
        </Field>
        <Field
          label="Preview"
          note="Live markdown preview"
          className="min-h-0 min-w-0 flex-1"
          pad={false}
        >
          <div className="min-h-0 flex-1 overflow-y-auto px-[9px] py-[7px]">
            <ArticleMarkdown markdown={content} onOpenSource={onOpenSource} />
          </div>
        </Field>
      </div>
  </>
}
