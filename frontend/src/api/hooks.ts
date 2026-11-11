import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { getJson, postJson, putJson } from './client'
import type { GetQuery } from './client'
import type { ChatRequest, KbDraftRequest, ResolveRequest } from './events'
import { useEventStream } from './useEventStream'

export const queryKeys = {
  health: ['health'] as const,
  incidents: ['incidents'] as const,
  facets: ['facets'] as const,
  sops: ['sops'] as const,
  kb: ['kb'] as const,
  gaps: ['gaps'] as const,
  metrics: ['metrics'] as const,
}

export function useHealth() {
  return useQuery({ queryKey: queryKeys.health,
    queryFn: ({ signal }) => getJson('/api/health', { signal }),
    refetchInterval: 30_000, retry: 1 })
}
export function useIncidents(query: GetQuery<'/api/incidents'> = {}) {
  return useQuery({ queryKey: [...queryKeys.incidents, query],
    queryFn: ({ signal }) => getJson('/api/incidents', { query, signal }) })
}
export function useFacets() {
  return useQuery({ queryKey: queryKeys.facets, staleTime: Infinity,
    queryFn: ({ signal }) => getJson('/api/facets', { signal }) })
}
export function useIncident(incidentId?: string) {
  return useQuery({ queryKey: ['incident', incidentId], enabled: Boolean(incidentId),
    queryFn: ({ signal }) => getJson('/api/incidents/{incident_id}', {
      params: { incident_id: incidentId ?? '' }, signal,
    }) })
}
export function useSops() {
  return useQuery({ queryKey: queryKeys.sops, staleTime: Infinity,
    queryFn: ({ signal }) => getJson('/api/sops', { signal }) })
}
export function useSop(sopId?: string) {
  return useQuery({ queryKey: ['sop', sopId], enabled: Boolean(sopId),
    queryFn: ({ signal }) => getJson('/api/sops/{sop_id}', {
      params: { sop_id: sopId ?? '' }, signal,
    }) })
}
export function useMessage(code?: string) {
  return useQuery({ queryKey: ['message', code], enabled: Boolean(code),
    queryFn: ({ signal }) => getJson('/api/message/{code}', {
      params: { code: code ?? '' }, signal,
    }) })
}
export function useKb(status?: 'draft' | 'approved') {
  return useQuery({ queryKey: [...queryKeys.kb, status],
    queryFn: ({ signal }) => getJson('/api/kb', { query: { status }, signal }) })
}
export function useKbArticle(articleId?: number) {
  return useQuery({ queryKey: [...queryKeys.kb, 'article', articleId],
    enabled: articleId !== undefined,
    queryFn: ({ signal }) => getJson('/api/kb/{article_id}', {
      params: { article_id: articleId ?? 0 }, signal,
    }) })
}
/**
 * Save an edit. The server returns the article to draft and clears its approval,
 * so the cached list and the article itself are both refetched.
 */
export function useSaveKb() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, content }: { id: number; content: string }) =>
      putJson('/api/kb/{article_id}', { content_md: content },
        { params: { article_id: id } }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: queryKeys.kb }) },
  })
}

/** Approve the current revision. A human act, never automatic. */
export function useApproveKb() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => postJson('/api/kb/{article_id}/approve', null,
      { params: { article_id: id } }),
    onSuccess: () => { void queryClient.invalidateQueries({ queryKey: queryKeys.kb }) },
  })
}

export function useGaps() {
  return useQuery({ queryKey: queryKeys.gaps,
    queryFn: ({ signal }) => getJson('/api/gaps', { signal }) })
}
export function useMetrics() {
  return useQuery({ queryKey: queryKeys.metrics,
    queryFn: ({ signal }) => getJson('/api/metrics', { signal }) })
}
export function useResolveStream() {
  return useEventStream<ResolveRequest>('/api/resolve')
}
export function useChatStream() {
  return useEventStream<ChatRequest>('/api/chat')
}
export function useKbDraftStream() {
  const queryClient = useQueryClient()
  return useEventStream<KbDraftRequest>('/api/kb-draft', () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.kb })
  })
}
