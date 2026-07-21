import { afterEach, describe, expect, it, vi } from 'vitest'

import { deleteKnowledgeBase, login, register, searchKnowledgeBase, uploadDocument } from './api'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('API client', () => {
  it('sends login credentials as OAuth2 form data', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ access_token: 'test-token', token_type: 'bearer', expires_in: 3600 }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    )
    vi.stubGlobal('fetch', fetchMock)

    await login('demo_user', 'safe-password')

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(options.method).toBe('POST')
    expect(options.body).toBeInstanceOf(URLSearchParams)
    expect((options.body as URLSearchParams).get('username')).toBe('demo_user')
    expect((options.body as URLSearchParams).get('password')).toBe('safe-password')
  })

  it('sends registration data as JSON', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ id: 'user-id', username: 'demo_user' }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await register('demo_user', 'safe-password')

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(options.headers).toBeInstanceOf(Headers)
    expect(JSON.parse(String(options.body))).toEqual({
      username: 'demo_user',
      password: 'safe-password',
    })
  })

  it('preserves structured HTTP status without exposing response internals', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Incorrect username or password' }), {
        status: 401,
        headers: { 'Content-Type': 'application/json' },
      }),
    ))

    await expect(login('demo_user', 'wrong-password')).rejects.toMatchObject({
      status: 401,
      message: 'Incorrect username or password',
    })
  })

  it('uploads documents as multipart data without overriding the content type', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ document: {}, version: {}, ingestion_job: {} }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await uploadDocument('token', 'knowledge-id', new File(['# policy'], 'policy.md'))

    const [, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    const headers = options.headers as Headers
    expect(options.body).toBeInstanceOf(FormData)
    expect(headers.get('Content-Type')).toBeNull()
    expect(headers.get('Authorization')).toBe('Bearer token')
  })

  it('supports successful no-content responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 204 })))

    await expect(deleteKnowledgeBase('token', 'knowledge-id')).resolves.toBeUndefined()
  })

  it('uses the message from a structured backend error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      new Response(JSON.stringify({
        detail: { message: 'Background ingestion queue is unavailable', job_id: 'job-id' },
      }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' },
      }),
    ))

    await expect(deleteKnowledgeBase('token', 'knowledge-id')).rejects.toMatchObject({
      status: 503,
      message: 'Background ingestion queue is unavailable',
    })
  })

  it('sends explicit retrieval mode and top-k parameters', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ mode: 'hybrid_rerank', results: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await searchKnowledgeBase('token', 'knowledge-id', {
      query: '差旅住宿标准',
      mode: 'hybrid_rerank',
      top_k: 8,
    })

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/knowledge-bases/knowledge-id/search')
    expect(JSON.parse(String(options.body))).toEqual({
      query: '差旅住宿标准',
      mode: 'hybrid_rerank',
      top_k: 8,
    })
  })
})
