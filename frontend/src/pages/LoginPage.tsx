import { Lock, Shield } from 'lucide-react'
import React, { useState } from 'react'

interface LoginPageProps {
  onLogin: (password: string) => Promise<void>
}

export function LoginPage({ onLogin }: LoginPageProps) {
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!password.trim()) return
    setSubmitting(true)
    setError('')
    try {
      await onLogin(password)
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'Authentication failed')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="tactical-grid flex min-h-screen items-center justify-center bg-void p-4">
      <div className="w-full max-w-sm border border-hairline bg-surface p-6 sm:p-8">
        <div className="mb-6 flex items-center gap-3 border-b border-hairline pb-4">
          <div className="flex h-10 w-10 items-center justify-center border border-activeborder bg-elevated">
            <Shield className="h-5 w-5 text-txtprimary" />
          </div>
          <div>
            <h1 className="font-mono text-sm font-bold tracking-[0.16em] text-txtprimary">
              NOVA SENTINEL
            </h1>
            <p className="font-mono text-[10px] tracking-widest text-txtsecondary">
              OPERATOR AUTHENTICATION
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-txtsecondary">
              ACCESS PIN / PASSWORD
            </label>
            <div className="relative">
              <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-txtmuted" />
              <input
                type="password"
                autoFocus
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter operator credentials"
                className="w-full border border-hairline bg-void py-2.5 pl-9 pr-3 font-mono text-sm text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
              />
            </div>
          </div>

          {error && (
            <div className="border border-sigrec/50 bg-sigrec/10 px-3 py-2 font-mono text-xs text-sigrec">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="w-full border border-activeborder bg-txtprimary py-2.5 font-mono text-xs font-bold tracking-[0.15em] text-void transition hover:bg-white/90 disabled:opacity-50"
          >
            {submitting ? 'VERIFYING...' : 'AUTHORIZE SESSION'}
          </button>
        </form>

        <div className="mt-6 border-t border-hairline pt-4 font-mono text-[10px] text-txtmuted leading-relaxed">
          ZERO-TRUST PROTECTED ENDPOINT · RATE LIMITED (5 ATTEMPTS / 15M LOCKOUT) · ALL ACCESS LOGGED
        </div>
      </div>
    </div>
  )
}
