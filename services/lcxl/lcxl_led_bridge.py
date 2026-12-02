#!/usr/bin/env python3
"""Launch Control XL LED bridge and QLC MIDI hotplug.

QLC+ sends MIDI feedback to the virtual input port "LCXL LEDs" (this process).
QLC+ reads controller input from the virtual output port "LCXL QLC". The
bridge forwards physical LCXL notes and CCs there unchanged, so QLC can bind
both ports at process start even when the hardware is unplugged.

The bridge drives the physical Launch Control XL (Mk1) LEDs:

  * Buttons (Note On/Off): QLC colour code as velocity (2 x LCXL code).
  * Knobs (CC 13-20, 29-36, 49-56): hardware tap maps CC to Set LED SysEx.
  * CC 20 (Tempo): still forwarded, and also becomes a tap series for the
    SpeedDial. QLC 5.2.2 has no WebSocket BPM command.
  * BLACKOUT (note 48): QLC feedback is forwarded as sent. No local toggle.
  * STOP ALL (note 84): always red; dark while the pad is held.
  * Faders are forwarded to QLC and ignored for LEDs.

Cached LED state is replayed when the controller (re)connects.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import signal
import subprocess
import threading
import time
from typing import NamedTuple

VIRTUAL_PORT = os.environ.get("LCXL_LED_PORT", "LCXL LEDs")
INPUT_PORT = os.environ.get("LCXL_QLC_PORT", "LCXL QLC")
DEVICE_MATCH = os.environ.get("LCXL_DEVICE_MATCH", "Launch Control XL")
# User template 1 = 0, ..., user 8 = 7; factory 1 = 8, ..., factory 8 = 15.
TEMPLATE = int(os.environ.get("LCXL_TEMPLATE", "0"))
MIDI_CHANNEL = int(os.environ.get("LCXL_MIDI_CHANNEL", "1"))  # 1..16, template's channel
POLL_INTERVAL = 1.0

# LCXL colour code = 12 + red(0..3) + 16 * green(0..3)
OFF = 12
# QLC widgets send 2× colour as MIDI velocity. Off is 12 or 24.
QLC_OFF = 24
BLACKOUT_NOTE = 48  # QLC channel 176
STOP_NOTE = 84  # QLC channel 212
TEMPO_CC = 20  # column 8, row 1
TEMPO_NOTE = 120  # MIDI channel 1 note 120 = QLC channel 248
TEMPO_DEBOUNCE_S = 0.150
TEMPO_MEASURED_TAPS = 3
BPM_MIN = 30.0
BPM_MAX = 240.0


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


def is_bridge_port(name: str) -> bool:
    n = name.lower()
    return any(
        token in n
        for token in (VIRTUAL_PORT.lower(), INPUT_PORT.lower(), "knob tap", "hardware tap")
    )


def is_physical_lcxl(name: str) -> bool:
    """True for the LCXL MIDI 1 I/O port, not HUI and not this bridge's virtual ports."""
    n = name.lower()
    if is_bridge_port(name):
        return False
    if "hui" in n:
        return False
    return DEVICE_MATCH.lower() in n


def physical_lcxl_index(names: list[str]) -> int | None:
    return next((i for i, n in enumerate(names) if is_physical_lcxl(n)), None)


def parse_amidi_list(text: str) -> list[tuple[str, str]]:
    """Parse `amidi -l` into (hw_port, name) rows."""
    rows: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.lower().startswith("dir"):
            continue
        parts = line.split(None, 2)
        if len(parts) < 2:
            continue
        hw = parts[1]
        name = parts[2] if len(parts) > 2 else ""
        rows.append((hw, name))
    return rows


def is_physical_rawmidi(hw: str, name: str) -> bool:
    if hw.endswith(",1"):
        return False
    return is_physical_lcxl(name)


def list_rawmidi_ports() -> list[tuple[str, str]]:
    try:
        text = subprocess.check_output(["amidi", "-l"], text=True, timeout=2)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[LCXL] amidi -l failed: {exc!r}", flush=True)
        return []
    return parse_amidi_list(text)


