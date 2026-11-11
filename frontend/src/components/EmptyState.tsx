import type { ReactNode } from 'react'

/** An unfilled field: what this box is for, and what to do to fill it. */
export function EmptyState({ title, children, actions }: {
  title: string
  children?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="flex flex-col items-start gap-[9px] px-[3px] py-[14px]">
      <h3 className="text-[15px] font-semibold">{title}</h3>
      {children ? (
        <div className="max-w-[68ch] text-[13px] leading-[1.6] text-ink-2">{children}</div>
      ) : null}
      {actions}
    </div>
  )
}
