import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { ApiError, getJson, postJson, streamNdjson } from '../src/api/client.ts'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })

function fragmentedResponse(text: string): Response {
  const bytes = new TextEncoder().encode(text)
  return new Response(new ReadableStream({
    start(controller) {
      // Byte-level fragmentation deliberately splits multibyte characters and lines.
      for (const byte of bytes) controller.enqueue(new Uint8Array([byte]))
      controller.close()
    },
  }))
}

test('NDJSON preserves UTF-8, CRLF, partial lines and an unterminated final line', async () => {
  const events: unknown[] = []
  globalThis.fetch = async () => fragmentedResponse(
    '{"type":"context"}\r\n\n{"type":"token","text":"café €"}\n{"type":"final"}',
  )
  await streamNdjson('/api/chat', {}, event => events.push(event))
  assert.deepEqual(events, [
    { type: 'context' }, { type: 'token', text: 'café €' }, { type: 'final' },
  ])
})

test('malformed JSON rejects and cancels the reader', async () => {
  let cancelled = false
  globalThis.fetch = async () => new Response(new ReadableStream({
    start(controller) { controller.enqueue(new TextEncoder().encode('not-json\n')) },
    cancel() { cancelled = true },
  }))
  await assert.rejects(streamNdjson('/api/chat', {}, () => undefined), SyntaxError)
  assert.equal(cancelled, true)
})

test('AbortController interrupts a pending response read', async () => {
  const controller = new AbortController()
  globalThis.fetch = async (_url, options) => new Response(new ReadableStream({
    start(stream) {
      options?.signal?.addEventListener('abort', () => stream.error(
        new DOMException('Aborted', 'AbortError'),
      ))
      setTimeout(() => controller.abort(), 0)
    },
  }))
  await assert.rejects(streamNdjson('/api/chat', {}, () => undefined, controller.signal),
    { name: 'AbortError' })
})

test('HTTP errors preserve the backend detail and status', async () => {
  globalThis.fetch = async () => new Response('{"detail":"Unknown incident"}', { status: 404 })
  await assert.rejects(getJson('/api/health'), (error: unknown) =>
    error instanceof ApiError && error.status === 404 && error.message === 'Unknown incident')
})

test('GET encodes path parameters, query values and abort signal', async () => {
  const controller = new AbortController()
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/message/F5%20201')
    assert.equal(options?.signal, controller.signal)
    return new Response('{}')
  }
  await getJson('/api/message/{code}', { params: { code: 'F5 201' }, signal: controller.signal })
  globalThis.fetch = async url => {
    assert.equal(url, '/api/incidents?module=FICO&page=2')
    return new Response('{}')
  }
  await getJson('/api/incidents', { query: { module: 'FICO', page: 2 } })
})

test('POST serializes the generated request body contract', async () => {
  globalThis.fetch = async (url, options) => {
    assert.equal(url, '/api/triage')
    assert.equal(options?.method, 'POST')
    assert.equal(options?.body, '{"text":"posting failed"}')
    return new Response('{}')
  }
  await postJson('/api/triage', { text: 'posting failed' })
})
