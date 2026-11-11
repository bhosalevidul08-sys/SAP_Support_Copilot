import type { ButtonHTMLAttributes, ReactNode, Ref } from 'react'

/** The form's two controls: the ink-filled primary and the ruled secondary. */
export type ButtonVariant = 'primary' | 'ruled' | 'quiet'

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'border-ink bg-ink text-sheet font-semibold hover:bg-ink-2 hover:border-ink-2',
  ruled: 'border-rule-2 bg-sheet text-ink hover:bg-accent-soft hover:border-accent',
  quiet: 'border-transparent bg-transparent text-ink-2 hover:text-ink hover:border-rule-2',
}

/**
 * One inert treatment for every variant: the ruled box a form prints but has
 * not opened yet. `--sheet-2` is the system's own "inert or disabled" ground,
 * so a control that cannot be used is still a legible box rather than a dimmed
 * one -- an opacity carries the border and the label down together, which is
 * the pattern the T8 audit removed from three screens.
 */
const INERT = `disabled:cursor-not-allowed disabled:border-rule-2
  disabled:bg-sheet-2 disabled:text-ink-2 disabled:font-normal`

export function Button({ variant = 'ruled', full = false, className = '', children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: ButtonVariant
    full?: boolean
    /** React 19 passes ref as an ordinary prop; declared so callers can hold one. */
    ref?: Ref<HTMLButtonElement>
    children: ReactNode
  }
) {
  return (
    <button
      type="button"
      {...rest}
      className={`border px-[10px] py-[6px] text-left text-[13px]
        ${full ? 'w-full' : ''} ${VARIANTS[variant]} ${INERT} ${className}`}
    >
      {children}
    </button>
  )
}
