import { toast } from '../components/ToastRegion'

export function PasteAndRun({ disabled, onPaste, onFallback }: {
  disabled: boolean
  onPaste: (text: string) => void
  onFallback: () => void
}) {
  async function paste() {
    try {
      const text = await navigator.clipboard.readText()
      if (text.trim()) onPaste(text)
    } catch {
      onFallback()
      toast('Paste into the ticket box, then press Ctrl+Enter', true)
    }
  }
  return <button type="button" className="border border-rule-2 px-2 py-1" disabled={disabled}
    onClick={() => void paste()}>Paste and run</button>
}
