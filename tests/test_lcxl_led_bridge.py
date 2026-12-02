"""LCXL LED bridge: pure mapping tests. No MIDI ports are opened."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("lcxl_led_bridge", ROOT / "services/lcxl/lcxl_led_bridge.py")
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def test_knob_zero_is_dark_and_top_is_green():
    assert L.knob_colour(0) == L.OFF
    assert L.knob_colour(127) == L.GREEN


def test_knob_colour_rises_monotonically_through_red_amber_yellow_green():
    order = [L.OFF, L.RED_LOW, L.RED, L.AMBER, L.YELLOW, L.GREEN]
    seen = [L.knob_colour(v) for v in range(128)]
    ranks = [order.index(c) for c in seen]
    assert ranks == sorted(ranks)
    assert set(seen) == set(order)


def test_physical_port_skips_hui_and_virtual():
    names = [
        "Midi Through Port-0",
        "Launch Control XL HUI",
        "LCXL LEDs",
        "LCXL QLC",
        "Launch Control XL Launch Contro",
    ]
    assert L.physical_lcxl_index(names) == 4
    assert L.is_physical_lcxl("Launch Control XL Launch Contro")
    assert not L.is_physical_lcxl("Launch Control XL HUI")
    assert not L.is_physical_lcxl("LCXL LEDs")
    assert not L.is_physical_lcxl("LCXL QLC")
    assert not L.is_physical_lcxl("RtMidiIn Client:LCXL knob tap")


def test_knob_led_index_rows():
    assert L.KNOB_LED_INDEX[13] == 0 and L.KNOB_LED_INDEX[20] == 7
    assert L.KNOB_LED_INDEX[29] == 8 and L.KNOB_LED_INDEX[36] == 15
    assert L.KNOB_LED_INDEX[49] == 16 and L.KNOB_LED_INDEX[56] == 23


def test_knob_cc_becomes_set_led_sysex_for_template():
    key, out = L.translate([0xB0, 29, 127], template=0)
    assert key == ("knob", 29)
    assert out == [0xF0, 0x00, 0x20, 0x29, 0x02, 0x11, 0x78, 0, 8, L.GREEN, 0xF7]


def test_stop_all_is_red_idle_and_dark_while_pressed():
    bridge = L.Bridge()
    sent = []

    class Out:
        def send_message(self, m):
            sent.append(list(m))

    bridge.out = Out()
    assert bridge.cache[("note", 0, 84)][2] == L.RED
    bridge.on_feedback(([0x90, 84, 15], 0))
    assert sent[-1] == [0x90, 84, L.OFF]
    bridge.on_feedback(([0x90, 84, 0], 0))
    assert sent[-1] == [0x90, 84, L.RED]
    n = len(sent)
    bridge.on_feedback(([0x90, 84, 12], 0))
    assert sent[-1] == [0x90, 84, L.RED]
    assert len(sent) == n + 1
    bridge.on_feedback(([0x90, 84, 24], 0))
    assert sent[-1] == [0x90, 84, L.RED]


def test_blackout_follows_qlc_feedback_without_a_local_toggle():
    bridge = L.Bridge()
    sent = []

    class Out:
        def send_message(self, m):
            sent.append(list(m))

    bridge.out = Out()
    bridge.on_feedback(([0x90, 48, 30], 0))
    assert sent[-1] == [0x90, 48, 30]
    bridge.on_feedback(([0x90, 48, 24], 0))
    assert sent[-1] == [0x90, 48, 24]
    bridge.on_feedback(([0x90, 48, 30], 0))
    assert sent[-1] == [0x90, 48, 30]
    bridge.on_feedback(([0x80, 48, 0], 0))
    assert sent[-1] == [0x90, 48, 0]


def test_amidi_list_picks_midi1_not_hui():
    text = (
        "Dir Device    Name\n"
        "IO  hw:3,0,0  Launch Control XL Launch Contro\n"
        "IO  hw:3,0,1  Launch Control XL HUI\n"
    )
    rows = L.parse_amidi_list(text)
    assert rows[0] == ("hw:3,0,0", "Launch Control XL Launch Contro")
    assert L.physical_rawmidi_port(rows) == "hw:3,0,0"
    assert L.is_physical_rawmidi("hw:3,0,1", "Launch Control XL HUI") is False


def test_button_note_passes_through_and_note_off_is_dark():
    assert L.translate([0x90, 60, 15]) == (("note", 0, 60), [0x90, 60, 15])
    assert L.translate([0x80, 60, 64]) == (("note", 0, 60), [0x90, 60, 0])


def test_faders_and_other_messages_are_ignored():
    assert L.translate([0xB0, 77, 100]) is None
    assert L.translate([0xC0, 1]) is None
    assert L.translate([0xF8]) is None


def test_close_out_releases_port():
    closed = []

    class Out:
        def close_port(self):
            closed.append("close")

        def delete(self):
            closed.append("delete")

    bridge = L.Bridge()
    bridge.out = Out()
    bridge.out_name = "Launch Control XL Launch Contro"
    gone = bridge.close_out()
    assert gone == "Launch Control XL Launch Contro"
    assert bridge.out is None
    assert closed == ["close", "delete"]


ACONNECT_BOOT = """
client 0: 'System' [type=kernel]
    0 'Timer           '
client 14: 'Midi Through' [type=kernel]
    0 'Midi Through Port-0'
client 28: 'Launch Control XL' [type=kernel,card=3]
    0 'Launch Control XL Launch Contro'
	Connecting To: 128:0
    1 'Launch Control XL HUI'
