import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { SentinelEvent, TelemetryPacket } from '../types'

export function useSentinelWS(enabled: boolean) {
  const [telemetry, setTelemetry] = useState<TelemetryPacket | null>(null)
  const [events, setEvents] = useState<SentinelEvent[]>([])
  const [connected, setConnected] = useState(false)
  const wsRef = useRef<WebSocket | null>(null)
  const retryTimer = useRef<number | null>(null)

  useEffect(() => {
    if (!enabled) return
    let cancelled = false

    // Load initial recent events
    api
      .get<{ events: SentinelEvent[] }>('/api/system/events?limit=25')
      .then((res) => {
        if (!cancelled) setEvents(res.events || [])
      })
      .catch(() => {})

    const connect = () => {
      if (cancelled) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/telemetry`)
      wsRef.current = ws

      ws.onopen = () => {
        if (!cancelled) setConnected(true)
      }

      ws.onmessage = (ev) => {
        if (cancelled) return
        try {
          const msg = JSON.parse(ev.data)
          if (msg.type === 'telemetry') {
            setTelemetry(msg as TelemetryPacket)
          } else if (msg.type === 'event' && msg.event) {
            setEvents((prev) => [msg.event as SentinelEvent, ...prev.slice(0, 29)])
          }
        } catch {
          // ignore
        }
      }

      ws.onclose = () => {
        if (!cancelled) {
          setConnected(false)
          retryTimer.current = window.setTimeout(connect, 2500)
        }
      }

      ws.onerror = () => {
        ws.close()
      }
    }

    connect()

    return () => {
      cancelled = true
      if (retryTimer.current) window.clearTimeout(retryTimer.current)
      wsRef.current?.close()
    }
  }, [enabled])

  return { telemetry, events, connected }
}