def physical_rawmidi_port(ports: list[tuple[str, str]] | None = None) -> str | None:
    override = os.environ.get("LCXL_RAWMIDI", "").strip()
    if override:
        return override
    rows = list_rawmidi_ports() if ports is None else ports
    return next((hw for hw, name in rows if is_physical_rawmidi(hw, name)), None)


_CLIENT_RE = re.compile(r"^client\s+(\d+):\s+'([^']*)'")
_PORT_RE = re.compile(r"^\s+(\d+)\s+'([^']*)'")
_ADDR_RE = re.compile(r"(\d+):(\d+)")


class SeqPort(NamedTuple):
    client: int
    port: int
    client_name: str
    port_name: str
    connecting_to: tuple[tuple[int, int], ...] = ()
    connected_from: tuple[tuple[int, int], ...] = ()


def _seq_addrs(blob: str) -> tuple[tuple[int, int], ...]:
    return tuple((int(a), int(b)) for a, b in _ADDR_RE.findall(blob))


def parse_aconnect_list(text: str) -> list[SeqPort]:
    """Parse `aconnect -l` into sequencer ports. Client numbers are not hardcoded."""
    ports: list[SeqPort] = []
    client_id: int | None = None
    client_name = ""
    current: dict | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        ports.append(
            SeqPort(
                client=current["client"],
                port=current["port"],
                client_name=current["client_name"],
                port_name=current["port_name"],
                connecting_to=tuple(current["connecting_to"]),
                connected_from=tuple(current["connected_from"]),
            )
        )
        current = None

    for raw in text.splitlines():
        headed = _CLIENT_RE.match(raw)
        if headed:
            flush()
            client_id = int(headed.group(1))
            client_name = headed.group(2).strip()
            continue
        ported = _PORT_RE.match(raw)
        if ported and client_id is not None:
            flush()
            current = {
                "client": client_id,
                "port": int(ported.group(1)),
                "client_name": client_name,
                "port_name": ported.group(2).strip(),
                "connecting_to": [],
                "connected_from": [],
            }
            continue
        if current is None:
            continue
        stripped = raw.strip()
        if stripped.startswith("Connecting To:"):
            current["connecting_to"].extend(_seq_addrs(stripped.split(":", 1)[1]))
        elif stripped.startswith("Connected From:"):
            current["connected_from"].extend(_seq_addrs(stripped.split(":", 1)[1]))
    flush()
    return ports


def find_qlc_output(ports: list[SeqPort]) -> SeqPort | None:
    return next((p for p in ports if p.client_name.strip().lower() == "qlcplus"), None)


def find_named_port(ports: list[SeqPort], name: str) -> SeqPort | None:
    needle = name.lower()
    return next(
        (
            p
            for p in ports
            if needle in p.port_name.lower() or needle in p.client_name.lower()
        ),
        None,
    )


def find_leds_input(ports: list[SeqPort], virtual_port: str = VIRTUAL_PORT) -> SeqPort | None:
    return find_named_port(ports, virtual_port)


def qlc_feedback_commands(
    ports: list[SeqPort], *, virtual_port: str = VIRTUAL_PORT
) -> list[list[str]]:
    """aconnect argv list: drop QLC->hardware LED steal, then attach QLC to LCXL LEDs."""
    qlc = find_qlc_output(ports)
    if qlc is None:
        return []
    src = f"{qlc.client}:{qlc.port}"
    cmds: list[list[str]] = []
    by_addr = {(p.client, p.port): p for p in ports}
    for dest in qlc.connecting_to:
        peer = by_addr.get(dest)
        if peer is None:
            continue
        label = f"{peer.client_name} {peer.port_name}"
        steal = (
            is_physical_lcxl(peer.client_name)
            or is_physical_lcxl(peer.port_name)
            or is_physical_lcxl(label)
            or INPUT_PORT.lower() in label.lower()
        )
        if steal:
            cmds.append(["aconnect", "-d", src, f"{dest[0]}:{dest[1]}"])
    leds = find_leds_input(ports, virtual_port)
    if leds is None:
        return cmds
    dst = (leds.client, leds.port)
    already = dst in qlc.connecting_to or (qlc.client, qlc.port) in leds.connected_from
    if not already:
        cmds.append(["aconnect", src, f"{leds.client}:{leds.port}"])
    return cmds


