/** Theme choice: system by default, the override persisted in localStorage. */

export type Theme = 'system' | 'light' | 'dark'

const KEY = 'ssc.theme'
const THEMES: readonly Theme[] = ['system', 'light', 'dark']

/** Read the stored choice. Storage can throw or be blocked; system is the default. */
export function readTheme(): Theme {
  try {
    const stored = localStorage.getItem(KEY)
    if (stored && (THEMES as readonly string[]).includes(stored)) return stored as Theme
  } catch { /* private window, blocked site data: fall through to system. */ }
  return 'system'
}

/** Persist the choice. A write that fails must not break the toggle. */
export function writeTheme(theme: Theme): void {
  try {
    if (theme === 'system') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, theme)
  } catch { /* Nothing to do: the choice still applies for this page view. */ }
}

/**
 * Stamp the choice on the document element. 'system' stamps nothing, so the
 * prefers-color-scheme blocks in index.css decide.
 */
export function applyTheme(theme: Theme): void {
  const root = document.documentElement
  if (theme === 'system') root.dataset.theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  else root.setAttribute('data-theme', theme)
}

/** The next theme in the cycle, so one control covers all three states. */
export function nextTheme(theme: Theme): Theme {
  return THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length]
}
