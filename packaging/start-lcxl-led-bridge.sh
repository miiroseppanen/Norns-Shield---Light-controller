#!/bin/bash
# Start the LCXL LED bridge without root.
# Prefers Debian python3-rtmidi; otherwise extracts apt-get download debs
# into $HOME/.local/share/lcxl-led-bridge. Does not bounce QLC, touch
# master.qxw, or enable wizbridge.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BRIDGE="$ROOT/services/lcxl/lcxl_led_bridge.py"
VENDOR="${LCXL_RTMIDI_VENDOR:-$HOME/.local/share/lcxl-led-bridge/rtmidi}"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}"
mkdir -p "$STATE"
LOG="$STATE/lcxl-led-bridge.log"
PIDFILE="$STATE/lcxl-led-bridge.pid"
LOCK="$STATE/lcxl-led-bridge.lock"

if [[ ! -f "$BRIDGE" ]]; then
  echo "FAIL: missing $BRIDGE" >&2
  exit 1
fi

# Own cgroup at boot: qlcplus ExecStartPre kills forks before qlcplus-qml.
ensure_reboot_cron() {
  local line="@reboot $ROOT/packaging/start-lcxl-led-bridge.sh"
  local current
  current="$(crontab -l 2>/dev/null || true)"
  if printf '%s\n' "$current" | grep -Fqx "$line"; then
    return 0
  fi
  printf '%s\n%s\n' "$current" "$line" | crontab -
}

if [[ -z "${INVOCATION_ID:-}" ]]; then
  ensure_reboot_cron || true
fi

if [[ -z "${INVOCATION_ID:-}" ]] && command -v systemctl >/dev/null 2>&1; then
  if systemctl is-active --quiet lcxl-led-bridge.service 2>/dev/null; then
    exit 0
  fi
fi

bridge_pid() {
  if [[ ! -f "$PIDFILE" ]]; then
    return 1
  fi
  local pid
  pid="$(tr -d '[:space:]' < "$PIDFILE" 2>/dev/null || true)"
  if [[ -z "${pid:-}" || ! -d "/proc/$pid" ]]; then
    return 1
  fi
  if tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -Fq "lcxl_led_bridge.py"; then
    printf '%s\n' "$pid"
    return 0
  fi
  return 1
}

ensure_rtmidi() {
  if python3 -c "import rtmidi" >/dev/null 2>&1; then
    return 0
  fi
  mkdir -p "$VENDOR/debs"
  export PYTHONPATH="$VENDOR/usr/lib/python3/dist-packages${PYTHONPATH:+:$PYTHONPATH}"
  local jackdir=""
  jackdir="$(find "$VENDOR" -name 'libjack.so.0' -printf '%h\n' 2>/dev/null | head -n1 || true)"
  if [[ -n "${jackdir:-}" ]]; then
    export LD_LIBRARY_PATH="$jackdir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  fi
  if python3 -c "import rtmidi" >/dev/null 2>&1; then
    return 0
  fi
  (
    cd "$VENDOR/debs"
    rm -f ./*.deb
    /usr/bin/apt-get download python3-rtmidi libjack0
    shopt -s nullglob
    for deb in *.deb; do
      dpkg-deb -x "$deb" "$VENDOR"
    done
  )
  jackdir="$(find "$VENDOR" -name 'libjack.so.0' -printf '%h\n' 2>/dev/null | head -n1 || true)"
  if [[ -n "${jackdir:-}" ]]; then
    export LD_LIBRARY_PATH="$jackdir${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
  fi
  python3 -c "import rtmidi"
}

ensure_rtmidi

if pid="$(bridge_pid)"; then
  exit 0
fi

if [[ -n "${INVOCATION_ID:-}" || "${LCXL_LED_FOREGROUND:-}" == "1" ]]; then
  exec python3 -u "$BRIDGE"
fi

exec 9>"$LOCK"
flock -n 9 || exit 0
if pid="$(bridge_pid)"; then
  exit 0
fi
nohup python3 -u "$BRIDGE" >>"$LOG" 2>&1 &
echo $! > "$PIDFILE"
disown $! || true
