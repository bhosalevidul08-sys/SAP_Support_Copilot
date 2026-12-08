import type { paths } from './schema'

type Operation<P extends keyof paths, M extends keyof paths[P]> = NonNullable<paths[P][M]>
type JsonResponse<T> = T extends {
  responses: { 200: { content: { 'application/json': infer R } } }
} ? R : never
/** A bodyless operation takes `null`, which the server ignores. */
type JsonBody<T> = T extends {
  requestBody: { content: { 'application/json': infer B } }
} ? B : null
export type GetPath = { [P in keyof paths]: paths[P] extends { get: object } ? P : never }[keyof paths]
export type PostPath = { [P in keyof paths]: paths[P] extends { post: object } ? P : never }[keyof paths]
export type PutPath = { [P in keyof paths]: paths[P] extends { put: object } ? P : never }[keyof paths]
export type GetResponse<P extends GetPath> = JsonResponse<Operation<P, 'get'>>
export type PostBody<P extends PostPath> = JsonBody<Operation<P, 'post'>>
export type PostResponse<P extends PostPath> = JsonResponse<Operation<P, 'post'>>
export type PutBody<P extends PutPath> = JsonBody<Operation<P, 'put'>>
export type PutResponse<P extends PutPath> = JsonResponse<Operation<P, 'put'>>
type Parameters<T> = T extends { parameters: infer P } ? P : never
type Part<T, K extends PropertyKey> = K extends keyof T ? NonNullable<T[K]> : never
export type GetQuery<P extends GetPath> = Part<Parameters<Operation<P, 'get'>>, 'query'>
export type PathParams<P extends keyof paths> = Part<Parameters<
  P extends GetPath ? Operation<P, 'get'> : P extends PostPath ? Operation<P, 'post'>
    : P extends PutPath ? Operation<P, 'put'> : never
>, 'path'>

type RequestOptions<P extends keyof paths> = {
  params?: PathParams<P>
  query?: P extends GetPath ? GetQuery<P> : never
  signal?: AbortSignal
}

type Method = 'POST' | 'PUT'

export class ApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function buildUrl(path: string, params?: object, query?: object): string {
  let url = path
  for (const [key, value] of Object.entries(params ?? {})) {
    url = url.replace(`{${key}}`, encodeURIComponent(String(value)))
  }
  if (/\{[^}]+\}/.test(url)) throw new Error(`Missing path parameters for ${path}`)
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null) search.set(key, String(value))
  }
  return search.size ? `${url}?${search}` : url
}

async function checkResponse(response: Response): Promise<void> {
  if (response.ok) return
  let message = `Request failed (${response.status})`
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body &&
        typeof body.detail === 'string') message = body.detail
  } catch { /* Keep the HTTP error when the server returns non-JSON content. */ }
  throw new ApiError(response.status, message)
}

export async function getJson<P extends GetPath>(
  path: P, options: RequestOptions<P> = {},
): Promise<GetResponse<P>> {
  const response = await fetch(buildUrl(path, options.params, options.query), {
    signal: options.signal, headers: { Accept: 'application/json' },
  })
  await checkResponse(response)
  return await response.json() as GetResponse<P>
}

async function sendJson(
  method: Method, url: string, body: unknown, signal?: AbortSignal,
): Promise<unknown> {
  const response = await fetch(url, {
    method, signal,
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body ?? null),
  })
  await checkResponse(response)
  return await response.json() as unknown
}

export async function postJson<P extends PostPath>(
  path: P, body: PostBody<P>, options: RequestOptions<P> = {},
): Promise<PostResponse<P>> {
  return await sendJson(
    'POST', buildUrl(path, options.params), body, options.signal) as PostResponse<P>
}

export async function putJson<P extends PutPath>(
  path: P, body: PutBody<P>, options: RequestOptions<P> = {},
): Promise<PutResponse<P>> {
  return await sendJson(
    'PUT', buildUrl(path, options.params), body, options.signal) as PutResponse<P>
}

/** Parse NDJSON across arbitrary UTF-8/chunk boundaries, including a final bare line. */
export async function streamNdjson(
  url: string, body: unknown, onEvent: (event: unknown) => void, signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(url, {
    method: 'POST', signal,
    headers: { 'Content-Type': 'application/json', Accept: 'application/x-ndjson' },
    body: JSON.stringify(body),
  })
  await checkResponse(response)
  if (!response.body) throw new Error('The server returned no response stream.')
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let pending = ''
  let completed = false
  const emit = (line: string) => {
    if (line.trim()) onEvent(JSON.parse(line) as unknown)
  }
  try {
    while (true) {
      signal?.throwIfAborted()
      const { value, done } = await reader.read()
      if (done) break
      pending += decoder.decode(value, { stream: true })
      let newline: number
      while ((newline = pending.indexOf('\n')) !== -1) {
        emit(pending.slice(0, newline))
        pending = pending.slice(newline + 1)
      }
    }
    pending += decoder.decode()
    signal?.throwIfAborted()
    emit(pending)
    completed = true
  } finally {
    if (!completed) await reader.cancel().catch(() => undefined)
    reader.releaseLock()
  }
}
