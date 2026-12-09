export interface CameraDevice {
  device: string
  name: string
  index: number
  available: boolean
}

export interface CameraStatus {
  state: 'DISCONNECTED' | 'CONNECTING' | 'LIVE' | 'PRIVACY_OFF' | 'ERROR'
  camera_enabled: boolean
  auto_connect: boolean
  active_device: string | null
  active_name: string
  preferred_camera: string
  preferred_device: string
  resolution: string
  target_fps: number
  actual_fps: number
  night_boost_mode: 'off' | 'on' | 'auto'
  night_boost_active: boolean
  mirror: boolean
  devices: CameraDevice[]
}

export interface PersonDetection {
  id: number
  label: string
  x1: number
  y1: number
  x2: number
  y2: number
  confidence: number
}

export interface VisionTelemetry {
  mode: 'ARMED' | 'DISARMED'
  motion_active: boolean
  motion_score: number
  door_state: 'CLOSED' | 'OPEN' | 'UNKNOWN'
  door_calibrated: boolean
  door_score: number
  ai_backend: string
  detections: PersonDetection[]
}

export interface RecorderStatus {
  recording: boolean
  manual: boolean
  trigger_type: string | null
  duration_sec: number
  vaapi: boolean
  ffmpeg: boolean
}

export interface TelemetryPacket {
  type: 'telemetry'
  server_time: string
  camera: CameraStatus
  vision: VisionTelemetry
  recorder: RecorderStatus
}

export interface SentinelEvent {
  id: number
  type: string
  label: string
  confidence: number | null
  direction: string | null
  clip_id: number | null
  snapshot_path: string | null
  created_at: string
}

export interface ClipItem {
  id: number
  filename: string
  thumb_path: string
  media_type: 'video' | 'snapshot'
  trigger_type: string
  duration_sec: number
  size_bytes: number
  created_at: string
}

export interface StorageStats {
  used_bytes: number
  used_gb: number
  max_gb: number
  retention_days: number
  percent: number
}

export interface AuditLogItem {
  id: number
  action: string
  ip_address: string
  user_agent: string
  detail: string
  created_at: string
}

export interface BoxRect {
  x: number
  y: number
  w: number
  h: number
}

export interface TripwireLine {
  x1: number
  y1: number
  x2: number
  y2: number
  direction: 'OUTSIDE_TO_INSIDE' | 'INSIDE_TO_OUTSIDE'
}

export interface ZoneConfig {
  roi_box: BoxRect
  door_box: BoxRect
  tripwire: TripwireLine
  motion_sensitivity: number
  ai_confidence: number
  door_threshold: number
  alert_cooldown_sec: number
  resolution: string
  fps: number
  n8n_webhook_url: string
  max_storage_gb: number
  retention_days: number
  notify_on_login: boolean
  door_calibrated: boolean
}

export interface SystemStatus {
  app: string
  version: string
  status: string
  uptime_sec: number
  server_time: string
  platform: string
  mode: string
  camera_state: string
  camera_connected: boolean
  camera_name: string
  door_state: string
  door_calibrated: boolean
  ai_backend: string
  recording: boolean
  vaapi: boolean
  ffmpeg: boolean
  cpu_percent: number
  ram_mb: number
  storage: StorageStats
  storage_used_gb: number
  events_today: number
  n8n_status: string
  n8n_error: string
}
