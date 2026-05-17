'use client'

import { createContext, useContext, useEffect, useState, useCallback, ReactNode } from 'react'
import { User } from './types'

const TOKEN_KEY = 'kafka_access_token'
const REFRESH_KEY = 'kafka_refresh_token'

type AuthContextType = {
  user: User | null
  loading: boolean
  login: (email: string, password: string) => Promise<void>
  signup: (name: string, email: string, password: string) => Promise<{ message: string; auto_verified?: boolean }>
  verify: (email: string, code: string) => Promise<void>
  resendCode: (email: string) => Promise<void>
  forgotPassword: (email: string) => Promise<{ message: string; dev_code?: string }>
  resetPassword: (email: string, code: string, newPassword: string) => Promise<void>
  logout: () => void
  authFetch: (url: string, options?: RequestInit) => Promise<Response>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextType | null>(null)

export function useAuth(): AuthContextType {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}

export function getToken(): string | null {
  if (typeof window === 'undefined') return null
  return localStorage.getItem(TOKEN_KEY)
}

function setTokens(access: string, refresh: string) {
  localStorage.setItem(TOKEN_KEY, access)
  localStorage.setItem(REFRESH_KEY, refresh)
  // Also set a simple cookie for middleware route protection
  document.cookie = `kafka_logged_in=1; path=/; max-age=${60 * 60 * 24 * 7}; SameSite=Lax`
}

function clearTokens() {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(REFRESH_KEY)
  document.cookie = 'kafka_logged_in=; path=/; max-age=0'
}

async function tryRefreshToken(): Promise<string | null> {
  const refresh = localStorage.getItem(REFRESH_KEY)
  if (!refresh) return null

  try {
    const res = await fetch('/api/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refresh }),
    })
    if (!res.ok) return null
    const data = await res.json()
    localStorage.setItem(TOKEN_KEY, data.access_token)
    return data.access_token
  } catch {
    return null
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const authFetch = useCallback(async (url: string, options: RequestInit = {}): Promise<Response> => {
    let token = getToken()
    const headers = new Headers(options.headers)
    if (token) headers.set('Authorization', `Bearer ${token}`)

    let res = await fetch(url, { ...options, headers })

    // Auto-refresh on 401
    if (res.status === 401 && token) {
      const newToken = await tryRefreshToken()
      if (newToken) {
        headers.set('Authorization', `Bearer ${newToken}`)
        res = await fetch(url, { ...options, headers })
      }
    }
    return res
  }, [])

  const refreshUser = useCallback(async () => {
    const token = getToken()
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }

    try {
      const res = await authFetch('/api/auth/me')
      if (res.ok) {
        const data = await res.json()
        setUser(data.user)
      } else {
        clearTokens()
        setUser(null)
      }
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [authFetch])

  useEffect(() => {
    refreshUser()
  }, [refreshUser])

  const login = useCallback(async (email: string, password: string) => {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    })
    if (!res.ok) {
      let msg = 'Login failed'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
    const data = await res.json()
    setTokens(data.access_token, data.refresh_token)
    setUser(data.user)
  }, [])

  const signup = useCallback(async (name: string, email: string, password: string) => {
    const res = await fetch('/api/auth/signup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, password }),
    })
    if (!res.ok) {
      let msg = 'Signup failed'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
    const data = await res.json()
    // If auto-verified (email sending failed), tokens are returned directly
    if (data.auto_verified && data.access_token) {
      setTokens(data.access_token, data.refresh_token)
      setUser(data.user)
    }
    return data
  }, [])

  const verify = useCallback(async (email: string, code: string) => {
    const res = await fetch('/api/auth/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, code }),
    })
    if (!res.ok) {
      let msg = 'Verification failed'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
    const data = await res.json()
    setTokens(data.access_token, data.refresh_token)
    setUser(data.user)
  }, [])

  const resendCode = useCallback(async (email: string) => {
    const res = await fetch('/api/auth/resend-code', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    })
    if (!res.ok) {
      let msg = 'Failed to resend code'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
  }, [])

  const forgotPassword = useCallback(async (email: string): Promise<{ message: string; dev_code?: string }> => {
    const res = await fetch('/api/auth/forgot-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email }),
    })
    if (!res.ok) {
      let msg = 'Could not request a reset code. Try again shortly.'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
    return res.json()
  }, [])

  const resetPassword = useCallback(async (email: string, code: string, newPassword: string) => {
    const res = await fetch('/api/auth/reset-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, code, new_password: newPassword }),
    })
    if (!res.ok) {
      let msg = 'Password reset failed'
      try { const data = await res.json(); msg = data.detail || msg } catch { /* non-JSON response */ }
      throw new Error(msg)
    }
    const data = await res.json()
    // Backend returns tokens — sign the user in on this device immediately.
    if (data.access_token && data.refresh_token) {
      setTokens(data.access_token, data.refresh_token)
      setUser(data.user)
    }
  }, [])

  const logout = useCallback(() => {
    clearTokens()
    setUser(null)
    window.location.href = '/login'
  }, [])

  return (
    <AuthContext.Provider value={{ user, loading, login, signup, verify, resendCode, forgotPassword, resetPassword, logout, authFetch, refreshUser }}>
      {children}
    </AuthContext.Provider>
  )
}
