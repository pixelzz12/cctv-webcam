import {
  Bell,
  Clock,
  Cpu,
  Download,
  KeyRound,
  Plus,
  RefreshCw,
  Smartphone,
  Trash2,
  Video,
} from 'lucide-react'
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
  const [presenceEnabled, setPresenceEnabled] = useState(false)
  const [presenceIp, setPresenceIp] = useState('')
  const [presenceAwayMin, setPresenceAwayMin] = useState(5)
  const [timelapseEnabled, setTimelapseEnabled] = useState(true)
  const [rtspCameras, setRtspCameras] = useState<{ name: string; url: string }[]>([])
  const [rtspName, setRtspName] = useState('')
  const [rtspUrl, setRtspUrl] = useState('')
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
      setPresenceEnabled(Boolean(cfg.presence_enabled))
      setPresenceIp(cfg.presence_ip || '')
      setPresenceAwayMin(cfg.presence_away_min ?? 5)
      setTimelapseEnabled(cfg.timelapse_enabled ?? true)
      setRtspCameras(Array.isArray(cfg.rtsp_cameras) ? cfg.rtsp_cameras : [])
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

  const savePresence = async () => {
    setBusy('presence')
    try {
      await api.post('/api/zones/config', {
        presence_enabled: presenceEnabled,
        presence_ip: presenceIp.trim(),
        presence_away_min: Math.max(1, presenceAwayMin),
      })
      onToast('WiFi Presence Auto-Arming saved')
      load()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setBusy(null)
    }
  }

  const toggleTimelapse = async (val: boolean) => {
    setTimelapseEnabled(val)
    try {
      await api.post('/api/zones/config', { timelapse_enabled: val })
      onToast(`Daily Timelapse: ${val ? 'ON' : 'OFF'}`)
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Update failed')
    }
  }

  const buildTimelapseNow = async () => {
    setBusy('tl')
    try {
      const res = await api.post<{ frames: number }>('/api/media/timelapse/build')
      onToast(`Timelapse created (${res.frames} frames) — check Recordings`)
      load()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Timelapse build failed')
    } finally {
      setBusy(null)
    }
  }

  const downloadYolo = async () => {
    setBusy('yolo')
    onToast('Downloading YOLOv8n ONNX (~12 MB)...')
    try {
      const res = await api.post<{ message: string }>('/api/system/download-yolo')
      onToast(res.message || 'YOLOv8n ONNX activated')
      load()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'YOLOv8n download failed')
    } finally {
      setBusy(null)
    }
  }

  const addRtsp = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!rtspUrl.trim()) return
    setBusy('rtsp')
    try {
      const res = await api.post<{ rtsp_cameras: { name: string; url: string }[] }>(
        '/api/cameras/rtsp',
        { name: rtspName.trim() || 'IP Camera', url: rtspUrl.trim() }
      )
      setRtspCameras(res.rtsp_cameras)
      setRtspName('')
      setRtspUrl('')
      onToast('RTSP camera added to Camera Selector')
    } catch (err: unknown) {
      onToast(err instanceof Error ? err.message : 'Failed to add RTSP camera')
    } finally {
      setBusy(null)
    }
  }

  const removeRtsp = async (url: string) => {
    setBusy('rtsp')
    try {
      const res = await fetch('/api/cameras/rtsp', {
        method: 'DELETE',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      })
      if (!res.ok) throw new Error('Delete failed')
      const data = await res.json()
      setRtspCameras(data.rtsp_cameras || [])
      onToast('RTSP camera removed')
    } catch (err: unknown) {
      onToast(err instanceof Error ? err.message : 'Failed to remove RTSP camera')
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
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
        {[
          { label: 'CPU USAGE', value: status ? `${status.cpu_percent}%` : '--' },
          { label: 'RAM PROCESS', value: status ? `${status.ram_mb} MB` : '--' },
          {
            label: 'STORAGE',
            value: status ? `${status.storage_used_gb}/${status.storage.max_gb} GB` : '--',
          },
          { label: 'LIGHT / LUMA', value: status ? `${status.light_state || '--'} (${status.mean_luma ?? 0})` : '--' },
          { label: 'AI ENGINE', value: status ? status.ai_backend : '--' },
          { label: 'UPTIME', value: status ? formatUptime(status.uptime_sec) : '--' },
        ].map((card) => (
          <div key={card.label} className="border border-hairline bg-surface p-3 font-mono min-w-0">
            <div className="text-[10px] tracking-wider text-txtsecondary truncate">{card.label}</div>
            <div className="mt-1 text-xs sm:text-sm font-semibold text-txtprimary truncate">
              {card.value}
            </div>
          </div>
        ))}
      </div>

      {/* Smart Automation Row: YOLOv8n + Timelapse + WiFi Presence */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* WiFi Presence Auto-Arming */}
        <div className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
            <span className="flex items-center gap-2">
              <Smartphone className="h-3.5 w-3.5" /> WIFI PRESENCE AUTO-ARM
            </span>
            <span className="text-[10px] text-txtsecondary">
              STATE: {status?.presence?.status || 'DISABLED'}
            </span>
          </div>

          <label className="flex cursor-pointer items-center justify-between font-mono text-xs text-txtprimary">
            <span>Auto ARMED when phone leaves WiFi</span>
            <input
              type="checkbox"
              checked={presenceEnabled}
              onChange={(e) => setPresenceEnabled(e.target.checked)}
              className="h-4 w-4 accent-white"
            />
          </label>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              type="text"
              value={presenceIp}
              onChange={(e) => setPresenceIp(e.target.value)}
              placeholder="Phone LAN IP (e.g. 192.168.1.25)"
              className="sm:col-span-2 border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
            />
            <input
              type="number"
              min={1}
              max={60}
              value={presenceAwayMin}
              onChange={(e) => setPresenceAwayMin(parseInt(e.target.value || '5', 10))}
              title="Minutes away before auto-arming"
              className="border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary focus:border-activeborder focus:outline-none"
            />
          </div>

          <button
            disabled={busy === 'presence'}
            onClick={savePresence}
            className="border border-activeborder bg-elevated px-3 py-1.5 font-mono text-xs text-txtprimary hover:bg-hairline"
          >
            SAVE PRESENCE CONFIG
          </button>
        </div>

        {/* YOLOv8n AI Engine + Daily Timelapse */}
        <div className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
            <span className="flex items-center gap-2">
              <Clock className="h-3.5 w-3.5" /> AI MODEL & DAILY TIMELAPSE
            </span>
            <span className="text-[10px] text-txtsecondary">
              FRAMES: {status?.timelapse_frames ?? 0}
            </span>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border border-hairline bg-void p-2.5 font-mono text-xs">
            <div className="min-w-0">
              <div className="text-txtprimary">YOLOv8n ONNX (CPU)</div>
              <div className="text-[10px] text-txtsecondary">
                {status?.yolo_ready ? 'ACTIVE — High Accuracy Person AI' : 'Using lightweight fallback'}
              </div>
            </div>
            <button
              disabled={busy === 'yolo' || status?.yolo_ready}
              onClick={downloadYolo}
              className="flex shrink-0 items-center gap-1.5 border border-activeborder bg-elevated px-2.5 py-1.5 text-[11px] text-txtprimary hover:bg-hairline disabled:opacity-40"
            >
              <Download className="h-3.5 w-3.5" />
              {status?.yolo_ready ? 'INSTALLED' : busy === 'yolo' ? 'DOWNLOADING...' : 'INSTALL (~12MB)'}
            </button>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex cursor-pointer items-center gap-2 font-mono text-xs text-txtprimary">
              <input
                type="checkbox"
                checked={timelapseEnabled}
                onChange={(e) => toggleTimelapse(e.target.checked)}
                className="h-4 w-4 accent-white"
              />
              Daily Timelapse (23:55 WIB)
            </label>
            <button
              disabled={busy === 'tl'}
              onClick={buildTimelapseNow}
              className="border border-hairline bg-void px-3 py-1.5 font-mono text-xs text-txtsecondary hover:border-activeborder hover:text-txtprimary disabled:opacity-40"
            >
              {busy === 'tl' ? 'BUILDING...' : 'BUILD NOW'}
            </button>
          </div>
        </div>
      </div>

      {/* RTSP Multi-Camera + n8n Webhook */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* RTSP IP Camera Manager */}
        <form onSubmit={addRtsp} className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex items-center gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
            <Video className="h-3.5 w-3.5" /> IP CCTV / RTSP CAMERAS
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              type="text"
              value={rtspName}
              onChange={(e) => setRtspName(e.target.value)}
              placeholder="Label (e.g. Teras)"
              className="border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
            />
            <input
              type="text"
              value={rtspUrl}
              onChange={(e) => setRtspUrl(e.target.value)}
              placeholder="rtsp://user:pass@192.168.1.50:554/stream1"
              className="sm:col-span-2 border border-hairline bg-void px-3 py-2 font-mono text-xs text-txtprimary placeholder:text-txtmuted focus:border-activeborder focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={busy === 'rtsp'}
            className="flex items-center gap-1.5 border border-activeborder bg-elevated px-3 py-1.5 font-mono text-xs text-txtprimary hover:bg-hairline"
          >
            <Plus className="h-3.5 w-3.5" /> ADD RTSP STREAM
          </button>

          {rtspCameras.length > 0 && (
            <div className="divide-y divide-hairline border border-hairline bg-void">
              {rtspCameras.map((c) => (
                <div key={c.url} className="flex items-center justify-between gap-2 px-3 py-2 font-mono text-xs">
                  <div className="min-w-0">
                    <div className="text-txtprimary truncate">{c.name}</div>
                    <div className="text-[10px] text-txtsecondary truncate">{c.url}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => removeRtsp(c.url)}
                    className="shrink-0 p-1 text-sigrec hover:bg-sigrec/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </form>

        {/* n8n & Telegram Integration */}
        <div className="border border-hairline bg-surface p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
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
              TEST ALERT
            </button>
            <button
              disabled={busy === 'flush'}
              onClick={flushClips}
              className="sm:ml-auto flex items-center gap-1.5 border border-sigwarn/50 bg-sigwarn/10 px-3 py-1.5 font-mono text-xs text-sigwarn hover:bg-sigwarn/20"
            >
              <Trash2 className="h-3.5 w-3.5" />
              FLUSH CLIPS
            </button>
          </div>
        </div>
      </div>

      {/* Change PIN/Password */}
      <form onSubmit={changePassword} className="border border-hairline bg-surface p-4 space-y-3">
        <div className="flex items-center gap-2 border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-wider">
          <KeyRound className="h-3.5 w-3.5" /> OPERATOR PIN / PASSWORD
        </div>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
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
          <button
            type="submit"
            disabled={busy === 'pw'}
            className="border border-activeborder bg-txtprimary px-4 py-2 font-mono text-xs font-bold text-void hover:bg-white/90"
          >
            UPDATE CREDENTIALS
          </button>
        </div>
      </form>

      {/* Access Audit Log (Mobile Cards + Desktop Table — Zero Clipping!) */}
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

        {/* Mobile Card View */}
        <div className="divide-y divide-hairline sm:hidden font-mono text-xs">
          {logs.length === 0 ? (
            <div className="p-6 text-center text-txtmuted">NO AUDIT ENTRIES</div>
          ) : (
            logs.map((l) => (
              <div key={l.id} className="p-3 space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={
                      l.action.includes('FAILED')
                        ? 'text-sigrec font-semibold'
                        : l.action.includes('SUCCESS')
                        ? 'text-sigarmed font-semibold'
                        : 'text-txtprimary font-semibold'
                    }
                  >
                    {l.action}
                  </span>
                  <span className="text-[10px] text-txtsecondary">{l.ip_address}</span>
                </div>
                <div className="text-[11px] text-txtprimary break-words">{l.detail}</div>
                <div className="text-[10px] text-[#B8B8B8]">
                  {l.created_at.replace('T', ' ').slice(0, 19)} WIB
                </div>
              </div>
            ))
          )}
        </div>

        {/* Desktop Table View */}
        <div className="hidden sm:block overflow-x-auto">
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
