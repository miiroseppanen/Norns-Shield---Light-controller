import re
from pathlib import Path

from light_console.output.fixtures import parse_fixtures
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
    assert universe_channels(text, 1) == 100


def test_fixture_profiles_are_qlc_xml():
    expected = {
        "WiZ RGB.qxf": ("6 Channel", "6ch RGBWAUV"),
        "Oloaxolx 60w Battery Led Par Spot.qxf": ("8ch", "6ch"),
        "Varytec Battery Event Par IP65 6in1.qxf": ("6 Channel", "9 Channel", "11 Channel"),
        "Stairville Outdoor Stage PAR 12x4W Quad IR RGBW.qxf": (
            "4 Channel",
            "6 Channel",
            "8 Channel",
        ),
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
    assert 'Name="LCXL QLC"' in prepared
    assert 'Name="Launch Control XL Launch Contro"' not in prepared
    assert 'Profile="Novation Launch Control XL"' in prepared
    assert (
        '<Feedback Plugin="MIDI" Name="LCXL LEDs" '
        'UID="" Line="3" Profile="Novation Launch Control XL"/>'
    ) in prepared
    assert 'Channel="188" LowerValue="24" UpperValue="124"' in prepared
    assert 'Channel="212" LowerValue="24" UpperValue="30"' in prepared
    assert 'Channel="176" LowerValue="24" UpperValue="30"' in prepared
    # Flash pads share fader columns (R G B W A UV Fog); BLACKOUT/STOP stay on 8.
    assert (
        'Caption="Punainen" ID="125">' in prepared
        and 'Channel="188" LowerValue="24" UpperValue="124"' in prepared
    )
    assert 'Caption="Vihreä" ID="126">' in prepared
    assert 'Channel="190" LowerValue="24" UpperValue="124"' in prepared
    assert 'Caption="Sininen" ID="127">' in prepared
    assert 'Caption="Valkoinen" ID="128">' in prepared
    assert 'Caption="Oranssi" ID="129">' in prepared
    assert 'Caption="Violetti" ID="130">' in prepared
    assert 'Caption="SAVU (pidä)" ID="131">' in prepared
    assert 'Channel="199" LowerValue="24" UpperValue="126"' in prepared
    assert 'Caption="WiZ kierto" ID="132">' in prepared
    assert 'Channel="200" LowerValue="24" UpperValue="120"' in prepared
    assert 'Caption="PAR kierto" ID="140">' in prepared
    assert 'Channel="202" LowerValue="24" UpperValue="120"' in prepared
    assert 'Caption="Lämmin hengitys" ID="135">' in prepared
    assert 'Caption="Sininen hengitys" ID="136">' in prepared
    assert 'Caption="Tähtitaivas" ID="137">' in prepared
    assert 'Channel="207" LowerValue="24" UpperValue="120"' in prepared
    assert 'Caption="Oranssit harvoin" ID="138">' in prepared
    assert 'Channel="209" LowerValue="24" UpperValue="120"' in prepared
    assert 'Caption="Valkoiset harvoin" ID="139">' in prepared
    assert 'Channel="211" LowerValue="24" UpperValue="120"' in prepared
    assert 'Function ID="41" Type="Chaser" Name="startup" Path="Perus"' in prepared
    assert '<Adjust Attribute="0" Function="1135"/>' in prepared
    assert '<Adjust Attribute="0" Function="1258"/>' in prepared
    assert '<Adjust Attribute="0" Function="1381"/>' in prepared
    assert '<Adjust Attribute="0" Function="1420"/>' in prepared
    assert '<Adjust Attribute="0" Function="1435"/>' in prepared
    assert '<SpeedDial Caption="Tempo" ID="187">' in prepared
    assert "<ControlBPM>True</ControlBPM>" in prepared
    assert '<Input ID="1" Universe="0" Channel="248"/>' in prepared
    assert prepared.count("<Tempo>Beats</Tempo>") == 18
    assert "<Tempo>Time</Tempo>" not in prepared
    assert 'Caption="Valko vilke"' in prepared
    assert 'Caption="Punaoranssi vilke"' in prepared
    assert 'Caption="Sininen vilke"' in prepared
    assert 'Caption="Syaani virta"' in prepared
    assert 'Caption="Meri ja hehku"' in prepared
    # Column 7 is the vilke knobs. Column 8 is Tempo, Syaani virta, Meri ja hehku.
    assert 'Channel="19"/>' in prepared
    assert 'Channel="35"/>' in prepared
    assert 'Channel="55"/>' in prepared
    assert 'Channel="36"/>' in prepared
    assert 'Channel="56"/>' in prepared
    assert 'Channel="20"' not in prepared
    assert 'Channel="13"/>' in prepared
    assert 'Channel="77" UpperValue="0"' in prepared
    assert virtual_console_page_index(prepared) == 0
    assert universe_channels(prepared, 1) == 100
    routes = parse_output_routes(prepared)
    assert routes[0].output_ip == "127.0.0.1"


def test_chaser_lab_step_and_button_targets_exist():
    text = CHASER.read_text(encoding="utf-8")
    ids = set(re.findall(r'<Function ID="(\d+)"', text))
    steps = re.findall(r"<Step\b[^>]*>(\d+)</Step>", text)
    adjusts = re.findall(r'<Adjust\b[^>]*Function="(\d+)"', text)
    buttons = re.findall(r'<Function ID="(\d+)"/>', text)
    assert ids
    assert all(step in ids for step in steps)
    assert all(fn in ids for fn in adjusts)
    assert all(fn in ids or fn == "4294967295" for fn in buttons)
    assert 'Name="startup"' in text and "<Tempo>Beats</Tempo>" in text.split('Name="startup"', 1)[1][:200]


def test_chaser_lab_stairvilles_do_not_overlap_u2():
    fx = parse_fixtures(CHASER.read_text(encoding="utf-8"))
    stairs = [f for f in fx if f.name.startswith("Stairville")]
    assert [f.fixture_id for f in stairs] == list(range(27, 39))
    assert [f.start_1 for f in stairs] == list(range(53, 98, 4))
    assert all(f.universe_id == 1 and f.channels == 4 and f.mode == "4 Channel" for f in stairs)
    occupied: dict[tuple[int, int], str] = {}
    for f in fx:
        for ch in range(f.address, f.address + f.channels):
            key = (f.universe_id, ch)
            assert key not in occupied, f"overlap {occupied[key]} vs {f.name}"
            occupied[key] = f.name


def test_reload_chaser_lab_keeps_live_air2dmx_and_incoming_channels():
    original = CHASER.read_text(encoding="utf-8")
    prepared = prepare_for_shield(original)
    plan = apply_plan_for(TargetId.AIR2DMX, AIR2DMX_FALLBACK_IP, lan_uid="192.168.88.246")
    current = set_artnet_universe_channels(patch_managed_artnet(prepared, plan), 1, 33)
    merged = preserve_managed_universe(prepared, current)
    assert universe_channels(merged, 1) == 100
    assert parse_output_routes(merged)[1].output_ip == AIR2DMX_FALLBACK_IP
    assert 'Name="LCXL QLC"' in merged
    assert parse_output_routes(merged)[0].output_ip == "127.0.0.1"
