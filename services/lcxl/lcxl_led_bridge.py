#!/usr/bin/env python3
"""Launch Control XL LED bridge for QLC+ feedback.

QLC+ sends MIDI feedback to the virtual input port "LCXL LEDs" (this process).
The bridge drives the physical Launch Control XL (Mk1) LEDs:

  * Buttons (Note On/Off): passed through unchanged. QLC already sends the
    LCXL colour code as velocity (widget LowerValue/UpperValue = 2 x code).
  * Knobs (CC 13-20, 29-36, 49-56): the feedback value (0..127, QLC sends
    value>>1) is mapped to a colour that shows the knob position:
    0 = off, then dim red -> red -> amber -> yellow -> green at the top.
    Knob LEDs are set with the LCXL "Set LED" SysEx for the active user
    template, because a CC echo does not light a knob LED.
  * Everything else (faders, other CCs) is ignored.

The last state of every LED is cached and replayed whenever the controller
(re)connects, so LEDs come back after an unplug or a bridge restart.

Physical input from the LCXL is NOT handled here: QLC reads the controller
directly. This process only writes to the controller.
"""

from __future__ import annotations

import os
import signal
import threading
import time

VIRTUAL_PORT = os.environ.get("LCXL_LED_PORT", "LCXL LEDs")
DEVICE_MATCH = os.environ.get("LCXL_DEVICE_MATCH", "Launch Control XL")
# User template 1 = 0, ..., user 8 = 7; factory 1 = 8, ..., factory 8 = 15.
TEMPLATE = int(os.environ.get("LCXL_TEMPLATE", "0"))
MIDI_CHANNEL = int(os.environ.get("LCXL_MIDI_CHANNEL", "1"))  # 1..16, template's channel
POLL_INTERVAL = 1.0

# LCXL colour code = 12 + red(0..3) + 16 * green(0..3)
OFF = 12


def colour(red: int, green: int) -> int:
    return 12 + red + 16 * green


RED_LOW = colour(1, 0)
RED = colour(3, 0)
AMBER = colour(3, 3)
YELLOW = colour(2, 3)
GREEN = colour(0, 3)

# Knob CC -> SysEx LED index (0-7 top row, 8-15 middle row, 16-23 bottom row).
KNOB_ROWS = (tuple(range(13, 21)), tuple(range(29, 37)), tuple(range(49, 57)))
KNOB_LED_INDEX = {cc: row * 8 + col for row, ccs in enumerate(KNOB_ROWS) for col, cc in enumerate(ccs)}


def is_physical_lcxl(name: str) -> bool:
    """True for the LCXL MIDI 1 I/O port, not HUI and not this bridge's virtual port."""
    n = name.lower()
    if VIRTUAL_PORT.lower() in n:
        return False
    if "hui" in n:
        return False
    return DEVICE_MATCH.lower() in n


def physical_lcxl_index(names: list[str]) -> int | None:
    return next((i for i, n in enumerate(names) if is_physical_lcxl(n)), None)


def knob_colour(value: int) -> int:
    """Feedback value 0..127 -> LCXL colour code. 0 is dark, the top is green."""
    v = max(0, min(127, int(value)))
    if v == 0:
        return OFF
    if v <= 25:
        return RED_LOW
    if v <= 50:
        return RED
    if v <= 76:
        return AMBER
    if v <= 101:
        return YELLOW
    return GREEN


def set_led_sysex(template: int, index: int, code: int) -> list[int]:
    """LCXL Mk1 'Set LED' SysEx: F0 00 20 29 02 11 78 <template> <index> <value> F7."""
    return [0xF0, 0x00, 0x20, 0x29, 0x02, 0x11, 0x78, template & 0x0F, index & 0x7F, code & 0x7F, 0xF7]


def reset_leds(channel: int) -> list[int]:
    """CC 0 value 0 on the template's channel turns every LED off."""
    return [0xB0 | ((channel - 1) & 0x0F), 0x00, 0x00]


