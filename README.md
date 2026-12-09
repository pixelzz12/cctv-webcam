# NOVA Sentinel

**Self-Hosted Monochrome Tactical Webcam CCTV, AI Door/Person Tracking & USB Hot-Plug Surveillance System**

Turn any standard USB webcam into a lightweight, privacy-first smart CCTV system. Designed to run 24/7 inside a single **Proxmox LXC Container** (or Docker / Linux host) with zero port-forwarding via **Cloudflare Tunnel + Cloudflare Access**.

---

## Key Features

- **Zero-Crash USB Hot-Plug & Auto-Connect:** Safely unplug and replug your USB webcam at any time without crashing the server. Active recordings are cleanly finalized to prevent corrupt MP4 files, the web UI stays online (`NO SIGNAL // CAMERA DISCONNECTED`), and the camera automatically reconnects within `< 3 seconds` when plugged back in.
- **Hard Camera Privacy (`CAMERA OFF`):** Releases the video device handle (`cap.release()`) so the physical camera LED turns completely off, pausing auto-connect until re-enabled.
- **3-Stage Event-Triggered AI Pipeline (CPU-Friendly):**
  1. **Fast Motion Gate** inside a custom **Door ROI Box** (`< 1%` idle CPU).
  2. **YOLOv8n ONNX Runtime (CPU)** person detection (with lightweight contour/HOG fallback) + **Virtual Tripwire** (`PERSON_ENTERED` / `PERSON_EXITED`).
  3. **Door Open/Close Baseline Detector** (1-click closed-door calibration) + optional hardware magnetic door sensor webhook (`POST /api/sensors/door` for ESP32/Arduino).
- **Pre-Event Ring Buffer (4s) & FFmpeg H.264/VAAPI Recorder:** Uses Intel VAAPI hardware encoding (`/dev/dri/renderD128`) when available with automatic `libx264 ultrafast` fallback, plus automatic rolling storage cleanup (default `15 GB / 7 days`).
- **Modern Monochrome Tactical UI (Desktop & Mobile):** 4 responsive views — *Live Monitor*, *Recordings & Snapshots*, *Calibration & Zones*, and *System & Audit*.
- **Defense-in-Depth Security:** Argon2 password hashing, HTTP-Only `SameSite=Strict` JWT cookies, IP login rate-limiting (`5 failed attempts → 15 min lockout`), authenticated MJPEG/WebSocket/Media endpoints, audio disabled by default, and full access audit logs.

---

## Quick Start (Local Development)

### 1. Backend Setup
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
# Edit .env and set your own SENTINEL_ADMIN_PASSWORD & keys
```

### 2. Build Frontend UI
```bash
cd frontend
npm install
npm run build
cd ..
```

### 3. Run Server
```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8090
```
Open **`http://localhost:8090`** in your browser and sign in with the password configured in `.env`.

---

## Production Deployment (Proxmox LXC)

### Option A — Native Systemd inside Proxmox LXC (Recommended, Lowest RAM)
```bash
apt update && apt install -y git curl ffmpeg python3 python3-venv python3-pip nodejs npm libgl1 libglib2.0-0 v4l-utils intel-media-va-driver
git clone https://github.com/pixelzz12/cctv-webcam.git /opt/nova-sentinel
cd /opt/nova-sentinel
cp .env.example .env
nano .env   # Set strong password, API keys, and SENTINEL_COOKIE_SECURE=true (if behind HTTPS)

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
(cd frontend && npm install && npm run build)

cp deploy/nova-sentinel.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now nova-sentinel
```

### Option B — Docker Compose
```bash
git clone https://github.com/pixelzz12/cctv-webcam.git /opt/nova-sentinel
cd /opt/nova-sentinel
cp .env.example .env
nano .env
docker compose -f deploy/docker-compose.yml up -d --build
```

### Enable USB Webcam Hot-Plug on Proxmox Host
Run once on your Proxmox host as `root` (replace `<CTID>` with your LXC ID):
```bash
sudo bash deploy/setup-proxmox-hotplug.sh <CTID>
pct reboot <CTID>
```

### Remote Access (Zero Port-Forwarding)
See [deploy/cloudflare-tunnel-guide.md](deploy/cloudflare-tunnel-guide.md) to expose NOVA Sentinel securely behind Cloudflare Tunnel + Cloudflare Access Email OTP.

---

## Optional: YOLOv8n ONNX Model
Place `yolov8n.onnx` at `data/models/yolov8n.onnx` to enable `YOLOv8n_ONNX_CPU` person detection. Without it, the pipeline runs cleanly using its built-in lightweight fallback detector.
