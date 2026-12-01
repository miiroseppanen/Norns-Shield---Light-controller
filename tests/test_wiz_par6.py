"""WiZ PAR-compatible channel mode (R,G,B,W,Amber,UV). Pure mapping tests, no sockets."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRIDGE_PATH = ROOT / "services/wiz/wiz_artnet_bridge.py"


def _load():
    spec = importlib.util.spec_from_file_location("wiz_artnet_bridge_par6", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load()


def _pilot(ch, mode):
    B.WIZ_CHANNEL_MODE = mode
    state = B.decode_wiz_channels(ch)
    if state[0] == 0:
        return {"state": False}
    return B.build_on_params(*state)


def test_parse_channel_mode_defaults_to_legacy():
    assert B.parse_channel_mode("") == B.CHANNEL_MODE_LEGACY
    assert B.parse_channel_mode("nonsense") == B.CHANNEL_MODE_LEGACY
    assert B.parse_channel_mode(" PAR6 ") == B.CHANNEL_MODE_PAR6
    assert B.parse_channel_mode("rgbwauv") == B.CHANNEL_MODE_PAR6


def test_legacy_mode_is_untouched():
    ch = (200, 10, 20, 30, 0, 99)
    B.WIZ_CHANNEL_MODE = B.CHANNEL_MODE_LEGACY
    assert B.decode_wiz_channels(ch) == ch


def test_par6_black_is_off():
    assert _pilot((0, 0, 0, 0, 0, 0), B.CHANNEL_MODE_PAR6) == {"state": False}


def test_par6_pure_colour_keeps_hue_and_level():
    assert _pilot((255, 0, 0, 0, 0, 0), B.CHANNEL_MODE_PAR6) == {
        "state": True, "r": 255, "g": 0, "b": 0, "dimming": 100}
    low = _pilot((0, 0, 26, 0, 0, 0), B.CHANNEL_MODE_PAR6)
    assert (low["r"], low["g"], low["b"]) == (0, 0, 255)
    assert low["dimming"] == B.level_to_wiz_dimming(26)


def test_par6_white_curve_eases_the_low_end():
    assert B.par6_white_level(0) == 0
    assert B.par6_white_level(255) == 255
    mid = B.par6_white_level(128)
    low = B.par6_white_level(64)
    assert low < 64 < mid < 128
    assert B.par6_white_level(40) < B.par6_white_level(80) < B.par6_white_level(160)
    p_linish = _pilot((0, 0, 0, 64, 0, 0), B.CHANNEL_MODE_PAR6)
    p_full = _pilot((0, 0, 0, 255, 0, 0), B.CHANNEL_MODE_PAR6)
    assert p_linish["c"] == p_full["c"] == B.PAR6_WHITE_COLD
    assert 1 <= p_linish["dimming"] < p_full["dimming"] == 100
    assert p_linish["dimming"] < round(100 * 64 / 255)


def test_par6_white_only_uses_white_leds():
    p = _pilot((0, 0, 0, 255, 0, 0), B.CHANNEL_MODE_PAR6)
    assert p["state"] is True
    assert "temp" not in p
    assert (p["r"], p["g"], p["b"]) == B.PAR6_WHITE_RGB
    assert p["g"] < p["r"] and p["g"] < p["b"]
    assert p["c"] == B.PAR6_WHITE_COLD
    assert 0 < p["w"] == B.PAR6_WHITE_WARM < p["c"]
    assert p["dimming"] == 100
    low = _pilot((0, 0, 0, 77, 0, 0), B.CHANNEL_MODE_PAR6)
    assert low["c"] == p["c"]
    assert low["w"] == p["w"]
    assert 1 <= low["dimming"] < p["dimming"]
    fade = _pilot((0, 0, 0, 20, 0, 0), B.CHANNEL_MODE_PAR6)
    if fade.get("state"):
        assert fade["dimming"] <= 12


def test_legacy_white_still_uses_cct():
    p = _pilot((180, 0, 0, 0, 255, 128), B.CHANNEL_MODE_LEGACY)
    assert set(p) == {"state", "temp", "dimming"}
    assert "c" not in p


def test_par6_white_plus_amber_keeps_white_leds():
    white = _pilot((0, 0, 0, 255, 0, 0), B.CHANNEL_MODE_PAR6)
    both = _pilot((0, 0, 0, 255, 255, 0), B.CHANNEL_MODE_PAR6)
    assert both["c"] == white["c"] == B.PAR6_WHITE_COLD
    assert both["w"] == white["w"] == B.PAR6_WHITE_WARM
    assert both["dimming"] >= white["dimming"]
    assert both["r"] >= white["r"]
    assert both["g"] > white["g"]


def test_par6_white_with_colour_keeps_red():
    p = _pilot((255, 0, 0, 255, 0, 0), B.CHANNEL_MODE_PAR6)
    assert p["c"] == B.PAR6_WHITE_COLD
    assert p["r"] == 255
    assert p["g"] == 0


def test_par6_amber_and_uv_render_with_rgb():
    a = _pilot((0, 0, 0, 0, 255, 0), B.CHANNEL_MODE_PAR6)
    assert (a["r"], a["g"], a["b"]) == B.PAR6_AMBER_RGB
    assert a["g"] < 120
    uv = _pilot((0, 0, 0, 0, 0, 255), B.CHANNEL_MODE_PAR6)
    assert (uv["r"], uv["g"], uv["b"]) == B.PAR6_UV_RGB
    assert 0 < uv["r"] < uv["b"]
    assert uv["g"] < uv["r"]
    assert uv["dimming"] < B.level_to_wiz_dimming(255)
    peak = round(max(B.PAR6_UV_RGB) * B.PAR6_UV_LEVEL)
    assert uv["dimming"] == B.level_to_wiz_dimming(peak)
