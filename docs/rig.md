# Shield XL rig (chaser-lab)

Current lab show is `qlc/projects/chaser-lab.qxw`. OLED SHOWS copies that file onto `/home/light/shows/master.qxw` (`prepare_for_shield` + live U2 routing). Do not load the Mac source as the live engine.

Fixture definitions in this repo: `qlc/fixtures/`. Source of truth is Dropbox `Valot/Fixtures`.

## Patch

| Fixture | QLC Universe | DMX | Mode |
|---|---|---|---|
| WiZ 01–20 | 1 → loopback WiZ-bridge (par6) | 1–120 (slot N = (N−1)·6+1) | `6ch RGBWAUV` |
| PAR 1–4 (Oloaxolx) | 2 → AIR2DMX 192.168.50.107, Art-Net uni 1 | 1, 9, 17, 25 | `6ch` (fixture menu Chnd → 6CH) |
| Savukone Eurolite N-150 MK2 | 2 | 33 | 1 channel |
| Varytec 1 / 2 | 2 | 41 / 47 | `6 Channel` (fixture menu Chnd → Ch 6). Varytec 2’s display is broken; confirm the address with a test. |
| Stairville 01–12 | 2 | 53, 57, …, 97 (N = 53 + 4·(N−1)) | `4 Channel` (menu: Mode → DMX → address `d.053`…`d.097` → `4-ch`) |

Universe 2 must advertise **100** channels. Reloading chaser-lab through SHOWS keeps the incoming show’s `UniverseChannels` (and covers the fixture span if the attribute is missing). The old master’s smaller value must not win.

## Network

| Host | IPv4 | Role |
|---|---|---|
| Shield (`shieldxl-light.local`) | 192.168.50.102 | QLC + Light Console + wizbridge |
| AIR2DMX | 192.168.50.107 | Wired PAR + fog + Varytec + Stairville. MAC `3c:61:05:97:e1:93` |
| Other Art-Net node | 192.168.50.105 | **Not** AIR2DMX (`e6:6a:3d:73:dc:dc`) |
| Production Pi (`valot.local`) | 192.168.88.248 | LIGHT-CONTROL. Do not touch. |

QLC UI Universe 1 / XML ID 0 is WiZ Art-Net to `127.0.0.1`. Universe 2 / XML ID 1 unicasts Art-Net universe 1 to AIR2DMX.

## Launch Control XL

Use **User template 1**, MIDI channel 1.

`prepare_for_shield` rewrites Mac LCXL MIDI **input** to the bridge virtual output `LCXL QLC`, and **feedback** to `LCXL LEDs`. QLC never binds the physical LCXL, so hotplug does not require a QLC restart.

```xml
<Input Plugin="MIDI" Name="LCXL QLC" UID="" Line="1" Profile="Novation Launch Control XL"/>
<Feedback Plugin="MIDI" Name="LCXL LEDs" UID="" Line="3" Profile="Novation Launch Control XL"/>
```

`lcxl-led-bridge.service` starts at boot (Before=`qlcplus.service`, Wants= from `qlcplus`). `midi_wait` only **waits** for both virtual ports — systemd kills ExecStartPre forks. The bridge forwards physical notes/CCs to `LCXL QLC`, drives LEDs over raw MIDI, and replays the cache on reconnect. STOP is seeded red. BLACKOUT follows QLC feedback (UpperValue on, LowerValue off) with no local toggle.

| Env | Default | Meaning |
|---|---|---|
| `LCXL_LED_PORT` | `LCXL LEDs` | Virtual input QLC sends feedback to |
| `LCXL_QLC_PORT` | `LCXL QLC` | Virtual output QLC reads as input |
| `LCXL_DEVICE_MATCH` | `Launch Control XL` | Hardware port (HUI and virtual ports excluded) |
| `LCXL_RAWMIDI` | (from `amidi -l`) | Override e.g. `hw:3,0,0` |
| `LCXL_TEMPLATE` | `0` | User template 1 |
| `LCXL_MIDI_CHANNEL` | `1` | Template MIDI channel (reset CC) |

Button off = dark (`LowerValue` colour 12). On: colour buttons and Valko-flash yellow, chasers green, SAVU amber, BLACKOUT red (QLC sends UpperValue 30 / LowerValue 24, and the bridge forwards that velocity). STOP ALL is always red and goes dark while held. Knob LEDs follow the hardware CC (QLC sliders do not emit MIDI feedback): dark at 0, then dim red → red → amber → yellow → green at the top.

One-page shows must have Virtual Console page 0 selected (`VC_PAGE|0`). Fader 8 is Grand Master; keep it up. BLACKOUT and Simple Desk channel overrides both look like “MIDI does nothing”.

| Control | Function |
|---|---|
| Knob row 1, knobs 1–6 | WiZ R G B W A UV |
| Knob row 1, knob 7 (CC19) | Valko vilke |
| Knob row 1, knob 8 (CC20) | Tempo. Center ≈ 120 BPM, fully left ≈ 30 (quarter time), fully right ≈ 240 (double time). The bridge still forwards the CC and lights the LED, and after 150 ms of stillness sends a primer tap plus three Note On/Off taps (ch 1, note 120) spaced at `60000/BPM` ms. QLC 5.2.2 has no BPM WebSocket command and does not load `<ControlBPM>`, so these taps do not move chaser tempo on this build. |
| Knob row 2, knobs 1–6 | PAR R G B W A UV |
| Knob row 2, knob 7 (CC35) | Punaoranssi vilke |
| Knob row 2, knob 8 (CC36) | Syaani virta |
| Knob row 3, knobs 1–6 | Varytec + Stairville R G B W; Varytec A UV |
| Knob row 3, knob 7 (CC55) | Sininen vilke |
| Knob row 3, knob 8 (CC56) | Meri ja hehku |
| Faders 1–4 | All fixtures R G B W (incl. Stairville RGBW) |
| Faders 5–6 | A / UV on fixtures that have those channels |
| Fader 7 | Fog |
| Fader 8 | Grand Master |
| Top buttons | Punainen, Vihreä, Sininen, Valkoinen, Oranssi, Violetti, SAVU (pidä), BLACKOUT — same columns as faders R G B W A UV Fog GM |
| Bottom buttons | WiZ kierto, PAR kierto, Lämmin hengitys, Sininen hengitys, Tähtitaivas, Oranssit harvoin, Valkoiset harvoin, STOP ALL |

Taught QLC input channels (Universe 0, User template 1): knobs CC 13–20 / 29–36 / 49–56, faders CC 77–84, top notes 188/190/192/193/195/197/199/176, bottom 200/202/204/205/207/209/211/212. Tempo's tap is note 120 (QLC channel 248) on the SpeedDial widget.

The 18 chasers, including startup, are `<Tempo>Beats</Tempo>` with step times doubled from the previous time-based show. At the workspace BPM of 120 they match that timing. Syaani virta (1420) ping-pongs a cyan wave. Meri ja hehku (1435) is 14 random fields.

## WiZ bridge: par6 vs legacy

chaser-lab patches WiZ as `6ch RGBWAUV` (`R, G, B, W, Amber, UV`). The Shield drop-in must be `WIZBRIDGE_CHANNEL_MODE=par6`. Switching back to the older `Dim, R, G, B, White Mode, CTC` layout is documented in [`docs/wiz.md`](wiz.md). Do not enable wizbridge at boot. Do not change this on the production Pi.
