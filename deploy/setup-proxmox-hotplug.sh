#!/usr/bin/env bash
# ==============================================================================
# NOVA Sentinel — Proxmox VE Host USB Webcam Hot-Plug Installer
# Uses a host devtmpfs directory (/dev/nova-v4l) bind-mounted into the
# unprivileged LXC so hot-plug mknod works 100% cleanly on Linux 6.x/7.0
# without EPERM or EOVERFLOW errors.
#
# Usage:
#   sudo bash deploy/setup-proxmox-hotplug.sh <CTID>
# ==============================================================================
set -euo pipefail

CTID="${1:-}"
if [[ -z "$CTID" || ! "$CTID" =~ ^[0-9]+$ ]]; then
  echo "Usage: sudo bash $0 <LXC_CTID>"
  exit 1
fi

LXC_CONF="/etc/pve/lxc/${CTID}.conf"
if [[ ! -f "$LXC_CONF" ]]; then
  echo "[ERROR] LXC config not found: $LXC_CONF"
  exit 1
fi

mkdir -p /dev/nova-v4l
chmod 755 /dev/nova-v4l

echo "[1/4] Updating LXC config ($LXC_CONF) for V4L2, /dev/nova-v4l bind, and Intel iGPU..."
grep -q "c 81:\* rwm" "$LXC_CONF" || echo "lxc.cgroup2.devices.allow: c 81:* rwm" >> "$LXC_CONF"
grep -q "c 226:\* rwm" "$LXC_CONF" || echo "lxc.cgroup2.devices.allow: c 226:* rwm" >> "$LXC_CONF"
grep -q "/dev/dri dev/dri" "$LXC_CONF" || echo "lxc.mount.entry: /dev/dri dev/dri none bind,optional,create=dir" >> "$LXC_CONF"
grep -q "/dev/nova-v4l dev/nova-v4l" "$LXC_CONF" || echo "lxc.mount.entry: /dev/nova-v4l dev/nova-v4l none bind,optional,create=dir" >> "$LXC_CONF"

echo "[2/4] Installing hot-plug helper script at /usr/local/bin/nova-webcam-hotplug.sh..."
cat <<'EOF' > /usr/local/bin/nova-webcam-hotplug.sh
#!/usr/bin/env bash
ACTION="$1"
DEVNAME="$2"
HOTPLUG_DIR="/dev/nova-v4l"

mkdir -p "$HOTPLUG_DIR"
chmod 755 "$HOTPLUG_DIR"
TARGET="$HOTPLUG_DIR/$DEVNAME"

if [[ "$ACTION" == "add" && -e "/dev/$DEVNAME" ]]; then
  sleep 0.2
  MAJOR_DEC=$((16#$(stat -c '%t' "/dev/$DEVNAME")))
  MINOR_DEC=$((16#$(stat -c '%T' "/dev/$DEVNAME")))
  rm -f "$TARGET"
  mknod -m 666 "$TARGET" c "$MAJOR_DEC" "$MINOR_DEC"
  chmod 666 "$TARGET"
  logger -t nova-sentinel "Hot-plug ADDED $TARGET ($MAJOR_DEC:$MINOR_DEC)"
elif [[ "$ACTION" == "remove" ]]; then
  rm -f "$TARGET"
  logger -t nova-sentinel "Hot-plug REMOVED $TARGET"
fi
EOF
chmod +x /usr/local/bin/nova-webcam-hotplug.sh

echo "[3/4] Writing udev rule /etc/udev/rules.d/99-nova-sentinel-webcam.rules..."
cat <<'EOF' > /etc/udev/rules.d/99-nova-sentinel-webcam.rules
SUBSYSTEM=="video4linux", KERNEL=="video[0-9]*", ACTION=="add", RUN+="/usr/local/bin/nova-webcam-hotplug.sh add %k"
SUBSYSTEM=="video4linux", KERNEL=="video[0-9]*", ACTION=="remove", RUN+="/usr/local/bin/nova-webcam-hotplug.sh remove %k"
EOF

echo "[4/4] Reloading udev rules & syncing currently connected webcams..."
udevadm control --reload-rules
for dev in /dev/video[0-9]*; do
  [[ -e "$dev" ]] && /usr/local/bin/nova-webcam-hotplug.sh add "$(basename "$dev")" || true
done

echo ""
echo "[DONE] NOVA Sentinel USB hot-plug (/dev/nova-v4l) configured for LXC ${CTID}!"
echo "-> Reboot LXC ${CTID} once (pct reboot ${CTID}) so /dev/nova-v4l bind mount is active."
