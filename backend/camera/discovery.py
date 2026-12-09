from __future__ import annotations

import logging
import os
import platform
import struct
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import cv2

logger = logging.getLogger("nova.camera.discovery")

# V4L2 constants for Linux ioctl VIDIOC_QUERYCAP
_VIDIOC_QUERYCAP = 0x80685600
_V4L2_CAP_VIDEO_CAPTURE = 0x00000001
_V4L2_CAP_DEVICE_CAPS = 0x80000000


@dataclass
class CameraDevice:
    device: str       # e.g., "/dev/video0" on Linux or "0" on Windows
    name: str         # e.g., "Logitech C270"
    index: int        # numeric index
    available: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _query_v4l2_capture_device(dev_path: str) -> tuple[bool, str]:
    """
    Verify via V4L2 ioctl that a /dev/video* node supports VIDEO_CAPTURE
    (filters UVC metadata nodes) and read the device card name directly
    without depending on /sys/class/video4linux (which may be absent in LXC).
    """
    try:
        import fcntl

        fd = os.open(dev_path, os.O_RDWR | os.O_NONBLOCK)
        try:
            buf = bytearray(104)
            fcntl.ioctl(fd, _VIDIOC_QUERYCAP, buf)
            # struct v4l2_capability: driver[16], card[32], bus_info[32], version(4), capabilities(4), device_caps(4)
            card_raw = bytes(buf[16:48]).split(b"\x00", 1)[0]
            card_name = card_raw.decode("utf-8", errors="ignore").strip()
            capabilities, device_caps = struct.unpack_from("<II", buf, 84)
            caps = device_caps if (capabilities & _V4L2_CAP_DEVICE_CAPS) else capabilities
            return bool(caps & _V4L2_CAP_VIDEO_CAPTURE), card_name
        finally:
            os.close(fd)
    except PermissionError:
        logger.warning("Permission denied opening %s (check chmod 666 / video group)", dev_path)
        return False, ""
    except Exception:
        return False, ""


def _discover_linux() -> list[CameraDevice]:
    """Scan /dev/nova-v4l/video* (Proxmox LXC hot-plug dir) and /dev/video* directly."""
    devices: list[CameraDevice] = []
    seen_names: set[str] = set()

    for search_dir in (Path("/dev/nova-v4l"), Path("/dev")):
        if not search_dir.exists():
            continue
        entries = sorted(
            search_dir.glob("video*"),
            key=lambda p: int(p.name.replace("video", "")) if p.name.replace("video", "").isdigit() else 999,
        )
        for entry in entries:
            if entry.name in seen_names:
                continue
            idx_str = entry.name.replace("video", "")
            if not idx_str.isdigit():
                continue
            idx = int(idx_str)
            dev_path = str(entry)
            is_cap, card_name = _query_v4l2_capture_device(dev_path)
            if not is_cap:
                continue
            seen_names.add(entry.name)
            if not card_name:
                name_file = Path(f"/sys/class/video4linux/{entry.name}/name")
                if name_file.exists():
                    try:
                        card_name = name_file.read_text(encoding="utf-8", errors="ignore").strip()
                    except Exception:
                        pass
            devices.append(
                CameraDevice(device=dev_path, name=card_name or f"USB Camera {idx}", index=idx, available=True)
            )
    return devices


def _get_windows_camera_names() -> list[str]:
    """Query friendly camera names on Windows without blocking long."""
    try:
        cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-PnpDevice -Class Camera,Image -Status OK -ErrorAction SilentlyContinue | Select-Object -ExpandProperty FriendlyName",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=3.0)
        if res.returncode == 0 and res.stdout.strip():
            return [line.strip() for line in res.stdout.splitlines() if line.strip()]
    except Exception:
        pass
    return []


def _discover_windows(active_device: str | None = None, active_name: str | None = None) -> list[CameraDevice]:
    devices: list[CameraDevice] = []
    friendly_names = _get_windows_camera_names()

    # Probe indices 0..3 safely; never reopen the currently active device index
    for idx in range(4):
        dev_id = str(idx)
        if active_device is not None and dev_id == str(active_device):
            name = active_name or (friendly_names[idx] if idx < len(friendly_names) else f"USB Camera #{idx}")
            devices.append(CameraDevice(device=dev_id, name=name, index=idx, available=True))
            continue

        cap = None
        try:
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if cap is not None and cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    name = friendly_names[idx] if idx < len(friendly_names) else f"USB Camera #{idx}"
                    devices.append(CameraDevice(device=dev_id, name=name, index=idx, available=True))
        except Exception:
            pass
        finally:
            if cap is not None:
                try:
                    cap.release()
                except Exception:
                    pass
    return devices


def discover_cameras(active_device: str | None = None, active_name: str | None = None) -> list[CameraDevice]:
    system = platform.system().lower()
    if system == "linux":
        return _discover_linux()
    if system == "windows":
        return _discover_windows(active_device=active_device, active_name=active_name)
    # macOS / other fallback
    devices: list[CameraDevice] = []
    for idx in range(3):
        dev_id = str(idx)
        if active_device is not None and dev_id == str(active_device):
            devices.append(CameraDevice(device=dev_id, name=active_name or f"Camera #{idx}", index=idx, available=True))
            continue
        cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            devices.append(CameraDevice(device=dev_id, name=f"Camera #{idx}", index=idx, available=True))
        cap.release()
    return devices