client 128: 'qlcplus' [type=user,pid=1599]
    0 '__QLC__         '
	Connected From: 28:0
client 132: 'python3' [type=user,pid=4000]
    0 'LCXL LEDs'
client 133: 'python3' [type=user,pid=4000]
    0 'LCXL QLC'
"""

ACONNECT_LINKED = """
client 28: 'Launch Control XL' [type=kernel,card=3]
    0 'Launch Control XL Launch Contro'
	Connecting To: 128:0
client 128: 'qlcplus' [type=user,pid=1599]
    0 '__QLC__         '
	Connecting To: 132:0
	Connected From: 28:0
client 132: 'python3' [type=user,pid=4000]
    0 'LCXL LEDs'
	Connected From: 128:0
"""

ACONNECT_STEAL = """
client 28: 'Launch Control XL' [type=kernel,card=3]
    0 'Launch Control XL Launch Contro'
	Connected From: 128:0
client 128: 'qlcplus' [type=user,pid=1599]
    0 '__QLC__         '
	Connecting To: 28:0
client 132: 'python3' [type=user,pid=4000]
    0 'LCXL LEDs'
"""


def test_forward_to_qlc_passes_notes_and_ccs_only():
    assert L.forward_to_qlc([0x90, 48, 127]) == [0x90, 48, 127]
    assert L.forward_to_qlc([0x80, 48, 64]) == [0x80, 48, 64]
    assert L.forward_to_qlc([0xB0, 77, 10]) == [0xB0, 77, 10]
    assert L.forward_to_qlc([0xC0, 1]) is None
    assert L.forward_to_qlc([0xF0, 0, 0xF7]) is None


def test_aconnect_attaches_qlc_feedback_to_virtual_port():
    ports = L.parse_aconnect_list(ACONNECT_BOOT)
    qlc = L.find_qlc_output(ports)
    leds = L.find_leds_input(ports)
    assert qlc is not None and leds is not None
    assert qlc.port_name == "__QLC__"
    assert leds.port_name == "LCXL LEDs"
    assert L.qlc_feedback_commands(ports) == [["aconnect", "128:0", "132:0"]]
    assert L.qlc_feedback_commands(L.parse_aconnect_list(ACONNECT_LINKED)) == []
    assert L.qlc_input_commands(ports) == [
        ["aconnect", "-d", "28:0", "128:0"],
        ["aconnect", "133:0", "128:0"],
    ]


def test_aconnect_drops_qlc_output_to_physical_lcxl():
    cmds = L.qlc_feedback_commands(L.parse_aconnect_list(ACONNECT_STEAL))
    assert cmds[0] == ["aconnect", "-d", "128:0", "28:0"]
    assert cmds[-1] == ["aconnect", "128:0", "132:0"]


def test_start_script_vendors_rtmidi_and_does_not_pkill():
    text = (ROOT / "packaging/start-lcxl-led-bridge.sh").read_text()
    assert "apt-get download python3-rtmidi libjack0" in text
    assert "lcxl_led_bridge.py" in text
    assert "pkill" not in text
    assert "flock -n" in text
    assert "@reboot" not in text
    assert "crontab" not in text


def test_replay_keeps_stop_red_and_does_not_light_blackout():
    bridge = L.Bridge()
    sent = []

    class Out:
        def send_message(self, m):
            sent.append(list(m))

    bridge.out = Out()
    assert ("note", 0, 48) not in bridge.cache
    bridge.replay()
    assert sent[0] == L.reset_leds(1)
    assert [0x90, 84, L.RED] in sent
    assert not any(len(m) > 2 and m[0] & 0xF0 == 0x90 and m[1] == 48 for m in sent)


def test_cache_keeps_last_value_per_led():
    bridge = L.Bridge()
    sent = []

    class Out:
        def send_message(self, m):
            sent.append(list(m))

    bridge.out = Out()
    bridge.on_feedback(([0xB0, 13, 10], 0))
    bridge.on_feedback(([0xB0, 13, 127], 0))
    bridge.on_feedback(([0x90, 60, 15], 0))
    assert bridge.cache[("knob", 13)][-2] == L.GREEN
    sent.clear()
    bridge.replay()
    assert sent[0] == L.reset_leds(1)
    assert len(sent) == 1 + len(bridge.cache)
    assert [0x90, 84, L.RED] in sent


def test_tempo_center_is_120_and_ends_are_quarter_and_double():
    assert L.tempo_bpm(64) == 120
    assert L.tempo_bpm(0) == 30
    assert L.tempo_bpm(127) == 240
    assert L.tempo_bpm(-5) == 30
    assert L.tempo_bpm(200) == 240


def test_tempo_waits_for_debounce_then_spaces_taps():
    tapper = L.TempoTapper()
    tapper.on_cc(64, now=0.0)
    assert tapper.poll(0.149) == []
    assert tapper.poll(0.150) == L.tempo_tap_pair()
    assert tapper.poll(0.649) == []
    assert tapper.poll(0.650) == L.tempo_tap_pair()
    assert tapper.poll(1.150) == L.tempo_tap_pair()
    assert tapper.poll(1.650) == L.tempo_tap_pair()
    assert tapper.poll(2.0) == []


def test_tempo_change_cancels_the_series_and_reschedules():
    tapper = L.TempoTapper()
    tapper.on_cc(64, now=0.0)
    assert tapper.poll(0.150) == L.tempo_tap_pair()
    tapper.on_cc(0, now=0.200)
    assert tapper.poll(0.349) == []
    assert tapper.poll(0.350) == L.tempo_tap_pair()
    assert tapper.poll(0.650) == []
    assert tapper.seconds_until(0.350) == 2.0
