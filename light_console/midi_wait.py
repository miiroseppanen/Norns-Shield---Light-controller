"""Wait a bounded time for the Shield Launchpad before QLC starts.

Also waits for the LCXL virtual ports (LCXL LEDs, LCXL QLC) so QLC IOMAP
can bind Feedback and Input at process start. Do not spawn the LED
bridge from this ExecStartPre: systemd kills every process forked here
before qlcplus-qml runs.

Exits 0 whether the pad appears or not. Does not start, stop, or restart
QLC. Does not use ALSA sequencer numbers.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from light_console.machine import ShieldMachineProfile, load_machine_profile
from light_console.status.midi import launchpad_usb_present

LOG = logging.getLogger("wait-launchpad")
DEFAULT_TIMEOUT_S = 12.0
LED_WAIT_S = 5.0
POLL_S = 0.4
LED_PORT_NAME = "LCXL LEDs"
QLC_PORT_NAME = "LCXL QLC"
LCXL_VIRTUAL_PORTS = (LED_PORT_NAME, QLC_PORT_NAME)
START_SCRIPT = Path(__file__).resolve().parents[1] / "packaging/start-lcxl-led-bridge.sh"


def launchpad_visible(profile: ShieldMachineProfile) -> bool:
    lp = profile.launchpad
    if launchpad_usb_present(lp.usb_id):
        return True
    usb = _cmd_text(["lsusb"])
    if lp.usb_id.lower() in usb.lower():
        return True
    amidi = _cmd_text(["amidi", "-l"])
    if lp.name in amidi:
        return True
    aconnect = _cmd_text(["aconnect", "-l"])
    if lp.name in aconnect:
        return True
    return False


def wait_for_launchpad(
    profile: ShieldMachineProfile | None = None,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    visible: Callable[[ShieldMachineProfile], bool] | None = None,
    now: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    profile = profile or load_machine_profile()
    probe = visible or launchpad_visible
    deadline = now() + max(0.0, timeout_s)
    if probe(profile):
        LOG.warning(
            "Launchpad present (%s, USB %s)",
            profile.launchpad.name,
            profile.launchpad.usb_id,
        )
        return True
    while now() < deadline:
        sleep(min(POLL_S, max(0.0, deadline - now())))
        if probe(profile):
            LOG.warning(
                "Launchpad present (%s, USB %s)",
                profile.launchpad.name,
                profile.launchpad.usb_id,
            )
            return True
    LOG.warning(
        "Launchpad not seen in %.0fs (%s / USB %s); starting QLC anyway",
        timeout_s,
        profile.launchpad.name,
        profile.launchpad.usb_id,
    )
    return False


def lcxl_leds_visible() -> bool:
    text = _cmd_text(["aconnect", "-l"])
    return all(name in text for name in LCXL_VIRTUAL_PORTS)


def start_lcxl_led_bridge(
    *,
    script: Path | None = None,
    run: Callable[[Path], None] | None = None,
) -> None:
    path = script or START_SCRIPT
    if not path.is_file():
        LOG.warning("LCXL LED start script missing (%s)", path)
        return
    runner = run or _run_led_start
    try:
        runner(path)
    except Exception as exc:
        LOG.warning("LCXL LED bridge start failed: %s", exc)


def _run_led_start(path: Path) -> None:
    subprocess.run(
        [str(path)],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def wait_for_lcxl_leds(
    *,
    timeout_s: float = LED_WAIT_S,
    visible: Callable[[], bool] | None = None,
    now: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    probe = visible or lcxl_leds_visible
    deadline = now() + max(0.0, timeout_s)
    if probe():
        LOG.warning("LCXL virtual ports present (%s)", ", ".join(LCXL_VIRTUAL_PORTS))
        return True
    while now() < deadline:
        sleep(min(POLL_S, max(0.0, deadline - now())))
        if probe():
            LOG.warning("LCXL virtual ports present (%s)", ", ".join(LCXL_VIRTUAL_PORTS))
            return True
    LOG.warning(
        "LCXL virtual ports not seen in %.0fs (%s); starting QLC anyway",
        timeout_s,
        ", ".join(LCXL_VIRTUAL_PORTS),
    )
    return False


def _cmd_text(argv: list[str]) -> str:
    binary = argv[0]
    if shutil.which(binary) is None:
        return ""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout or ""


def main(argv: list[str] | None = None) -> int:
    del argv
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    try:
        profile = load_machine_profile()
    except Exception as exc:
        LOG.warning("Launchpad wait skipped: %s; starting QLC anyway", exc)
        wait_for_lcxl_leds()
        return 0
    wait_for_launchpad(profile)
    wait_for_lcxl_leds()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
