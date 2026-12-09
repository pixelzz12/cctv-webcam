import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'

export function useAuth() {
  const [authenticated, setAuthenticated] = useState<boolean>(false)
  const [loading, setLoading] = useState<boolean>(true)

  const checkSession = useCallback(async () => {
    try {
      await api.get('/api/auth/me')
      setAuthenticated(true)
    } catch {
      setAuthenticated(false)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    checkSession()
  }, [checkSession])

  const login = async (password: string) => {
    await api.post('/api/auth/login', { password })
    setAuthenticated(true)
  }

  const logout = async () => {
    try {
      await api.post('/api/auth/logout')
    } catch {
      // ignore
    }
    setAuthenticated(false)
  }

  return { authenticated, loading, login, logout, checkSession }
}
