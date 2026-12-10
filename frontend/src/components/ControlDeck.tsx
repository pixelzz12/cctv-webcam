import {
  Camera,
  Circle,
  Eye,
  FlipHorizontal2,
  Moon,
  Power,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Square,
  Tv,
} from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { TelemetryPacket } from '../types'

interface ControlDeckProps {
  telemetry: TelemetryPacket | null
  showHud: boolean
  onToggleHud: () => void
  showScanline: boolean
  onToggleScanline: () => void
  onToast: (msg: string) => void
}

export function ControlDeck({
  telemetry,
  showHud,
  onToggleHud,
  showScanline,
  onToggleScanline,
  onToast,
}: ControlDeckProps) {
  const [busy, setBusy] = useState<string | null>(null)

  const cam = telemetry?.camera
  const vis = telemetry?.vision
  const rec = telemetry?.recorder

  const camEnabled = cam?.camera_enabled ?? true
  const mode = vis?.mode ?? 'ARMED'
  const isRec = rec?.recording ?? false
  const nbMode = cam?.night_boost_mode ?? 'auto'
  const mirrored = cam?.mirror ?? false
  const autoConnect = cam?.auto_connect ?? true
  const devices = cam?.devices ?? []

  const runAction = async (key: string, fn: () => Promise<void>) => {
    setBusy(key)
    try {
      await fn()
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Action failed')
    } finally {
      setBusy(null)
    }
  }

  const cycleNightBoost = () => {
    const order: ('off' | 'auto' | 'on')[] = ['off', 'auto', 'on']
    const next = order[(order.indexOf(nbMode) + 1) % order.length]
    runAction('nb', async () => {
      await api.post('/api/cameras/night-boost', { mode: next })
      onToast(`Night Boost: ${next.toUpperCase()}`)
    })
  }

  return (
    <div className="border border-hairline bg-surface p-3 sm:p-4 space-y-3">
      {/* Row 1: Primary Tactical Controls (2-col touch grid on mobile, flex on desktop) */}
      <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center">
        {/* Hard Privacy CAMERA ON/OFF */}
        <button
          disabled={busy === 'power'}
          onClick={() =>
            runAction('power', async () => {
              await api.post('/api/cameras/power', { enabled: !camEnabled })
              onToast(!camEnabled ? 'Camera powered ON' : 'Camera OFF (Hardware LED released)')
            })
          }
          className={`flex items-center justify-center gap-2 border px-3 py-2.5 sm:py-2 font-mono text-xs font-semibold tracking-wider transition ${
            camEnabled
              ? 'border-activeborder bg-elevated text-txtprimary hover:bg-hairline'
              : 'border-sigwarn/50 bg-sigwarn/10 text-sigwarn'
          }`}
        >
          <Power className="h-3.5 w-3.5 shrink-0" />
          <span>{camEnabled ? 'CAM ON' : 'CAM OFF'}</span>
        </button>

        {/* Segmented ARMED | DISARMED */}
        <div className="col-span-2 sm:col-span-1 grid grid-cols-2 border border-hairline bg-void p-0.5 font-mono text-xs">
          <button
            disabled={busy === 'mode'}
            onClick={() =>
              runAction('mode', async () => {
                await api.post('/api/cameras/mode', { mode: 'ARMED' })
                onToast('System ARMED')
              })
            }
            className={`flex items-center justify-center gap-1.5 px-2.5 py-2 sm:py-1.5 transition ${
              mode === 'ARMED'
                ? 'bg-sigarmed/15 text-sigarmed border border-sigarmed/40'
                : 'text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
            ARMED
          </button>
          <button
            disabled={busy === 'mode'}
            onClick={() =>
              runAction('mode', async () => {
                await api.post('/api/cameras/mode', { mode: 'DISARMED' })
                onToast('System DISARMED')
              })
            }
            className={`flex items-center justify-center gap-1.5 px-2.5 py-2 sm:py-1.5 transition ${
              mode === 'DISARMED'
                ? 'bg-sigwarn/15 text-sigwarn border border-sigwarn/40'
                : 'text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
            DISARMED
          </button>
        </div>

        {/* Manual REC / STOP */}
        <button
          disabled={busy === 'rec' || (!isRec && cam?.state !== 'LIVE')}
          onClick={() =>
            runAction('rec', async () => {
              if (isRec) {
                await api.post('/api/cameras/record/stop')
                onToast('Recording finalized & saved')
              } else {
                await api.post('/api/cameras/record/start')
                onToast('Manual recording started')
              }
            })
          }
          className={`flex items-center justify-center gap-2 border px-3 py-2.5 sm:py-2 font-mono text-xs font-semibold tracking-wider transition disabled:opacity-40 ${
            isRec
              ? 'border-sigrec bg-sigrec/15 text-sigrec'
              : 'border-hairline bg-elevated text-txtprimary hover:border-activeborder'
          }`}
        >
          {isRec ? (
            <Square className="h-3.5 w-3.5 shrink-0 fill-current" />
          ) : (
            <Circle className="h-3.5 w-3.5 shrink-0 fill-sigrec text-sigrec" />
          )}
          <span>{isRec ? 'STOP REC' : 'REC'}</span>
        </button>

        {/* Instant HD Snapshot */}
        <button
          disabled={busy === 'snap'}
          onClick={() =>
            runAction('snap', async () => {
              await api.post('/api/cameras/snapshot')
              onToast('HD snapshot saved to gallery')
            })
          }
          className="flex items-center justify-center gap-2 border border-hairline bg-elevated px-3 py-2.5 sm:py-2 font-mono text-xs tracking-wider text-txtprimary transition hover:border-activeborder disabled:opacity-40"
        >
          <Camera className="h-3.5 w-3.5 shrink-0" />
          SNAP
        </button>

        <div className="hidden lg:block lg:flex-1" />

        {/* Visual Enhancers & HUD Toggles */}
        <div className="col-span-2 grid grid-cols-4 gap-1.5 sm:col-span-1 sm:flex sm:items-center sm:gap-1.5">
          <button
            onClick={cycleNightBoost}
            className={`flex items-center justify-center gap-1 border px-2 py-2 font-mono text-[10px] sm:text-[11px] transition ${
              nbMode !== 'off'
                ? 'border-activeborder bg-elevated text-txtprimary'
                : 'border-hairline text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <Moon className="h-3.5 w-3.5 shrink-0" />
            <span className="truncate">{nbMode.toUpperCase()}</span>
          </button>

          <button
            disabled={busy === 'mirror'}
            onClick={() =>
              runAction('mirror', async () => {
                await api.post('/api/cameras/mirror', { enabled: !mirrored })
                onToast(`Camera Mirror: ${!mirrored ? 'ON' : 'OFF'}`)
              })
            }
            className={`flex items-center justify-center gap-1 border px-2 py-2 font-mono text-[10px] sm:text-[11px] transition ${
              mirrored
                ? 'border-activeborder bg-elevated text-txtprimary'
                : 'border-hairline text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <FlipHorizontal2 className="h-3.5 w-3.5 shrink-0" />
            <span>MIRROR</span>
          </button>

          <button
            onClick={onToggleHud}
            className={`flex items-center justify-center gap-1 border px-2 py-2 font-mono text-[10px] sm:text-[11px] transition ${
              showHud
                ? 'border-activeborder bg-elevated text-txtprimary'
                : 'border-hairline text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <Eye className="h-3.5 w-3.5 shrink-0" />
            HUD
          </button>

          <button
            onClick={onToggleScanline}
            className={`flex items-center justify-center gap-1 border px-2 py-2 font-mono text-[10px] sm:text-[11px] transition ${
              showScanline
                ? 'border-activeborder bg-elevated text-txtprimary'
                : 'border-hairline text-txtsecondary hover:text-txtprimary'
            }`}
          >
            <Tv className="h-3.5 w-3.5 shrink-0" />
            CRT
          </button>
        </div>
      </div>

      {/* Row 2: Camera Selector (USB + RTSP) & Hot-Plug Bar */}
      <div className="flex flex-col gap-2 border-t border-hairline pt-3 sm:flex-row sm:flex-wrap sm:items-center">
        <div className="flex w-full items-center gap-2 sm:w-auto sm:flex-1">
          <span className="hidden sm:inline font-mono text-[11px] uppercase tracking-wider text-txtsecondary">
            INPUT:
          </span>

          <select
            value={cam?.active_device || cam?.preferred_device || ''}
            onChange={(e) => {
              const dev = e.target.value
              const found = devices.find((d) => d.device === dev)
              runAction('select', async () => {
                await api.post('/api/cameras/select', {
                  device: dev,
                  name: found?.name || '',
                })
                onToast(`Selected camera: ${found?.name || dev}`)
              })
            }}
            className="min-w-0 flex-1 border border-hairline bg-void px-2.5 py-2 sm:py-1.5 font-mono text-xs text-txtprimary focus:border-activeborder focus:outline-none"
          >
            {devices.length === 0 ? (
              <option value="">No USB / RTSP camera detected</option>
            ) : (
              devices.map((d) => (
                <option key={d.device} value={d.device}>
                  {d.name} ({d.device})
                </option>
              ))
            )}
          </select>

          <button
            disabled={busy === 'refresh'}
            onClick={() =>
              runAction('refresh', async () => {
                const res = await api.get<{ devices: unknown[] }>('/api/cameras?refresh=true')
                onToast(`Device scan complete (${res.devices.length} found)`)
              })
            }
            className="flex shrink-0 items-center gap-1.5 border border-hairline bg-void px-2.5 py-2 sm:py-1.5 font-mono text-xs text-txtsecondary transition hover:border-activeborder hover:text-txtprimary"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy === 'refresh' ? 'animate-spin' : ''}`} />
            <span className="hidden sm:inline">REFRESH</span>
          </button>
        </div>

        <label className="flex cursor-pointer items-center gap-2 font-mono text-[11px] sm:text-xs text-txtsecondary sm:ml-auto">
          <input
            type="checkbox"
            checked={autoConnect}
            onChange={(e) =>
              runAction('autoconn', async () => {
                await api.post('/api/cameras/select', { auto_connect: e.target.checked })
                onToast(`USB Auto-Connect: ${e.target.checked ? 'ON' : 'OFF'}`)
              })
            }
            className="h-4 w-4 sm:h-3.5 sm:w-3.5 accent-white"
          />
          AUTO-CONNECT HOT-PLUG
        </label>
      </div>
    </div>
  )
}
