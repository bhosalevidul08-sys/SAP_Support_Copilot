import { createContext, useContext } from 'react'

/** What the active screen has loaded, shown beside the page title. */
export type Subject = { id: string; note?: string } | null

export const SubjectContext = createContext<(subject: Subject) => void>(() => undefined)

/** Let a screen name the record it is working on in the header strip. */
export function useHeaderSubject() {
  return useContext(SubjectContext)
}
