from pathlib import Path

from light_console.output.mutate import (
    patch_managed_artnet,
    preserve_managed_universe,
    set_artnet_universe_channels,
    universe_channels,
)
from light_console.output.routing import parse_output_routes
from light_console.output.targets import AIR2DMX_FALLBACK_IP, TargetId, apply_plan_for
from light_console.qxw import prepare_for_shield, virtual_console_page_index

ROOT = Path(__file__).resolve().parents[1]
CHASER = ROOT / "qlc/projects/chaser-lab.qxw"
FIXTURES = ROOT / "qlc/fixtures"


def test_chaser_lab_is_qlc_xml_without_ns_prefixes():
    raw = CHASER.read_bytes()
    text = raw.decode("utf-8")
    assert raw[:5] == b"<?xml"
    assert "<!DOCTYPE Workspace>" in text
    assert "ns0:" not in text
    assert 'xmlns="http://www.qlcplus.org/Workspace"' in text
    assert universe_channels(text, 1) == 52


def test_fixture_profiles_are_qlc_xml():
    expected = {
        "WiZ RGB.qxf": ("6 Channel", "6ch RGBWAUV"),
        "Oloaxolx 60w Battery Led Par Spot.qxf": ("8ch", "6ch"),
        "Varytec Battery Event Par IP65 6in1.qxf": ("6 Channel", "9 Channel", "11 Channel"),
    }
    for name, modes in expected.items():
        text = (FIXTURES / name).read_text(encoding="utf-8")
        assert "ns0:" not in text
        assert "<!DOCTYPE FixtureDefinition>" in text
        for mode in modes:
            assert f'<Mode Name="{mode}">' in text


def test_prepare_chaser_lab_binds_lcxl_and_keeps_capacity():
    original = CHASER.read_text(encoding="utf-8")
    prepared = prepare_for_shield(original)
    assert original == CHASER.read_text(encoding="utf-8")
    assert "192.168.88.248" not in prepared
    assert 'Name="Launch Control XL Launch Contro"' in prepared
    assert 'UID="1-1.4:0"' in prepared
    assert 'Profile="Novation Launch Control XL"' in prepared
    assert (
        '<Feedback Plugin="MIDI" Name="LCXL LEDs" '
        'UID="" Line="3" Profile="Novation Launch Control XL"/>'
    ) in prepared
    assert 'Channel="188" LowerValue="24" UpperValue="124"' in prepared
    assert 'Channel="212" LowerValue="24" UpperValue="30"' in prepared
    assert 'Channel="176" LowerValue="24" UpperValue="30"' in prepared
    assert 'Channel="13"/>' in prepared
    assert 'Channel="77" UpperValue="0"' in prepared
    assert virtual_console_page_index(prepared) == 0
    assert universe_channels(prepared, 1) == 52
    routes = parse_output_routes(prepared)
    assert routes[0].output_ip == "127.0.0.1"


def test_reload_chaser_lab_keeps_live_air2dmx_and_incoming_channels():
    original = CHASER.read_text(encoding="utf-8")
    prepared = prepare_for_shield(original)
    plan = apply_plan_for(TargetId.AIR2DMX, AIR2DMX_FALLBACK_IP, lan_uid="192.168.88.246")
    current = set_artnet_universe_channels(patch_managed_artnet(prepared, plan), 1, 33)
    merged = preserve_managed_universe(prepared, current)
    assert universe_channels(merged, 1) >= 52
    assert parse_output_routes(merged)[1].output_ip == AIR2DMX_FALLBACK_IP
    assert 'UID="1-1.4:0"' in merged
    assert parse_output_routes(merged)[0].output_ip == "127.0.0.1"
