import { toast } from './ToastRegion'
import { Copy } from 'lucide-react'

export function CopyText({ text, label }: { text: string; label: string }) {
  async function copy() {
    try { await navigator.clipboard.writeText(text); toast('Message copied') }
    catch { toast('Clipboard unavailable', true) }
  }
  return <span className="inline-flex items-center gap-2 text-xs">
    <button type="button" title={label} aria-label={label} className="border border-rule-2 p-1.5 hover:bg-accent-soft"
      onClick={() => void copy()}><Copy size={14} aria-hidden /></button>
  </span>
}
