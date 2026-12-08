import { useEffect, useRef } from 'react'
import { Button } from './Button'

export function ConfirmDialog({ onCancel, onConfirm, subject = 'article',
  description = 'The saved revision moves to the Approved register.' }: {
  onCancel: () => void; onConfirm: () => void; subject?: string; description?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return <dialog ref={ref} className="shell-dialog" aria-label={`Approve ${subject}`}
    onCancel={event => { event.preventDefault(); onCancel() }}>
    <h2 className="text-base font-semibold">Approve this {subject}?</h2>
    <p className="my-3 text-ink-2">{description}</p>
    <div className="flex justify-end gap-2">
      <Button onClick={onCancel} autoFocus>Cancel</Button>
      <Button onClick={onConfirm} variant="primary">Yes, approve</Button>
    </div>
  </dialog>
}