def qlc_input_commands(
    ports: list[SeqPort], *, input_port: str = INPUT_PORT
) -> list[list[str]]:
    """Drop hardware->QLC (would double) and attach LCXL QLC -> QLC."""
    qlc = find_qlc_output(ports)
    if qlc is None:
        return []
    dst = f"{qlc.client}:{qlc.port}"
    qlc_addr = (qlc.client, qlc.port)
    cmds: list[list[str]] = []
    for peer in ports:
        label = f"{peer.client_name} {peer.port_name}"
        if not (
            is_physical_lcxl(peer.client_name)
            or is_physical_lcxl(peer.port_name)
            or is_physical_lcxl(label)
        ):
            continue
        src = f"{peer.client}:{peer.port}"
        if qlc_addr in peer.connecting_to or (peer.client, peer.port) in qlc.connected_from:
            cmds.append(["aconnect", "-d", src, dst])
    virt = find_named_port(ports, input_port)
    if virt is None:
        return cmds
    already = qlc_addr in virt.connecting_to or (virt.client, virt.port) in qlc.connected_from
    if not already:
        cmds.append(["aconnect", f"{virt.client}:{virt.port}", dst])
    return cmds


def apply_qlc_links() -> None:
    try:
        text = subprocess.check_output(["aconnect", "-l"], text=True, timeout=2)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[LCXL] aconnect -l failed: {exc!r}", flush=True)
        return
    ports = parse_aconnect_list(text)
    for argv in qlc_feedback_commands(ports) + qlc_input_commands(ports):
        try:
            subprocess.check_call(argv, timeout=2)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"[LCXL] {' '.join(argv)} failed: {exc!r}", flush=True)
        else:
            print(f"[LCXL] {' '.join(argv)}", flush=True)


def forward_to_qlc(msg: list[int]) -> list[int] | None:
    """Pass notes and CCs through unchanged. Drop the rest (no SysEx loop)."""
    if len(msg) < 3:
        return None
    status = msg[0] & 0xF0
    if status in (0x80, 0x90, 0xB0):
        return list(msg)
    return None


def tempo_bpm(value: int) -> float:
    """CC 0..127 -> BPM. Center (64) is 120. Ends clamp to 30 and 240."""
    v = max(0, min(127, int(value)))
    bpm = 120.0 * (2.0 ** ((v - 64) / 32.0))
    return max(BPM_MIN, min(BPM_MAX, bpm))


def tempo_tap_pair(channel: int = MIDI_CHANNEL) -> list[list[int]]:
    """Note On ch1 note 120 velocity 127, then Note Off. QLC tap input."""
    chan = (channel - 1) & 0x0F
    return [
        [0x90 | chan, TEMPO_NOTE, 127],
        [0x80 | chan, TEMPO_NOTE, 0],
    ]


