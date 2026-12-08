import { useEffect, useState } from 'react'
import { Monitor, Moon, Sun } from 'lucide-react'
import { applyTheme, nextTheme, readTheme, writeTheme } from '../theme'
import type { Theme } from '../theme'

const ICONS = { system: Monitor, light: Sun, dark: Moon } as const
const WORDS = { system: 'System', light: 'Light', dark: 'Dark' } as const

/** One control cycling system → light → dark, the override persisted. */
export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => readTheme())
  useEffect(() => {
    applyTheme(theme)
    if (theme !== 'system') return
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const sync = () => applyTheme(theme)
    media.addEventListener('change', sync)
    return () => media.removeEventListener('change', sync)
  }, [theme])

  const Icon = ICONS[theme]
  const next = nextTheme(theme)

  return (
    <button
      type="button"
      onClick={() => { const value = nextTheme(theme); writeTheme(value); setTheme(value) }}
      aria-label={`Theme: ${WORDS[theme]}. Switch to ${WORDS[next]}.`}
      className="flex items-center gap-[6px] border border-rule-2 bg-sheet px-[8px]
        py-[5px] text-[12.5px] hover:border-accent hover:bg-accent-soft"
    >
      <Icon size={13} strokeWidth={1.8} aria-hidden="true" />
      {WORDS[theme]}
    </button>
  )
}
