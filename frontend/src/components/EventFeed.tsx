import { SentinelEvent } from '../types'

interface EventFeedProps {
  events: SentinelEvent[]
}

function badgeColor(type: string): string {
  if (type.includes('PERSON')) return 'text-sigrec border-sigrec/40'
  if (type.includes('DOOR_OPEN')) return 'text-sigwarn border-sigwarn/40'
  if (type.includes('CONNECTED') || type.includes('POWER_ON')) return 'text-sigarmed border-sigarmed/40'
  return 'text-txtsecondary border-hairline'
}

function formatTime(iso: string): string {
  if (!iso) return '--:--'
  const parts = iso.split('T')
  if (parts.length < 2) return iso
  return parts[1].slice(0, 8)
}

export function EventFeed({ events }: EventFeedProps) {
  return (
    <div className="flex h-full flex-col border border-hairline bg-surface">
      <div className="flex items-center justify-between border-b border-hairline px-3.5 py-2.5">
        <span className="font-mono text-xs font-semibold tracking-[0.12em] text-txtprimary">
          LIVE EVENT FEED
        </span>
        <span className="font-mono text-[10px] text-txtsecondary">
          LAST {Math.min(events.length, 15)} EVENTS
        </span>
      </div>

      <div className="divide-y divide-hairline overflow-y-auto max-h-[420px] lg:max-h-[600px]">
        {events.length === 0 ? (
          <div className="p-6 text-center font-mono text-xs text-txtmuted">
            NO EVENTS RECORDED YET
          </div>
        ) : (
          events.slice(0, 15).map((ev) => (
            <div key={ev.id} className="px-3.5 py-2.5 transition hover:bg-elevated/60">
              <div className="flex items-center justify-between gap-2">
                <span
                  className={`border px-1.5 py-0.5 font-mono text-[10px] tracking-wider ${badgeColor(
                    ev.type
                  )}`}
                >
                  {ev.type}
                </span>
                <span className="font-mono text-[11px] font-medium text-[#B8B8B8]">
                  {formatTime(ev.created_at)} WIB
                </span>
              </div>
              <p className="mt-1.5 text-xs text-txtprimary leading-snug">{ev.label}</p>
            </div>
          ))
        )}
      </div>
    </div>
  )
}
