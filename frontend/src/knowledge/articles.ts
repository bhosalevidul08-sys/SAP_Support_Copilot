import type { GetResponse } from '../api/client'

export type Article = GetResponse<'/api/kb'>[number]

/** The module an article belongs to, read off the incident id it was drafted from. */
export function moduleOf(incidentId: string): string {
  const parts = incidentId.split('-')
  return parts[0] === 'SYN' ? 'SYN' : parts[1] ?? ''
}

/** A UTC ISO timestamp as a short local date and time. */
export function shortTime(iso: string | null): string {
  if (!iso) return '—'
  const stamp = new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`)
  if (Number.isNaN(stamp.getTime())) return iso
  return stamp.toLocaleString('en-GB', {
    day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
  })
}
