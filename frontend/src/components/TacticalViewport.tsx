import { Maximize2, Minimize2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { TelemetryPacket } from '../types'

interface TacticalViewportProps {
  telemetry: TelemetryPacket | null
  showHud: boolean
  showScanline: boolean
}

function formatTimer(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

export function TacticalViewport({ telemetry, showHud, showScanline }: TacticalViewportProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [isFs, setIsFs] = useState(false)

  const cam = telemetry?.camera
  const vis = telemetry?.vision
  const rec = telemetry?.recorder
  const state = cam?.state || 'DISCONNECTED'
  const isLive = state === 'LIVE'

  const toggleFullscreen = () => {
    if (!containerRef.current) return
    if (!document.fullscreenElement) {
      containerRef.current.requestFullscreen().then(() => setIsFs(true)).catch(() => {})
    } else {
      document.exitFullscreen().then(() => setIsFs(false)).catch(() => {})
    }
  }

  return (
    <div
      ref={containerRef}
      className="relative aspect-video w-full overflow-hidden border border-hairline bg-void select-none"
    >
      {/* Authenticated MJPEG Live Feed */}
      <img
        src="/api/stream/mjpeg"
        alt="NOVA Sentinel Live Stream"
        className="h-full w-full object-contain bg-void"
      />

      {/* Optional Subtle CRT Scanline Layer */}
      {showScanline && <div className="crt-scanlines absolute inset-0 z-10" />}

      {/* Corner-Bracket Bounding Boxes for Detected Persons */}
      {showHud && isLive && vis && vis.detections.length > 0 && (
        <div className="pointer-events-none absolute inset-0 z-20">
          {vis.detections.map((d) => {
            const left = `${d.x1 * 100}%`
            const top = `${d.y1 * 100}%`
            const width = `${Math.max(0.01, d.x2 - d.x1) * 100}%`
            const height = `${Math.max(0.01, d.y2 - d.y1) * 100}%`
            return (
              <div
                key={d.id}
                style={{ left, top, width, height }}
                className="absolute"
              >
                {/* Tactical corner brackets */}
                <span className="absolute left-0 top-0 h-3 w-3 border-l-2 border-t-2 border-txtprimary" />
                <span className="absolute right-0 top-0 h-3 w-3 border-r-2 border-t-2 border-txtprimary" />
                <span className="absolute bottom-0 left-0 h-3 w-3 border-b-2 border-l-2 border-txtprimary" />
                <span className="absolute bottom-0 right-0 h-3 w-3 border-b-2 border-r-2 border-txtprimary" />
                <div className="absolute -top-5 left-0 bg-void/85 px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-wider text-txtprimary border border-activeborder">
                  PERSON #{d.id} {d.confidence.toFixed(2)}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Tactical HUD Overlay */}
      {showHud && (
        <div className="pointer-events-none absolute inset-0 z-20 flex flex-col justify-between p-3 sm:p-4 font-mono">
          {/* Top Row */}
          <div className="flex items-start justify-between gap-2">
            <div className="bg-void/75 border border-hairline px-2.5 py-1.5 backdrop-blur-sm">
              <div className="text-[11px] font-semibold tracking-[0.12em] text-txtprimary">
                CAM-01 // DOOR ENTRANCE
              </div>
              <div className="text-[10px] text-txtsecondary truncate max-w-[210px] sm:max-w-[320px]">
                {cam?.active_name ? `${cam.active_name} (${cam.active_device})` : state}
              </div>
            </div>

            <div className="flex items-center gap-2">
              <div className="bg-void/75 border border-hairline px-2.5 py-1.5 text-right backdrop-blur-sm">
                <div className="flex items-center justify-end gap-2 text-[11px] font-semibold">
                  {rec?.recording ? (
                    <span className="flex items-center gap-1.5 text-sigrec">
                      <span className="h-2 w-2 animate-pulse rounded-full bg-sigrec" />
                      REC {formatTimer(rec.duration_sec)}
                    </span>
                  ) : isLive ? (
                    <span className="flex items-center gap-1.5 text-sigarmed">
                      <span className="h-2 w-2 rounded-full bg-sigarmed" />
                      LIVE
                    </span>
                  ) : (
                    <span className="flex items-center gap-1.5 text-sigwarn">
                      <span className="h-2 w-2 rounded-full bg-sigwarn" />
                      {state}
                    </span>
                  )}
                  <span className="text-txtmuted">|</span>
                  <span className="text-txtsecondary">
                    {cam?.actual_fps?.toFixed(1) || '0.0'} FPS · {cam?.resolution || '720p'}
                  </span>
                </div>
                <div className="text-[10px] text-txtsecondary">
                  {telemetry?.server_time || '--:--:-- WIB'}
                </div>
              </div>

              <button
                onClick={toggleFullscreen}
                title="Toggle Fullscreen"
                className="pointer-events-auto flex h-9 w-9 items-center justify-center border border-hairline bg-void/80 text-txtsecondary transition hover:border-activeborder hover:text-txtprimary"
              >
                {isFs ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Bottom Row */}
          <div className="flex items-end justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 bg-void/75 border border-hairline px-2.5 py-1.5 text-[10px] sm:text-[11px] backdrop-blur-sm">
              <span className={vis?.mode === 'ARMED' ? 'text-sigarmed' : 'text-sigwarn'}>
                MODE: {vis?.mode || 'ARMED'}
              </span>
              <span className="text-txtmuted">·</span>
              <span className={vis?.door_state === 'OPEN' ? 'text-sigwarn font-semibold' : 'text-txtprimary'}>
                DOOR: {vis?.door_state || 'CLOSED'}
              </span>
              <span className="text-txtmuted">·</span>
              <span className="text-txtsecondary">
                AI: {vis?.motion_active ? 'TRACKING' : 'IDLE'} ({vis?.detections.length || 0})
              </span>
            </div>

            <div className="hidden sm:flex items-center gap-2 bg-void/75 border border-hairline px-2.5 py-1.5 text-[10px] text-txtsecondary backdrop-blur-sm">
              <span>
                NIGHT: {(cam?.night_boost_mode || 'auto').toUpperCase()}
                {cam?.night_boost_active ? ' [ACTIVE]' : ''}
              </span>
              <span className="text-txtmuted">·</span>
              <span>SCANLINE: {showScanline ? 'ON' : 'OFF'}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
