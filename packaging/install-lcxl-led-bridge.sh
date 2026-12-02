#!/bin/bash
# Install LCXL LED bridge: apt python3-rtmidi + systemd unit.
# Enables the unit at boot (Before=qlcplus). Does not touch master.qxw,
# restart QLC, or enable wizbridge. midi_wait can start the same bridge
# without this unit via packaging/start-lcxl-led-bridge.sh.
# Run on the Shield: sudo bash packaging/install-lcxl-led-bridge.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UNIT_SRC="$ROOT/packaging/systemd/lcxl-led-bridge.service"
UNIT_DST="/etc/systemd/system/lcxl-led-bridge.service"
BRIDGE_SRC="$ROOT/services/lcxl/lcxl_led_bridge.py"
BRIDGE_DST="/home/light/light-console/services/lcxl/lcxl_led_bridge.py"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "FAIL: run as root (sudo bash packaging/install-lcxl-led-bridge.sh)" >&2
  exit 1
fi

[[ -f "$UNIT_SRC" ]] || { echo "FAIL: missing $UNIT_SRC" >&2; exit 1; }
[[ -f "$BRIDGE_SRC" ]] || { echo "FAIL: missing $BRIDGE_SRC" >&2; exit 1; }

apt-get install -y python3-rtmidi

install -d -o light -g light -m 755 /home/light/light-console/services/lcxl
install -m 644 -o light -g light "$BRIDGE_SRC" "$BRIDGE_DST"

install -m 644 -o root -g root "$UNIT_SRC" "$UNIT_DST"
verify_out="$(systemd-analyze verify "$UNIT_DST" 2>&1)" || {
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

systemctl daemon-reload
systemctl enable --now lcxl-led-bridge.service

echo "installed lcxl-led-bridge.service (enabled, started)"
systemctl is-enabled lcxl-led-bridge.service
systemctl is-active lcxl-led-bridge.service
echo "python3-rtmidi via apt; virtual port LCXL LEDs"
echo "did not modify workspace files, qlcplus.service, or wizbridge"
