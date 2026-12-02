#!/bin/bash
# Install LCXL LED bridge: apt python3-rtmidi + systemd unit + qlcplus Wants=.
# Enables the unit at boot (Before=qlcplus). Does not rewrite master.qxw,
# restart QLC, enable wizbridge, or remove the user @reboot cron fallback.
# Run on the Shield: sudo bash packaging/install-lcxl-led-bridge.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT_SRC="$ROOT/packaging/systemd/lcxl-led-bridge.service"
UNIT_DST="/etc/systemd/system/lcxl-led-bridge.service"
QLC_SRC="$ROOT/packaging/systemd/qlcplus.service"
QLC_DST="/etc/systemd/system/qlcplus.service"
START_SRC="$ROOT/packaging/start-lcxl-led-bridge.sh"
PIDFILE="/home/light/.local/state/lcxl-led-bridge.pid"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "FAIL: run as root (sudo bash packaging/install-lcxl-led-bridge.sh)" >&2
  exit 1
fi

[[ -f "$UNIT_SRC" ]] || { echo "FAIL: missing $UNIT_SRC" >&2; exit 1; }
[[ -f "$QLC_SRC" ]] || { echo "FAIL: missing $QLC_SRC" >&2; exit 1; }
[[ -x "$START_SRC" ]] || { echo "FAIL: missing $START_SRC" >&2; exit 1; }

apt-get install -y python3-rtmidi

install_unit() {
  local src="$1" dst="$2"
  install -m 644 -o root -g root "$src" "$dst"
  local verify_out
  verify_out="$(systemd-analyze verify "$dst" 2>&1)" || {
    echo "$verify_out" >&2
    exit 1
  }
  if grep -q "Unknown key" <<<"$verify_out"; then
    echo "$verify_out" >&2
    exit 1
  fi
  if [[ -n "$verify_out" ]]; then
    echo "$verify_out"
  fi
}

install_unit "$UNIT_SRC" "$UNIT_DST"
install_unit "$QLC_SRC" "$QLC_DST"

if [[ -f "$PIDFILE" ]]; then
  pid="$(tr -d '[:space:]' < "$PIDFILE" || true)"
  if [[ -n "${pid:-}" && -d "/proc/$pid" ]]; then
    if tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -Fq "lcxl_led_bridge.py"; then
      kill "$pid" || true
    fi
  fi
fi

systemctl daemon-reload
systemctl enable --now lcxl-led-bridge.service

echo "installed lcxl-led-bridge.service (enabled, started)"
systemctl is-enabled lcxl-led-bridge.service
systemctl is-active lcxl-led-bridge.service
echo "python3-rtmidi via apt or vendor extract; ports LCXL LEDs + LCXL QLC"
echo "updated qlcplus.service Wants=/After=lcxl-led-bridge; did not restart QLC"
echo "did not modify workspace files or wizbridge; left @reboot cron in place"