class TempoTapper:
    """Turn a settled CC20 into taps on the SpeedDial.

    QLC ignores the first tap when the previous one is at least 1500 ms old,
    and computes BPM from the later gaps. A primer tap is sent immediately,
    then three taps spaced at 60000/BPM ms. A new CC cancels the series.
    """

    def __init__(
        self,
        *,
        debounce_s: float = TEMPO_DEBOUNCE_S,
        measured_taps: int = TEMPO_MEASURED_TAPS,
    ) -> None:
        self.debounce_s = debounce_s
        self.measured_taps = measured_taps
        self._cv = threading.Condition()
        self._value: int | None = None
        self._since: float | None = None
        self._times: list[float] = []
        self._armed = False

    def on_cc(self, value: int, now: float) -> None:
        value &= 0x7F
        with self._cv:
            if value == self._value:
                return
            self._value = value
            self._since = now
            self._times = []
            self._armed = False
            self._cv.notify()

    def poll(self, now: float) -> list[list[int]]:
        with self._cv:
            return self._take_due(now)

    def seconds_until(self, now: float) -> float:
        with self._cv:
            return self._seconds_until(now)

    def wait_until_due(self, now: float) -> None:
        """Sleep until the next tap or a new CC. Caller must not hold the lock."""
        with self._cv:
            self._cv.wait(timeout=self._seconds_until(now))

    def _arm(self, now: float) -> None:
        if self._armed or self._value is None or self._since is None:
            return
        if now + 1e-9 < self._since + self.debounce_s:
            return
        interval = 60.0 / tempo_bpm(self._value)
        start = self._since + self.debounce_s
        self._times = [start + i * interval for i in range(self.measured_taps + 1)]
        self._armed = True

    def _take_due(self, now: float) -> list[list[int]]:
        self._arm(now)
        due: list[list[int]] = []
        while self._times and self._times[0] <= now + 1e-9:
            self._times.pop(0)
            due.extend(tempo_tap_pair())
        return due

    def _seconds_until(self, now: float) -> float:
        if self._value is None or self._since is None:
            return 1.0
        if not self._armed:
            return max(0.0, self._since + self.debounce_s - now)
        if not self._times:
            return 1.0
        return max(0.0, self._times[0] - now)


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
        code = knob_colour(data2)
        return ("knob", data1), set_led_sysex(template, KNOB_LED_INDEX[data1], code)
    return None


_SND_RAWMIDI_SYNC = 0x0004
_alsa = None


def _libasound():
    global _alsa
    if _alsa is None:
        path = ctypes.util.find_library("asound")
        if not path:
            raise OSError("libasound not found")
        _alsa = ctypes.CDLL(path)
        _alsa.snd_rawmidi_open.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_char_p,
            ctypes.c_int,
        ]
        _alsa.snd_rawmidi_open.restype = ctypes.c_int
        _alsa.snd_rawmidi_write.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
        _alsa.snd_rawmidi_write.restype = ctypes.c_long
        _alsa.snd_rawmidi_drain.argtypes = [ctypes.c_void_p]
        _alsa.snd_rawmidi_drain.restype = ctypes.c_int
        _alsa.snd_rawmidi_close.argtypes = [ctypes.c_void_p]
        _alsa.snd_rawmidi_close.restype = ctypes.c_int
    return _alsa


class RawMidiOut:
    """ALSA raw MIDI output, the path amidi uses. Sequencer output did not light this LCXL."""

    def __init__(self, hw_port: str) -> None:
        self.hw_port = hw_port
        self._handle = ctypes.c_void_p()
        err = _libasound().snd_rawmidi_open(
            None, ctypes.byref(self._handle), hw_port.encode("ascii"), _SND_RAWMIDI_SYNC
        )
        if err < 0 or not self._handle:
            raise OSError(err, f"snd_rawmidi_open {hw_port}")

    def send_message(self, message: list[int]) -> None:
        payload = bytes(message)
        buf = ctypes.create_string_buffer(payload, len(payload))
        wrote = _libasound().snd_rawmidi_write(self._handle, buf, len(payload))
        if wrote < 0:
            raise OSError(wrote, "snd_rawmidi_write")
        _libasound().snd_rawmidi_drain(self._handle)

    def close_port(self) -> None:
        handle = self._handle
        self._handle = ctypes.c_void_p()
        if handle:
            _libasound().snd_rawmidi_close(handle)

    def delete(self) -> None:
        self.close_port()


