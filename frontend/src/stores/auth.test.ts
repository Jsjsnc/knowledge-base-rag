import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import * as api from '@/services/api'

import { useAuthStore } from './auth'

vi.mock('@/services/api', () => ({
  register: vi.fn(),
  login: vi.fn(),
  getCurrentUser: vi.fn(),
}))

const user = {
  id: '4ac9ab1c-ae52-41eb-ae43-2a12288d9998',
  username: 'demo_user',
  is_active: true,
  created_at: '2026-07-21T00:00:00Z',
  updated_at: '2026-07-21T00:00:00Z',
}

beforeEach(() => {
  window.localStorage.clear()
  setActivePinia(createPinia())
  vi.mocked(api.register).mockResolvedValue(user)
  vi.mocked(api.login).mockResolvedValue({
    access_token: 'session-token',
    token_type: 'bearer',
    expires_in: 3600,
  })
  vi.mocked(api.getCurrentUser).mockResolvedValue(user)
})

describe('auth store', () => {
  it('registers, logs in and persists only the session token and public user', async () => {
    const auth = useAuthStore()

    await auth.signUp(' Demo_User ', 'safe-password')

    expect(api.register).toHaveBeenCalledWith('demo_user', 'safe-password')
    expect(api.login).toHaveBeenCalledWith('demo_user', 'safe-password')
    expect(auth.isAuthenticated).toBe(true)
    expect(window.localStorage.getItem('knowledge-base-rag.auth.token')).toBe('session-token')
    expect(JSON.stringify(window.localStorage)).not.toContain('safe-password')
  })

  it('clears local authentication state on sign out', async () => {
    const auth = useAuthStore()
    await auth.signIn('demo_user', 'safe-password')

    auth.signOut()

    expect(auth.token).toBeNull()
    expect(auth.user).toBeNull()
    expect(window.localStorage.length).toBe(0)
  })
})
