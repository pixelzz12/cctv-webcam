import { useState } from 'react'
import { ControlDeck } from '../components/ControlDeck'
import { EventFeed } from '../components/EventFeed'
import { TacticalViewport } from '../components/TacticalViewport'
import { SentinelEvent, TelemetryPacket } from '../types'

interface MonitorPageProps {
  telemetry: TelemetryPacket | null
  events: SentinelEvent[]
  onToast: (msg: string) => void
}

export function MonitorPage({ telemetry, events, onToast }: MonitorPageProps) {
  const [showHud, setShowHud] = useState(true)
  const [showScanline, setShowScanline] = useState(false)

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      <div className="space-y-4 lg:col-span-8 xl:col-span-9">
        <TacticalViewport
          telemetry={telemetry}
          showHud={showHud}
          showScanline={showScanline}
        />
        <ControlDeck
          telemetry={telemetry}
          showHud={showHud}
          onToggleHud={() => setShowHud((v) => !v)}
          showScanline={showScanline}
          onToggleScanline={() => setShowScanline((v) => !v)}
          onToast={onToast}
        />
      </div>

      <div className="lg:col-span-4 xl:col-span-3">
        <EventFeed events={events} />
      </div>
    </div>
  )
}