class Bridge:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        chan = (MIDI_CHANNEL - 1) & 0x0F
        self.cache: dict[tuple, list[int]] = {
            ("note", chan, STOP_NOTE): [0x90 | chan, STOP_NOTE, RED],
        }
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
            if key[0] == "note" and key[2] == STOP_NOTE:
                vel = out[2]
                out = [out[0], out[1], OFF if vel not in (0, OFF, QLC_OFF) else RED]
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
    tapper = TempoTapper()
    feedback_in = rtmidi.MidiIn()
    feedback_in.open_virtual_port(VIRTUAL_PORT)
    feedback_in.ignore_types(sysex=True, timing=True, active_sense=True)
    feedback_in.set_callback(bridge.on_feedback)
    print(f"[LCXL] feedback input: {VIRTUAL_PORT} (template {TEMPLATE}, channel {MIDI_CHANNEL})", flush=True)

    qlc_out = rtmidi.MidiOut()
    qlc_out.open_virtual_port(INPUT_PORT)
    print(f"[LCXL] qlc output: {INPUT_PORT}", flush=True)

    def on_hardware(event, _data=None) -> None:
        raw = list(event[0])
        fwd = forward_to_qlc(raw)
        if fwd is not None:
            try:
                qlc_out.send_message(fwd)
            except Exception as exc:
                print(f"[LCXL] qlc send failed: {exc!r}", flush=True)
        if len(raw) < 3:
            return
        status, data1, data2 = raw[0] & 0xF0, raw[1] & 0x7F, raw[2] & 0x7F
        if status == 0xB0 and data1 in KNOB_LED_INDEX:
            bridge.on_feedback((raw, 0))
            if data1 == TEMPO_CC:
                tapper.on_cc(data2, time.monotonic())
        elif status in (0x90, 0x80) and data1 == STOP_NOTE:
            vel = data2 if status == 0x90 else 0
            bridge.on_feedback(([0x90 | (raw[0] & 0x0F), STOP_NOTE, vel], 0))

    # One MidiIn used only to list ports. Opening a new client every poll leaks.
    scanner = rtmidi.MidiIn()
    knob_in = None
    knob_in_name = None

    def send_tap(message: list[int]) -> None:
        try:
            qlc_out.send_message(message)
        except Exception as exc:
            print(f"[LCXL] tempo tap failed: {exc!r}", flush=True)

    tempo_stop = threading.Event()

    def serve_tempo() -> None:
        while not tempo_stop.is_set():
            now = time.monotonic()
            messages = tapper.poll(now)
            for message in messages:
                send_tap(message)
                print(f"[LCXL] tempo tap {message}", flush=True)
            if tempo_stop.is_set():
                return
            tapper.wait_until_due(time.monotonic())

    tempo_thread = threading.Thread(target=serve_tempo, name="lcxl-tempo", daemon=True)
    tempo_thread.start()
    while running:
        found = physical_rawmidi_port()
        try:
            names = list(scanner.get_ports())
        except Exception as exc:
            print(f"[LCXL] port scan failed: {exc!r}", flush=True)
            names = []
        tap_idx = physical_lcxl_index(names)
        tap_name = names[tap_idx] if tap_idx is not None else None
        if bridge.out_name and found != bridge.out_name:
            with bridge.lock:
                gone = bridge.close_out()
            print(f"[LCXL] disconnected: {gone}", flush=True)
        if found is not None and bridge.out_name is None:
            try:
                port = RawMidiOut(found)
            except Exception as exc:
                print(f"[LCXL] open failed: {found}: {exc!r} (will retry)", flush=True)
            else:
                with bridge.lock:
                    bridge.out, bridge.out_name = port, found
                print(f"[LCXL] connected: {found}", flush=True)
                bridge.replay()
        apply_qlc_links()
        if knob_in_name and tap_name != knob_in_name:
            _close_midi(knob_in)
            knob_in, knob_in_name = None, None
            print(f"[LCXL] knob tap closed", flush=True)
        if tap_name is not None and knob_in_name is None:
            tap = rtmidi.MidiIn()
            try:
                tap.open_port(tap_idx, "LCXL knob tap")
            except Exception as exc:
                print(f"[LCXL] knob tap failed: {tap_name}: {exc!r}", flush=True)
                _close_midi(tap)
            else:
                tap.ignore_types(sysex=True, timing=True, active_sense=True)
                tap.set_callback(on_hardware)
                knob_in, knob_in_name = tap, tap_name
                print(f"[LCXL] knob tap: {tap_name}", flush=True)
        time.sleep(POLL_INTERVAL)

    tempo_stop.set()
    with tapper._cv:
        tapper._cv.notify()
    tempo_thread.join(timeout=1.0)
    with bridge.lock:
        bridge.send(reset_leds(MIDI_CHANNEL))
        bridge.close_out()
    _close_midi(knob_in)
    _close_midi(scanner)
    _close_midi(feedback_in)
    _close_midi(qlc_out)
    print("[LCXL] stopped", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
