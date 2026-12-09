import React, { useRef, useState } from 'react'
import { BoxRect, TripwireLine } from '../types'

export type DrawTool = 'roi' | 'door' | 'tripwire'

interface ZoneCanvasProps {
  tool: DrawTool
  roiBox: BoxRect
  doorBox: BoxRect
  tripwire: TripwireLine
  onChangeRoi: (b: BoxRect) => void
  onChangeDoor: (b: BoxRect) => void
  onChangeTripwire: (t: TripwireLine) => void
}

export function ZoneCanvas({
  tool,
  roiBox,
  doorBox,
  tripwire,
  onChangeRoi,
  onChangeDoor,
  onChangeTripwire,
}: ZoneCanvasProps) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const [dragStart, setDragStart] = useState<{ x: number; y: number } | null>(null)

  const getNormPos = (e: React.PointerEvent): { x: number; y: number } => {
    const rect = wrapRef.current!.getBoundingClientRect()
    const x = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    const y = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))
    return { x, y }
  }

  const handlePointerDown = (e: React.PointerEvent) => {
    e.currentTarget.setPointerCapture(e.pointerId)
    const pt = getNormPos(e)
    setDragStart(pt)
    if (tool === 'tripwire') {
      onChangeTripwire({ ...tripwire, x1: pt.x, y1: pt.y, x2: pt.x, y2: pt.y })
    }
  }

  const handlePointerMove = (e: React.PointerEvent) => {
    if (!dragStart) return
    const pt = getNormPos(e)
    if (tool === 'tripwire') {
      onChangeTripwire({
        ...tripwire,
        x1: Number(dragStart.x.toFixed(4)),
        y1: Number(dragStart.y.toFixed(4)),
        x2: Number(pt.x.toFixed(4)),
        y2: Number(pt.y.toFixed(4)),
      })
      return
    }
    const x = Math.min(dragStart.x, pt.x)
    const y = Math.min(dragStart.y, pt.y)
    const w = Math.max(0.04, Math.abs(pt.x - dragStart.x))
    const h = Math.max(0.04, Math.abs(pt.y - dragStart.y))
    const box: BoxRect = {
      x: Number(x.toFixed(4)),
      y: Number(y.toFixed(4)),
      w: Number(Math.min(1 - x, w).toFixed(4)),
      h: Number(Math.min(1 - y, h).toFixed(4)),
    }
    if (tool === 'roi') onChangeRoi(box)
    else onChangeDoor(box)
  }

  const handlePointerUp = () => {
    setDragStart(null)
  }

  return (
    <div
      ref={wrapRef}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      className="relative aspect-video w-full cursor-crosshair overflow-hidden border border-activeborder bg-void touch-none select-none"
    >
      <img
        src="/api/stream/mjpeg"
        alt="Calibration Preview"
        className="pointer-events-none h-full w-full object-contain opacity-90"
      />

      {/* SVG Interactive Overlay */}
      <svg
        viewBox="0 0 1000 562.5"
        preserveAspectRatio="none"
        className="pointer-events-none absolute inset-0 h-full w-full"
      >
        {/* Door ROI Box */}
        <rect
          x={roiBox.x * 1000}
          y={roiBox.y * 562.5}
          width={roiBox.w * 1000}
          height={roiBox.h * 562.5}
          fill="rgba(245, 245, 245, 0.06)"
          stroke={tool === 'roi' ? '#F5F5F5' : 'rgba(245,245,245,0.55)'}
          strokeWidth={tool === 'roi' ? 2.5 : 1.5}
          strokeDasharray="8 5"
        />
        <text
          x={roiBox.x * 1000 + 8}
          y={roiBox.y * 562.5 + 18}
          fill="#F5F5F5"
          fontSize="13"
          fontFamily="JetBrains Mono, monospace"
        >
          DOOR DETECTION ROI
        </text>

        {/* Door Seam Region */}
        <rect
          x={doorBox.x * 1000}
          y={doorBox.y * 562.5}
          width={doorBox.w * 1000}
          height={doorBox.h * 562.5}
          fill="rgba(245, 158, 11, 0.12)"
          stroke={tool === 'door' ? '#F59E0B' : 'rgba(245, 158, 11, 0.65)'}
          strokeWidth={tool === 'door' ? 2.5 : 1.5}
        />
        <text
          x={doorBox.x * 1000 + 6}
          y={doorBox.y * 562.5 + 18}
          fill="#F59E0B"
          fontSize="12"
          fontFamily="JetBrains Mono, monospace"
        >
          DOOR SEAM
        </text>

        {/* Tripwire Line */}
        <line
          x1={tripwire.x1 * 1000}
          y1={tripwire.y1 * 562.5}
          x2={tripwire.x2 * 1000}
          y2={tripwire.y2 * 562.5}
          stroke={tool === 'tripwire' ? '#EF4444' : 'rgba(239, 68, 68, 0.75)'}
          strokeWidth={tool === 'tripwire' ? 3 : 2}
        />
        <circle cx={tripwire.x1 * 1000} cy={tripwire.y1 * 562.5} r="5" fill="#EF4444" />
        <circle cx={tripwire.x2 * 1000} cy={tripwire.y2 * 562.5} r="5" fill="#EF4444" />
        <text
          x={((tripwire.x1 + tripwire.x2) / 2) * 1000 - 65}
          y={((tripwire.y1 + tripwire.y2) / 2) * 562.5 - 10}
          fill="#EF4444"
          fontSize="12"
          fontFamily="JetBrains Mono, monospace"
        >
          TRIPWIRE ({tripwire.direction === 'OUTSIDE_TO_INSIDE' ? 'IN ->' : '<- OUT'})
        </text>
      </svg>

      <div className="pointer-events-none absolute bottom-2 left-2 bg-void/85 border border-hairline px-2 py-1 font-mono text-[10px] text-txtsecondary">
        CLICK & DRAG ON PREVIEW TO DRAW ACTIVE ZONE ({tool.toUpperCase()})
      </div>
    </div>
  )
}
