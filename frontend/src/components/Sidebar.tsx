import { Crosshair, Film, LogOut, Radio, Shield } from 'lucide-react'
import { TelemetryPacket } from '../types'

export type NavTab = 'monitor' | 'gallery' | 'calibration' | 'system'

interface SidebarProps {
  active: NavTab
  onChange: (tab: NavTab) => void
  onLogout: () => void
  telemetry: TelemetryPacket | null
  wsConnected: boolean
}

const ITEMS: { id: NavTab; label: string; shortLabel: string; icon: typeof Radio }[] = [
  { id: 'monitor', label: 'LIVE MONITOR', shortLabel: 'LIVE', icon: Radio },
  { id: 'gallery', label: 'RECORDINGS', shortLabel: 'CLIPS', icon: Film },
  { id: 'calibration', label: 'CALIBRATION', shortLabel: 'ZONES', icon: Crosshair },
  { id: 'system', label: 'SYSTEM & AUDIT', shortLabel: 'SYS', icon: Shield },
]

export function Sidebar({ active, onChange, onLogout, telemetry, wsConnected }: SidebarProps) {
  const mode = telemetry?.vision.mode || 'ARMED'
  const camState = telemetry?.camera.state || 'DISCONNECTED'
  const rec = telemetry?.recorder.recording || false

  return (
    <>
      {/* Desktop Top/Left Header Bar */}
      <header className="sticky top-0 z-30 border-b border-hairline bg-void/95 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1600px] items-center justify-between px-4">
          <div className="flex items-center gap-3">
            <div className="flex h-7 w-7 items-center justify-center border border-activeborder bg-surface font-mono text-xs font-bold tracking-tighter text-txtprimary">
              NS
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-sm font-semibold tracking-[0.14em] text-txtprimary">
                  NOVA SENTINEL
                </span>
                <span className="hidden border border-hairline px-1.5 py-0.5 font-mono text-[10px] text-txtsecondary sm:inline">
                  v1.0
                </span>
              </div>
              <div className="hidden font-mono text-[10px] tracking-wider text-txtmuted sm:block">
                MONOCHROME TACTICAL SURVEILLANCE
              </div>
            </div>
          </div>

          {/* Desktop Navigation Tabs */}
          <nav className="hidden items-center gap-1 md:flex">
            {ITEMS.map((item) => {
              const Icon = item.icon
              const isActive = active === item.id
              return (
                <button
                  key={item.id}
                  onClick={() => onChange(item.id)}
                  className={`flex items-center gap-2 border px-3 py-1.5 font-mono text-xs tracking-wider transition ${
                    isActive
                      ? 'border-activeborder bg-elevated text-txtprimary'
                      : 'border-transparent text-txtsecondary hover:border-hairline hover:text-txtprimary'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {item.label}
                </button>
              )
            })}
          </nav>

          {/* Right Status Pills & Logout */}
          <div className="flex items-center gap-2.5">
            {rec && (
              <span className="flex items-center gap-1.5 border border-sigrec/50 bg-sigrec/10 px-2 py-1 font-mono text-[11px] font-semibold text-sigrec">
                <span className="h-2 w-2 animate-pulse rounded-full bg-sigrec" />
                REC
              </span>
            )}
            <span
              className={`hidden items-center gap-1.5 border px-2 py-1 font-mono text-[11px] sm:flex ${
                mode === 'ARMED'
                  ? 'border-sigarmed/40 text-sigarmed'
                  : 'border-sigwarn/40 text-sigwarn'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  mode === 'ARMED' ? 'bg-sigarmed' : 'bg-sigwarn'
                }`}
              />
              {mode}
            </span>
            <span
              className="hidden border border-hairline px-2 py-1 font-mono text-[11px] text-txtsecondary lg:inline"
              title="WebSocket Telemetry Link"
            >
              {wsConnected ? camState : 'SYNC...'}
            </span>
            <button
              onClick={onLogout}
              title="Sign Out"
              className="flex items-center gap-1.5 border border-hairline px-2.5 py-1.5 font-mono text-xs text-txtsecondary transition hover:border-activeborder hover:text-txtprimary"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">EXIT</span>
            </button>
          </div>
        </div>
      </header>

      {/* Mobile Bottom Navigation */}
      <nav className="fixed bottom-0 left-0 right-0 z-30 grid grid-cols-4 border-t border-hairline bg-void/95 backdrop-blur md:hidden">
        {ITEMS.map((item) => {
          const Icon = item.icon
          const isActive = active === item.id
          return (
            <button
              key={item.id}
              onClick={() => onChange(item.id)}
              className={`flex flex-col items-center justify-center gap-1 py-2.5 font-mono text-[10px] tracking-wider ${
                isActive ? 'bg-elevated text-txtprimary' : 'text-txtsecondary'
              }`}
            >
              <Icon className="h-4 w-4" />
              {item.shortLabel}
            </button>
          )
        })}
      </nav>
    </>
  )
}
