import { Bell, Cpu, KeyRound, RefreshCw, Trash2 } from 'lucide-react'
import React, { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import { AuditLogItem, SystemStatus, ZoneConfig } from '../types'

interface SystemPageProps {
  onToast: (msg: string) => void
}

function formatUptime(sec: number): string {
  const h = Math.floor(sec / 3600)
  const m = Math.floor((sec % 3600) / 60)
  return `${h}h ${m}m`
}

export function SystemPage({ onToast }: SystemPageProps) {
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [logs, setLogs] = useState<AuditLogItem[]>([])
  const [webhookUrl, setWebhookUrl] = useState('')
  const [curPw, setCurPw] = useState('')
  const [newPw, setNewPw] = useState('')
  const [busy, setBusy] = useState<string | null>(null)

  const load = useCallback(async () => {
    try {
      const [st, au, cfg] = await Promise.all([
        api.get<SystemStatus>('/api/system/status'),
        api.get<{ logs: AuditLogItem[] }>('/api/system/audit-logs?limit=50'),
        api.get<ZoneConfig>('/api/zones/config'),
      ])
      setStatus(st)
      setLogs(au.logs)
      setWebhookUrl(cfg.n8n_webhook_url || '')
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to load system info')
    }
  }, [onToast])

  useEffect(() => {
    load()
  }, [load])

  const saveWebhook = async () => {
    setBusy('wh')
    try {
      await api.post('/api/zones/config', { n8n_webhook_url: webhookUrl.trim() })
      onToast('n8n webhook URL saved')
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Failed to save webhook')
    } finally {
      setBusy(null)
    }
  }

  const testAlert = async () => {
    setBusy('alert')
    try {
      const res = await api.post<{ sent: boolean; reason?: string; error?: string }>(
        '/api/system/test-alert'
      )
      if (res.sent) onToast('Test alert delivered to n8n / Telegram')
      else onToast(`Alert not sent: ${res.reason || res.error || 'Unknown error'}`)
      load()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Test alert failed')
    } finally {
      setBusy(null)
    }
  }

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!curPw || newPw.length < 4) {
      onToast('New PIN/password must be at least 4 characters')
      return
    }
    setBusy('pw')
    try {
      await api.post('/api/auth/password', {
        current_password: curPw,
        new_password: newPw,
      })
      setCurPw('')
      setNewPw('')
      onToast('Operator PIN/password updated')
      load()
    } catch (err: unknown) {
      onToast(err instanceof Error ? err.message : 'Password update failed')
    } finally {
      setBusy(null)
    }
  }

  const flushClips = async () => {
    setBusy('flush')
    try {
      const res = await api.post<{ deleted: number }>('/api/system/flush-clips')
      onToast(`Retention cleanup complete (${res.deleted} items removed)`)
      load()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Flush failed')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="space-y-4">
      {/* System Health Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: 'CPU USAGE', value: status ? `${status.cpu_percent}%` : '--' },
          { label: 'RAM PROCESS', value: status ? `${status.ram_mb} MB` : '--' },
          {
            label: 'STORAGE',
            value: status ? `${status.storage_used_gb} / ${status.storage.max_gb} GB` : '--',
          },
          { label: 'HW ENCODE', value: status ? (status.vaapi ? 'VAAPI OK' : 'LIBX264') : '--' },
          { label: 'AI ENGINE', value: status ? status.ai_backend : '--' },
          { label: 'UPTIME', value: status ? formatUptime(status.uptime_sec) : '--' },
        ].map((card) => (
          <div key={card.label} className="border border-hairline bg-surface p-3.5 font-mono">
            <div className="text-[10px] tracking-wider text-txtsecondary">{card.label}</div>
            <div className="mt-1.5 text-sm font-semibold text-txtprimary truncate">{card.value}</div>
          </div>
        ))}
      </div>

      {/* Controls Grid */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* n8n & Telegram Integration */}
        <div className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex items-center justify-between border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
            <span className="flex items-center gap-2">
              <Bell className="h-3.5 w-3.5" /> N8N / TELEGRAM ALERT WEBHOOK
            </span>
            <span className="text-[10px] text-txtsecondary">
              STATUS: {status?.n8n_status || 'IDLE'}
            </span>
          </div>

          <input
            type="url"
            value={webhookUrl}
            onChange={(e) => setWebhookUrl(e.target.value)}
            placeholder="https://n8n.yourdomain.com/webhook/nova-sentinel-alert"
            className="w-full border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
          />

          <div className="flex flex-wrap gap-2">
            <button
              disabled={busy === 'wh'}
              onClick={saveWebhook}
              className="border border-activeborder bg-elevated px-3 py-1.5 font-mono text-xs text-txtprimary hover:bg-hairline"
            >
              SAVE WEBHOOK
            </button>
            <button
              disabled={busy === 'alert'}
              onClick={testAlert}
              className="border border-hairline bg-void px-3 py-1.5 font-mono text-xs text-txtsecondary hover:border-activeborder hover:text-txtprimary"
            >
              TEST TELEGRAM ALERT
            </button>
            <button
              disabled={busy === 'flush'}
              onClick={flushClips}
              className="ml-auto flex items-center gap-1.5 border border-sigwarn/50 bg-sigwarn/10 px-3 py-1.5 font-mono text-xs text-sigwarn hover:bg-sigwarn/20"
            >
              <Trash2 className="h-3.5 w-3.5" />
              FLUSH OLD CLIPS
            </button>
          </div>
        </div>

        {/* Change PIN/Password */}
        <form onSubmit={changePassword} className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex items-center gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
            <KeyRound className="h-3.5 w-3.5" /> OPERATOR PIN / PASSWORD
          </div>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <input
              type="password"
              value={curPw}
              onChange={(e) => setCurPw(e.target.value)}
              placeholder="Current PIN/Password"
              className="border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
            />
            <input
              type="password"
              value={newPw}
              onChange={(e) => setNewPw(e.target.value)}
              placeholder="New PIN/Password (min 4)"
              className="border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={busy === 'pw'}
            className="border border-activeborder bg-txtprimary px-4 py-1.5 font-mono text-xs font-bold text-void hover:bg-white/90"
          >
            UPDATE CREDENTIALS
          </button>
        </form>
      </div>

      {/* Access Audit Log */}
      <div className="border border-hairline bg-surface">
        <div className="flex items-center justify-between border-b border-hairline px-4 py-3">
          <div className="flex items-center gap-2 font-mono text-xs font-semibold tracking-wider">
            <Cpu className="h-3.5 w-3.5" /> ACCESS AUDIT LOG
          </div>
          <button
            onClick={load}
            className="flex items-center gap-1 border border-hairline px-2 py-1 font-mono text-[10px] text-txtsecondary hover:border-activeborder hover:text-txtprimary"
          >
            <RefreshCw className="h-3 w-3" /> REFRESH
          </button>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead className="border-b border-hairline bg-void text-[10px] text-txtsecondary">
              <tr>
                <th className="px-4 py-2.5">TIME (WIB)</th>
                <th className="px-4 py-2.5">ACTION</th>
                <th className="px-4 py-2.5">IP ADDRESS</th>
                <th className="px-4 py-2.5">DETAIL</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline">
              {logs.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-4 py-6 text-center text-txtmuted">
                    NO AUDIT ENTRIES
                  </td>
                </tr>
              ) : (
                logs.map((l) => (
                  <tr key={l.id} className="hover:bg-elevated/50">
                    <td className="whitespace-nowrap px-4 py-2 text-txtsecondary">
                      {l.created_at.replace('T', ' ').slice(0, 19)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-2">
                      <span
                        className={
                          l.action.includes('FAILED')
                            ? 'text-sigrec'
                            : l.action.includes('SUCCESS')
                            ? 'text-sigarmed'
                            : 'text-txtprimary'
                        }
                      >
                        {l.action}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-4 py-2 text-txtsecondary">{l.ip_address}</td>
                    <td className="px-4 py-2 text-txtprimary">{l.detail}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
