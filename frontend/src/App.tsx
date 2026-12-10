import { useCallback, useState } from 'react'
import { NavTab, Sidebar } from './components/Sidebar'
import { useAuth } from './hooks/useAuth'
import { useSentinelWS } from './hooks/useSentinelWS'
import { CalibrationPage } from './pages/CalibrationPage'
import { GalleryPage } from './pages/GalleryPage'
import { LoginPage } from './pages/LoginPage'
import { MonitorPage } from './pages/MonitorPage'
import { SystemPage } from './pages/SystemPage'

export default function App() {
  const { authenticated, loading, login, logout } = useAuth()
  const { telemetry, events, connected } = useSentinelWS(authenticated)
  const [tab, setTab] = useState<NavTab>('monitor')
  const [toast, setToast] = useState<string | null>(null)

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    window.setTimeout(() => {
      setToast((cur) => (cur === msg ? null : cur))
    }, 3200)
  }, [])

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-void font-mono text-xs tracking-widest text-txtsecondary">
        INITIALIZING NOVA SENTINEL...
      </div>
    )
  }

  if (!authenticated) {
    return <LoginPage onLogin={login} />
  }

  return (
    <div className="min-h-screen overflow-x-hidden bg-void pb-20 md:pb-8">
      <Sidebar
        active={tab}
        onChange={setTab}
        onLogout={logout}
        telemetry={telemetry}
        wsConnected={connected}
      />

      <main className="mx-auto max-w-[1600px] p-3 sm:p-4 lg:p-5">
        {tab === 'monitor' && (
          <MonitorPage telemetry={telemetry} events={events} onToast={showToast} />
        )}
        {tab === 'gallery' && <GalleryPage onToast={showToast} />}
        {tab === 'calibration' && <CalibrationPage telemetry={telemetry} onToast={showToast} />}
        {tab === 'system' && <SystemPage onToast={showToast} />}
      </main>

      {toast && (
        <div className="fixed bottom-16 right-4 z-50 border border-activeborder bg-elevated px-4 py-2.5 font-mono text-xs text-txtprimary shadow-2xl md:bottom-5">
          {toast}
        </div>
      )}
    </div>
  )
}
