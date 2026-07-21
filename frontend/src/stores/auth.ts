import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import * as api from '@/services/api'
import type { User } from '@/types/api'

const TOKEN_KEY = 'knowledge-base-rag.auth.token'
const USER_KEY = 'knowledge-base-rag.auth.user'

function restoreUser(): User | null {
  const raw = window.localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw) as User
  } catch {
    window.localStorage.removeItem(USER_KEY)
    return null
  }
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(window.localStorage.getItem(TOKEN_KEY))
  const user = ref<User | null>(restoreUser())
  const initialized = ref(false)
  const loading = ref(false)

  const isAuthenticated = computed(() => Boolean(token.value && user.value))

  function persistSession(nextToken: string, nextUser: User): void {
    token.value = nextToken
    user.value = nextUser
    window.localStorage.setItem(TOKEN_KEY, nextToken)
    window.localStorage.setItem(USER_KEY, JSON.stringify(nextUser))
  }

  function clearSession(): void {
    token.value = null
    user.value = null
    window.localStorage.removeItem(TOKEN_KEY)
    window.localStorage.removeItem(USER_KEY)
  }

  async function initialize(): Promise<void> {
    if (initialized.value) return
    try {
      if (token.value) {
        user.value = await api.getCurrentUser(token.value)
        window.localStorage.setItem(USER_KEY, JSON.stringify(user.value))
      }
    } catch {
      clearSession()
    } finally {
      initialized.value = true
    }
  }

  async function signIn(username: string, password: string): Promise<void> {
    loading.value = true
    try {
      const access = await api.login(username.trim().toLowerCase(), password)
      const currentUser = await api.getCurrentUser(access.access_token)
      persistSession(access.access_token, currentUser)
    } finally {
      loading.value = false
    }
  }

  async function signUp(username: string, password: string): Promise<void> {
    loading.value = true
    try {
      const normalizedUsername = username.trim().toLowerCase()
      await api.register(normalizedUsername, password)
      const access = await api.login(normalizedUsername, password)
      const currentUser = await api.getCurrentUser(access.access_token)
      persistSession(access.access_token, currentUser)
    } finally {
      loading.value = false
    }
  }

  function signOut(): void {
    clearSession()
  }

  return {
    token,
    user,
    initialized,
    loading,
    isAuthenticated,
    initialize,
    signIn,
    signUp,
    signOut,
  }
})
