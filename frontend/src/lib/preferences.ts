export function readPreference<T>(key: string, fallback: T): T {
  try {
    const stored = localStorage.getItem('ssc.' + key)
    return stored === null ? fallback : JSON.parse(stored) as T
  } catch { return fallback }
}
export function savePreference(key: string, value: unknown) {
  try { localStorage.setItem('ssc.' + key, JSON.stringify(value)) } catch { /* Storage may be blocked. */ }
}
