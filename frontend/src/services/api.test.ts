import { afterEach, describe, expect, it, vi } from 'vitest'

import { login, register } from './api'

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
})
