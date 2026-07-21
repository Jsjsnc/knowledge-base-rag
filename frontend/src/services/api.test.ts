import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  ChatStreamError,
  deleteKnowledgeBase,
  getEvaluationOverview,
  listConversations,
  login,
  register,
  searchKnowledgeBase,
  streamChat,
  uploadDocument,
} from './api'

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

  it('parses named SSE chat events split across response chunks', async () => {
    const encoder = new TextEncoder()
    const donePayload = {
      conversation_id: 'conversation-id',
      user_message_id: 'user-message-id',
      assistant_message_id: 'assistant-message-id',
      answer: '住宿上限为600元 [S1]。',
      raw_model_answer: null,
      citation_alignment_applied: false,
      retrieval_query: '住宿标准',
      refused: false,
      refusal_reason: null,
      retrieval_mode: 'hybrid',
      rerank_provider: null,
      rerank_model: null,
      rerank_total_tokens: 0,
      rerank_latency_ms: null,
      citations: [],
      query_rewrite_call: null,
      model_call: null,
    }
    const payload = [
      'event: status\ndata: {"phase":"generating","conversation_id":"conversation-id"}\n\n',
      'event: delta\ndata: {"text":"住宿上限为"}\n\n',
      'event: delta\ndata: {"text":"600元 [S1]。"}\n\n',
      `event: done\ndata: ${JSON.stringify(donePayload)}\n\n`,
    ].join('')
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode(payload.slice(0, 47)))
        controller.enqueue(encoder.encode(payload.slice(47, 121)))
        controller.enqueue(encoder.encode(payload.slice(121)))
        controller.close()
      },
    })
    const fetchMock = vi.fn().mockResolvedValue(new Response(stream, {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
    }))
    vi.stubGlobal('fetch', fetchMock)
    const events: string[] = []

    const response = await streamChat(
      'token',
      'knowledge-id',
      { question: '住宿标准？', conversation_id: null, top_k: 5 },
      (event) => events.push(event.event),
    )

    expect(events).toEqual(['status', 'delta', 'delta', 'done'])
    expect(response).toEqual(donePayload)
    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/knowledge-bases/knowledge-id/chat/stream')
    expect((options.headers as Record<string, string>).Accept).toBe('text/event-stream')
  })

  it('turns a structured SSE error into a retry-aware exception', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(
      'event: error\ndata: {"code":"LLM_PROVIDER_ERROR","message":"模型暂时不可用","retryable":true}\n\n',
      { status: 200, headers: { 'Content-Type': 'text/event-stream' } },
    )))

    await expect(streamChat(
      'token',
      'knowledge-id',
      { question: '住宿标准？', conversation_id: null, top_k: 5 },
      () => undefined,
    )).rejects.toEqual(expect.objectContaining<Partial<ChatStreamError>>({
      code: 'LLM_PROVIDER_ERROR',
      retryable: true,
      message: '模型暂时不可用',
    }))
  })

  it('loads conversations for the selected knowledge base', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('[]', {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await listConversations('token', 'knowledge-id')

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/knowledge-bases/knowledge-id/conversations')
    expect((options.headers as Headers).get('Authorization')).toBe('Bearer token')
  })

  it('loads the published evaluation overview with authentication', async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{}', {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    }))
    vi.stubGlobal('fetch', fetchMock)

    await getEvaluationOverview('evaluation-token')

    const [url, options] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toContain('/evaluations/overview')
    expect((options.headers as Headers).get('Authorization')).toBe('Bearer evaluation-token')
  })
})