def translate(msg: list[int], *, template: int = TEMPLATE) -> tuple[tuple, list[int]] | None:
    """Map one QLC feedback message to (cache_key, outgoing LCXL message) or None."""
    if len(msg) < 3:
        return None
    status, data1, data2 = msg[0] & 0xF0, msg[1] & 0x7F, msg[2] & 0x7F
    chan = msg[0] & 0x0F
    if status in (0x90, 0x80):
        velocity = data2 if status == 0x90 else 0
        return ("note", chan, data1), [0x90 | chan, data1, velocity]
    if status == 0xB0 and data1 in KNOB_LED_INDEX:
        return ("knob", data1), set_led_sysex(template, KNOB_LED_INDEX[data1], knob_colour(data2))
    return None


class Bridge:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cache: dict[tuple, list[int]] = {}
        self.out = None
        self.out_name: str | None = None

    def send(self, message: list[int]) -> None:
        if self.out is None:
            return
        try:
            self.out.send_message(message)
        except Exception as exc:  # rtmidi.SystemError / OSError on unplug
            print(f"[LCXL] send failed: {exc!r}", flush=True)

    def close_out(self) -> None:
        port = self.out
        self.out, gone, self.out_name = None, self.out_name, None
        if port is None:
            return gone
        try:
            port.close_port()
        except Exception:
            pass
        delete = getattr(port, "delete", None)
        if callable(delete):
            try:
                delete()
            except Exception:
                pass
        return gone

    def on_feedback(self, event, _data=None) -> None:
        msg, _delta = event
        result = translate(list(msg))
        if result is None:
            return
        key, out = result
        with self.lock:
            changed = self.cache.get(key) != out
            self.cache[key] = out
            if changed:
                code = out[-2] if out and out[0] == 0xF0 else (out[2] if len(out) > 2 else None)
                print(f"[LCXL] {key} -> {code}", flush=True)
            self.send(out)

    def replay(self) -> None:
        with self.lock:
            self.send(reset_leds(MIDI_CHANNEL))
            for message in self.cache.values():
                self.send(message)


def _close_midi(port) -> None:
    if port is None:
        return
    try:
        port.close_port()
    except Exception:
        pass
    delete = getattr(port, "delete", None)
    if callable(delete):
        try:
            delete()
        except Exception:
            pass


def main() -> int:
    import rtmidi

    running = True

    def stop(*_):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    bridge = Bridge()
    feedback_in = rtmidi.MidiIn()
    feedback_in.open_virtual_port(VIRTUAL_PORT)
    feedback_in.ignore_types(sysex=True, timing=True, active_sense=True)
    feedback_in.set_callback(bridge.on_feedback)
    print(f"[LCXL] feedback input: {VIRTUAL_PORT} (template {TEMPLATE}, channel {MIDI_CHANNEL})", flush=True)

    # One scanner client for the process. Constructing MidiOut every poll
    # leaks ALSA sequencer clients until open() fails with ENOMEM.
    scanner = rtmidi.MidiOut()
    while running:
        try:
            names = list(scanner.get_ports())
        except Exception as exc:
            print(f"[LCXL] port scan failed: {exc!r}", flush=True)
            time.sleep(POLL_INTERVAL)
            continue
        found = physical_lcxl_index(names)
        if bridge.out_name and (found is None or names[found] != bridge.out_name):
            with bridge.lock:
                gone = bridge.close_out()
            print(f"[LCXL] disconnected: {gone}", flush=True)
        if found is not None and bridge.out_name is None:
            port = rtmidi.MidiOut()
            try:
                port.open_port(found, "LCXL LED Bridge Output")
            except Exception as exc:
                print(f"[LCXL] open failed: {names[found]}: {exc!r}", flush=True)
                _close_midi(port)
            else:
                with bridge.lock:
                    bridge.out, bridge.out_name = port, names[found]
                print(f"[LCXL] connected: {names[found]}", flush=True)
                bridge.replay()
        time.sleep(POLL_INTERVAL)

    with bridge.lock:
        bridge.send(reset_leds(MIDI_CHANNEL))
        bridge.close_out()
    _close_midi(scanner)
    _close_midi(feedback_in)
    print("[LCXL] stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
