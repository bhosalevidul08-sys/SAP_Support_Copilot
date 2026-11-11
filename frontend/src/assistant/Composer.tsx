import { useId } from 'react'
import type { Ref } from 'react'
import { Button } from '../components/Button'
import { Field } from '../components/Field'

/** The maximum one message may carry, matching the API's own bound. */
export const MAX_QUESTION = 4000

/**
 * The composer. Enter sends, Shift+Enter adds a newline, and the stop button
 * replaces send while a stream is open rather than appearing beside it, so the
 * primary control never moves.
 */
export function Composer({ value, streaming, onChange, onSend, onStop, inputRef }: {
  value: string
  streaming: boolean
  onChange: (value: string) => void
  onSend: () => void
  onStop: () => void
  inputRef?: Ref<HTMLTextAreaElement>
}) {
  const id = useId()
  const tooLong = value.length > MAX_QUESTION
  return (
    <Field
      label="Your question"
      labelFor={id}
      note={tooLong
        ? `${value.length} of ${MAX_QUESTION} characters — too long to send`
        : 'Enter sends · Shift+Enter adds a line'}
      className="flex-none focus-within:outline focus-within:outline-2
        focus-within:outline-offset-[-1px] focus-within:outline-[var(--focus)]"
    >
      <div className="flex items-end gap-[9px]">
        <textarea
          id={id}
          ref={inputRef}
          value={value}
          spellCheck={false}
          onChange={event => onChange(event.target.value)}
          onKeyDown={event => {
            if (event.key !== 'Enter' || event.shiftKey) return
            event.preventDefault()
            if (!streaming) onSend()
          }}
          placeholder="Ask how to do something. The answer comes only from the 90 draft procedures."
          className="h-[52px] min-w-0 flex-1 resize-y bg-transparent text-[13.5px]
            leading-[1.5] text-ink outline-none placeholder:text-ink-2"
        />
        <div className="flex-none pb-[1px]">
          {streaming ? (
            <Button variant="ruled" onClick={onStop} className="w-[96px] text-center">
              Stop
            </Button>
          ) : (
            <Button
              variant="primary"
              onClick={onSend}
              disabled={value.trim().length === 0 || tooLong}
              className="w-[96px] text-center"
            >
              Send
            </Button>
          )}
        </div>
      </div>
      {tooLong ? (
        <p role="alert" className="unsigned mt-[6px] px-[7px] py-[4px] text-[12.5px]">
          A question can be at most {MAX_QUESTION.toLocaleString('en-GB')} characters.
          Shorten it by {(value.length - MAX_QUESTION).toLocaleString('en-GB')}.
        </p>
      ) : null}
    </Field>
  )
}
