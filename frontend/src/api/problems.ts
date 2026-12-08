import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { getJson, postJson } from './client'
import type { GetQuery } from './client'

export function fetchProblems(query: GetQuery<'/api/problems'> = {}, signal?: AbortSignal) {
  return getJson('/api/problems', { query, signal })
}

export function useProblems(query: GetQuery<'/api/problems'> = {}, enabled = true) {
  return useQuery({
    queryKey: ['problems', query], enabled, staleTime: 60_000, retry: false,
    placeholderData: keepPreviousData,
    queryFn: ({ signal }) => fetchProblems(query, signal),
  })
}

export function fetchProblem(id: string, signal?: AbortSignal) {
  return getJson('/api/problems/{id}', { params: { id }, signal })
}

export function useProblem(id: string | null) {
  return useQuery({
    queryKey: ['problem', id], enabled: Boolean(id), retry: false,
    queryFn: ({ signal }) => fetchProblem(id ?? '', signal),
  })
}

export async function matchProblem(incidentIds: string[], signal?: AbortSignal) {
  if (!incidentIds.length) return null
  try {
    const response = await postJson('/api/problems/match', { incident_ids: incidentIds }, { signal })
    return signal?.aborted ? null : response.best
  } catch {
    return null
  }
}

export function problemUrl(id?: string) {
  const query = new URLSearchParams({ tab: 'problems' })
  if (id) query.set('problem', id)
  return '/knowledge?' + query
}
