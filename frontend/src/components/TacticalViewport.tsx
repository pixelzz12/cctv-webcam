import { Maximize2, Minimize2, ZoomIn, ZoomOut } from 'lucide-react'
import React, { useRef, useState } from 'react'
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
  const [zoom, setZoom] = useState<number>(1)
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 0, y: 0 })
  const dragRef = useRef<{ x: number; y: number; px: number; py: number } | null>(null)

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

  const cycleZoom = (delta: number) => {
    setZoom((prev) => {
      const next = Math.max(1, Math.min(4, prev + delta))
      if (next === 1) setPan({ x: 0, y: 0 })
      return next
    })
  }

  const onPointerDown = (e: React.PointerEvent) => {
    if (zoom <= 1) return
    e.currentTarget.setPointerCapture(e.pointerId)
    dragRef.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y }
  }

  const onPointerMove = (e: React.PointerEvent) => {
    if (!dragRef.current || zoom <= 1) return
    const dx = e.clientX - dragRef.current.x
    const dy = e.clientY - dragRef.current.y
    const limit = (zoom - 1) * 140
    setPan({
      x: Math.max(-limit, Math.min(limit, dragRef.current.px + dx)),
      y: Math.max(-limit, Math.min(limit, dragRef.current.py + dy)),
    })
  }

  const onPointerUp = () => {
    dragRef.current = null
  }

  return (
    <div
      ref={containerRef}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      className={`relative aspect-video w-full overflow-hidden border border-hairline bg-void select-none touch-none ${
        zoom > 1 ? 'cursor-grab active:cursor-grabbing' : ''
      }`}
    >
      {/* Zoomable Video + Bounding Box Stage */}
      <div
        className="relative h-full w-full transition-transform duration-100 ease-out"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: 'center center',
        }}
      >
        <img
          src="/api/stream/mjpeg"
          alt="NOVA Sentinel Live Stream"
          draggable={false}
          className="h-full w-full object-contain bg-void"
        />

        {/* Person Corner-Bracket Bounding Boxes */}
        {showHud && isLive && vis && vis.detections.length > 0 && (
          <div className="pointer-events-none absolute inset-0 z-20">
            {vis.detections.map((d) => {
              const left = `${d.x1 * 100}%`
              const top = `${d.y1 * 100}%`
              const width = `${Math.max(0.01, d.x2 - d.x1) * 100}%`
              const height = `${Math.max(0.01, d.y2 - d.y1) * 100}%`
              return (
                <div key={d.id} style={{ left, top, width, height }} className="absolute">
                  <span className="absolute left-0 top-0 h-2.5 w-2.5 border-l-2 border-t-2 border-txtprimary" />
                  <span className="absolute right-0 top-0 h-2.5 w-2.5 border-r-2 border-t-2 border-txtprimary" />
                  <span className="absolute bottom-0 left-0 h-2.5 w-2.5 border-b-2 border-l-2 border-txtprimary" />
                  <span className="absolute bottom-0 right-0 h-2.5 w-2.5 border-b-2 border-r-2 border-txtprimary" />
                  <div className="absolute -top-5 left-0 whitespace-nowrap border border-activeborder bg-void/85 px-1 py-0.5 font-mono text-[9px] sm:text-[10px] font-semibold tracking-wider text-txtprimary">
                    PERSON #{d.id} {d.confidence.toFixed(2)}
                  </div>
                </div>
              )
            })}
          </div>
        )}

        {/* Light / Flashlight Source Hotspots */}
        {showHud && isLive && vis?.light_hotspots && vis.light_hotspots.length > 0 && (
          <div className="pointer-events-none absolute inset-0 z-20">
            {vis.light_hotspots.map((h, idx) => (
              <div
                key={idx}
                style={{
                  left: `${h.x1 * 100}%`,
                  top: `${h.y1 * 100}%`,
                  width: `${Math.max(0.02, h.x2 - h.x1) * 100}%`,
                  height: `${Math.max(0.02, h.y2 - h.y1) * 100}%`,
                }}
                className="absolute border border-dashed border-sigwarn/80"
              >
                <div className="absolute -top-4 left-0 whitespace-nowrap bg-void/85 px-1 font-mono text-[8px] text-sigwarn">
                  LIGHT
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Optional Subtle CRT Scanline Layer */}
      {showScanline && <div className="crt-scanlines absolute inset-0 z-10" />}

      {/* Responsive Tactical HUD Overlay (Mobile-Safe, Zero Clipping) */}
      {showHud && (
        <div className="pointer-events-none absolute inset-0 z-20 flex flex-col justify-between p-2 sm:p-3.5 font-mono">
          {/* Top Row */}
          <div className="flex items-start justify-between gap-1.5 min-w-0">
            <div className="min-w-0 max-w-[52%] sm:max-w-[340px] border border-hairline bg-void/75 px-2 py-1 sm:px-2.5 sm:py-1.5 backdrop-blur-sm">
              <div className="truncate text-[10px] sm:text-[11px] font-semibold tracking-[0.1em] text-txtprimary">
                CAM-01 // DOOR
              </div>
              <div className="truncate text-[9px] sm:text-[10px] text-txtsecondary">
                {cam?.active_name ? cam.active_name : state}
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1 sm:gap-1.5">
              <div className="border border-hairline bg-void/75 px-2 py-1 sm:px-2.5 sm:py-1.5 text-right backdrop-blur-sm">
                <div className="flex items-center justify-end gap-1.5 text-[10px] sm:text-[11px] font-semibold">
                  {rec?.recording ? (
                    <span className="flex items-center gap-1 text-sigrec">
                      <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-sigrec" />
                      REC {formatTimer(rec.duration_sec)}
                    </span>
                  ) : isLive ? (
                    <span className="flex items-center gap-1 text-sigarmed">
                      <span className="h-1.5 w-1.5 rounded-full bg-sigarmed" />
                      LIVE
                    </span>
                  ) : (
                    <span className="flex items-center gap-1 text-sigwarn">
                      <span className="h-1.5 w-1.5 rounded-full bg-sigwarn" />
                      {state}
                    </span>
                  )}
                  <span className="hidden sm:inline text-txtmuted">|</span>
                  <span className="hidden sm:inline text-txtsecondary">
                    {cam?.actual_fps?.toFixed(1) || '0.0'} FPS
                  </span>
                </div>
                <div className="text-[9px] sm:text-[10px] text-txtsecondary">
                  {(telemetry?.server_time || '--:--:--').split(' ').slice(-2).join(' ')}
                </div>
              </div>

              {/* Digital Zoom Controls */}
              <div className="pointer-events-auto flex items-center border border-hairline bg-void/80">
                <button
                  onClick={() => cycleZoom(-1)}
                  disabled={zoom <= 1}
                  title="Zoom Out"
                  className="flex h-7 w-7 sm:h-8 sm:w-8 items-center justify-center text-txtsecondary hover:text-txtprimary disabled:opacity-30"
                >
                  <ZoomOut className="h-3.5 w-3.5" />
                </button>
                <span className="px-1 text-[10px] text-txtprimary">{zoom}x</span>
                <button
                  onClick={() => cycleZoom(1)}
                  disabled={zoom >= 4}
                  title="Zoom In (up to 4x)"
                  className="flex h-7 w-7 sm:h-8 sm:w-8 items-center justify-center text-txtsecondary hover:text-txtprimary disabled:opacity-30"
                >
                  <ZoomIn className="h-3.5 w-3.5" />
                </button>
              </div>

              <button
                onClick={toggleFullscreen}
                title="Toggle Fullscreen"
                className="pointer-events-auto flex h-7 w-7 sm:h-8 sm:w-8 items-center justify-center border border-hairline bg-void/80 text-txtsecondary transition hover:border-activeborder hover:text-txtprimary"
              >
                {isFs ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>

          {/* Bottom Row */}
          <div className="flex items-end justify-between gap-1.5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 border border-hairline bg-void/75 px-2 py-1 sm:px-2.5 sm:py-1.5 text-[9px] sm:text-[11px] backdrop-blur-sm">
              <span className={vis?.mode === 'ARMED' ? 'text-sigarmed' : 'text-sigwarn'}>
                {vis?.mode || 'ARMED'}
              </span>
              <span className="text-txtmuted">·</span>
              <span className={vis?.door_state === 'OPEN' ? 'text-sigwarn font-semibold' : 'text-txtprimary'}>
                DOOR:{vis?.door_state || 'CLOSED'}
              </span>
              <span className="text-txtmuted">·</span>
              <span className={vis?.light_state === 'DARK' ? 'text-sigwarn' : 'text-txtsecondary'}>
                LIGHT:{vis?.light_state || '--'}
              </span>
              <span className="hidden sm:inline text-txtmuted">·</span>
              <span className="hidden sm:inline text-txtsecondary">
                AI:{vis?.motion_active ? 'TRACK' : 'IDLE'} ({vis?.detections.length || 0})
              </span>
            </div>

            <div className="hidden md:flex items-center gap-2 border border-hairline bg-void/75 px-2.5 py-1.5 text-[10px] text-txtsecondary backdrop-blur-sm">
              <span>
                NIGHT: {(cam?.night_boost_mode || 'auto').toUpperCase()}
                {cam?.night_boost_active ? ' [ON]' : ''}
              </span>
              {cam?.mirror && (
                <>
                  <span className="text-txtmuted">·</span>
                  <span className="text-txtprimary">MIRROR</span>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
