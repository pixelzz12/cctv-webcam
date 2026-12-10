import { ArrowLeftRight, CheckCircle2, DoorClosed, Save } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { DrawTool, ZoneCanvas } from '../components/ZoneCanvas'
import { TelemetryPacket, ZoneConfig } from '../types'

interface CalibrationPageProps {
  telemetry: TelemetryPacket | null
  onToast: (msg: string) => void
}

export function CalibrationPage({ telemetry, onToast }: CalibrationPageProps) {
  const [tool, setTool] = useState<DrawTool>('roi')
  const [cfg, setCfg] = useState<ZoneConfig | null>(null)
  const [saving, setSaving] = useState(false)
  const [calibrating, setCalibrating] = useState(false)

  useEffect(() => {
    api
      .get<ZoneConfig>('/api/zones/config')
      .then((res) => setCfg(res))
      .catch((e) => onToast(e instanceof Error ? e.message : 'Failed to load zone config'))
  }, [onToast])

  if (!cfg) {
    return (
      <div className="border border-hairline bg-surface p-10 text-center font-mono text-xs text-txtmuted">
        LOADING CALIBRATION PARAMETERS...
      </div>
    )
  }

  const saveConfig = async () => {
    setSaving(true)
    try {
      await api.post('/api/zones/config', {
        roi_box: cfg.roi_box,
        door_box: cfg.door_box,
        tripwire: cfg.tripwire,
        motion_sensitivity: cfg.motion_sensitivity,
        ai_confidence: cfg.ai_confidence,
        door_threshold: cfg.door_threshold,
        alert_cooldown_sec: cfg.alert_cooldown_sec,
        resolution: cfg.resolution,
        fps: cfg.fps,
        light_tracking_enabled: cfg.light_tracking_enabled ?? true,
      })
      onToast('Calibration zones & detection settings saved')
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  const calibrateDoor = async () => {
    setCalibrating(true)
    try {
      await api.post('/api/zones/door-baseline')
      setCfg({ ...cfg, door_calibrated: true })
      onToast('Door CLOSED baseline calibrated successfully')
    } catch (e: unknown) {
      onToast(e instanceof Error ? e.message : 'Calibration failed (is camera LIVE?)')
    } finally {
      setCalibrating(false)
    }
  }

  const isLive = telemetry?.camera.state === 'LIVE'

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Left Interactive Canvas */}
      <div className="space-y-3 lg:col-span-8">
        <div className="flex flex-wrap items-center justify-between gap-2 border border-hairline bg-surface p-3">
          <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
            <button
              onClick={() => setTool('roi')}
              className={`border px-3 py-1.5 transition ${
                tool === 'roi'
                  ? 'border-txtprimary bg-elevated text-txtprimary'
                  : 'border-hairline text-txtsecondary hover:text-txtprimary'
              }`}
            >
              1. DOOR ROI BOX
            </button>
            <button
              onClick={() => setTool('door')}
              className={`border px-3 py-1.5 transition ${
                tool === 'door'
                  ? 'border-sigwarn bg-sigwarn/10 text-sigwarn'
                  : 'border-hairline text-txtsecondary hover:text-txtprimary'
              }`}
            >
              2. DOOR SEAM
            </button>
            <button
              onClick={() => setTool('tripwire')}
              className={`border px-3 py-1.5 transition ${
                tool === 'tripwire'
                  ? 'border-sigrec bg-sigrec/10 text-sigrec'
                  : 'border-hairline text-txtsecondary hover:text-txtprimary'
              }`}
            >
              3. TRIPWIRE LINE
            </button>
          </div>

          <button
            onClick={() =>
              setCfg({
                ...cfg,
                tripwire: {
                  ...cfg.tripwire,
                  direction:
                    cfg.tripwire.direction === 'OUTSIDE_TO_INSIDE'
                      ? 'INSIDE_TO_OUTSIDE'
                      : 'OUTSIDE_TO_INSIDE',
                },
              })
            }
            className="flex items-center gap-1.5 border border-hairline bg-void px-2.5 py-1.5 font-mono text-[11px] text-txtsecondary hover:border-activeborder hover:text-txtprimary"
          >
            <ArrowLeftRight className="h-3.5 w-3.5" />
            FLIP DIRECTION
          </button>
        </div>

        <ZoneCanvas
          tool={tool}
          roiBox={cfg.roi_box}
          doorBox={cfg.door_box}
          tripwire={cfg.tripwire}
          onChangeRoi={(roi_box) => setCfg({ ...cfg, roi_box })}
          onChangeDoor={(door_box) => setCfg({ ...cfg, door_box })}
          onChangeTripwire={(tripwire) => setCfg({ ...cfg, tripwire })}
        />

        {/* 1-Click Door Baseline */}
        <div className="flex flex-wrap items-center justify-between gap-3 border border-hairline bg-surface p-4">
          <div>
            <div className="flex items-center gap-2 font-mono text-xs font-semibold text-txtprimary">
              <DoorClosed className="h-4 w-4 text-sigwarn" />
              DOOR CLOSED BASELINE CALIBRATION
              {cfg.door_calibrated && (
                <span className="flex items-center gap-1 border border-sigarmed/40 px-1.5 py-0.5 text-[10px] text-sigarmed">
                  <CheckCircle2 className="h-3 w-3" /> CALIBRATED
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-txtsecondary">
              Ensure the door is fully closed and clear, then capture the seam reference frame.
            </p>
          </div>
          <button
            disabled={calibrating || !isLive}
            onClick={calibrateDoor}
            className="border border-sigwarn/60 bg-sigwarn/15 px-4 py-2 font-mono text-xs font-semibold text-sigwarn transition hover:bg-sigwarn/25 disabled:opacity-40"
          >
            {calibrating ? 'CAPTURING...' : 'SET DOOR CLOSED BASELINE'}
          </button>
        </div>
      </div>

      {/* Right Parameter Sliders */}
      <div className="space-y-4 border border-hairline bg-surface p-4 lg:col-span-4">
        <div className="border-b border-hairline pb-2 font-mono text-xs font-semibold tracking-[0.12em]">
          DETECTION & STREAM PARAMETERS
        </div>

        <div className="space-y-4 font-mono text-xs">
          <div>
            <div className="flex justify-between text-txtsecondary">
              <span>MOTION SENSITIVITY</span>
              <span className="text-txtprimary">{Math.round(cfg.motion_sensitivity * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.1}
              max={0.95}
              step={0.05}
              value={cfg.motion_sensitivity}
              onChange={(e) => setCfg({ ...cfg, motion_sensitivity: parseFloat(e.target.value) })}
              className="mt-1.5 w-full accent-white"
            />
          </div>

          <div>
            <div className="flex justify-between text-txtsecondary">
              <span>AI PERSON CONFIDENCE</span>
              <span className="text-txtprimary">{Math.round(cfg.ai_confidence * 100)}%</span>
            </div>
            <input
              type="range"
              min={0.3}
              max={0.9}
              step={0.05}
              value={cfg.ai_confidence}
              onChange={(e) => setCfg({ ...cfg, ai_confidence: parseFloat(e.target.value) })}
              className="mt-1.5 w-full accent-white"
            />
          </div>

          <div>
            <div className="flex justify-between text-txtsecondary">
              <span>DOOR OPEN THRESHOLD</span>
              <span className="text-txtprimary">{cfg.door_threshold.toFixed(2)}</span>
            </div>
            <input
              type="range"
              min={0.08}
              max={0.45}
              step={0.01}
              value={cfg.door_threshold}
              onChange={(e) => setCfg({ ...cfg, door_threshold: parseFloat(e.target.value) })}
              className="mt-1.5 w-full accent-white"
            />
          </div>

          <div>
            <label className="block text-txtsecondary">TELEGRAM ALERT COOLDOWN (SEC)</label>
            <input
              type="number"
              min={5}
              max={600}
              value={cfg.alert_cooldown_sec}
              onChange={(e) =>
                setCfg({ ...cfg, alert_cooldown_sec: Math.max(5, parseInt(e.target.value || '45', 10)) })
              }
              className="mt-1.5 w-full border border-hairline bg-void px-3 py-2 text-txtprimary focus:border-activeborder focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-txtsecondary">RESOLUTION</label>
              <select
                value={cfg.resolution}
                onChange={(e) => setCfg({ ...cfg, resolution: e.target.value })}
                className="mt-1.5 w-full border border-hairline bg-void px-2.5 py-2 text-txtprimary focus:border-activeborder focus:outline-none"
              >
                <option value="1280x720">1280x720 (720p)</option>
                <option value="960x540">960x540</option>
                <option value="640x480">640x480 (SD)</option>
              </select>
            </div>
            <div>
              <label className="block text-txtsecondary">TARGET FPS</label>
              <select
                value={cfg.fps}
                onChange={(e) => setCfg({ ...cfg, fps: parseInt(e.target.value, 10) })}
                className="mt-1.5 w-full border border-hairline bg-void px-2.5 py-2 text-txtprimary focus:border-activeborder focus:outline-none"
              >
                <option value={10}>10 FPS</option>
                <option value={15}>15 FPS (Optimal)</option>
                <option value={20}>20 FPS</option>
                <option value={25}>25 FPS</option>
              </select>
            </div>
          </div>

          <label className="flex cursor-pointer items-center justify-between border border-hairline bg-void px-3 py-2.5 text-txtprimary">
            <span>LIGHT & FLASHLIGHT TRACKING</span>
            <input
              type="checkbox"
              checked={cfg.light_tracking_enabled ?? true}
              onChange={(e) => setCfg({ ...cfg, light_tracking_enabled: e.target.checked })}
              className="h-4 w-4 accent-white"
            />
          </label>

          <button
            disabled={saving}
            onClick={saveConfig}
            className="flex w-full items-center justify-center gap-2 border border-activeborder bg-txtprimary py-2.5 font-mono text-xs font-bold tracking-[0.14em] text-void transition hover:bg-white/90 disabled:opacity-50"
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? 'SAVING...' : 'SAVE CALIBRATION'}
          </button>
        </div>
      </div>
    </div>
  )
}
