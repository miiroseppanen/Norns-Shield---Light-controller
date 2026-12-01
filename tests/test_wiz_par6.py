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


def test_par6_white_only_uses_white_leds():
    p = _pilot((0, 0, 0, 77, 0, 0), B.CHANNEL_MODE_PAR6)
    assert set(p) == {"state", "temp", "dimming"}
    assert abs(p["temp"] - B.PAR6_WHITE_TEMP_K) <= 20
    assert p["dimming"] == B.level_to_wiz_dimming(77)


def test_par6_white_with_colour_desaturates():
    p = _pilot((255, 0, 0, 255, 0, 0), B.CHANNEL_MODE_PAR6)
    assert p["r"] == 255 and 0 < p["g"] == p["b"] < 255


def test_par6_amber_and_uv_render_with_rgb():
    a = _pilot((0, 0, 0, 0, 255, 0), B.CHANNEL_MODE_PAR6)
    assert (a["r"], a["g"], a["b"]) == B.PAR6_AMBER_RGB
    uv = _pilot((0, 0, 0, 0, 0, 255), B.CHANNEL_MODE_PAR6)
    assert (uv["r"], uv["g"], uv["b"]) == B.PAR6_UV_RGB
