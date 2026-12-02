# Shield XL Light Console

```
//      //  ////  // // /////     ////  ///// ////
//      // //     // //   //     //      //   // //
//      // // //  /////   //     //      //   ////
//      // //  // // //   //     //      //   // //
//////  //  ////  // //   //      ////   //   //  //
```

Operator UI and appliance control for **Raspberry Pi 4 + Denki Oto shieldXL**. QLC+ 5.2.2 is the show engine. This repository is a new console, not the production wiz-bridge Pi (`valot.local`) and not a Norns image.

Software identity is **0.6.0**. Live show on the Shield is **chaser-lab** (`qlc/projects/chaser-lab.qxw` → `/home/light/shows/master.qxw`).

## Split

```
Launch Control XL ──► lcxl-led-bridge ──► QLC  (virtual LCXL QLC / LCXL LEDs)
Launchpad Mini    ──► QLC MIDI
                           │
                      QLC+ headless
                      qlcplus-qml -w -o master.qxw
                           │
              Art-Net U1 loopback ──► wizbridge ──► WiZ
              Art-Net U2         ──► AIR2DMX   ──► PAR, fog, Varytec, Stairville
                           ▲
                 light-console (128×64 OLED, K1–K3, E1–E3)
```

QLC owns the show. Light Console owns the OLED, status, network/WiZ lifecycle, QLC start/stop, and shutdown. A UI crash must leave QLC running.

| Process | Role |
|---------|------|
| `qlcplus.service` | Show engine, Art-Net, MIDI, WebAccess `:9999` |
| `lcxl-led-bridge.service` | Virtual MIDI ports so QLC can keep LCXL across unplug |
| `light-console.service` | OLED + encoders; reconnects if QLC is late |
| `wizbridge.service` | Art-Net → WiZ; **not** enabled at boot |

## Mac simulator

The pygame window is a scaled **128×64** copy of the Shield framebuffer. There is no second UI.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[sim,dev]"
python -m simulator.run
```

| Key | Control |
|-----|---------|
| Q / A or ← → | E1 |
| W / S or ↑ ↓ | E2 |
| E / D or `,` `.` | E3 |
| Z or 1 | K1 |
| X or 2 | K2 |
| C or 3 | K3 |
| F1 | toggle QLC connected |
| ESC | quit |

K1 toggles PLAY ↔ MENU. PLAY: E1 master, E2 saturation, E3 hue. MENU: E1 select, K3 enter, K2 back.

Headless dump (no window):

```bash
python -m light_console.main --headless --dump-screen /tmp/oled.txt --screenshot /tmp/oled.ppm
```

```bash
python -m pytest
```

## Appliance

Host is `shieldxl-light` (currently `192.168.50.102` on the lab LAN). Do not deploy unless asked. Do not run installers against `valot.local`.

Boot order: LCXL LED bridge → `midi_wait` (wait only) → QLC loads `master.qxw` → Light Console. Details: [`docs/boot-sequence.md`](docs/boot-sequence.md).

Patch, LCXL map, and fixture addresses: [`docs/rig.md`](docs/rig.md). Installers: [`docs/installation.md`](docs/installation.md).

## Docs

| Doc | What |
|-----|------|
| [`docs/norns-ui-model.md`](docs/norns-ui-model.md) | PLAY / MENU, keys and encoders |
| [`docs/ui-architecture.md`](docs/ui-architecture.md) | UI layers |
| [`docs/architecture.md`](docs/architecture.md) | Process isolation |
| [`docs/qlc-integration.md`](docs/qlc-integration.md) | QLC WebSocket, `-w -o master.qxw` |
| [`docs/show-projects.md`](docs/show-projects.md) | Show XML vs machine IO |
| [`docs/wiz.md`](docs/wiz.md) | WiZ AP / wizbridge |
| [`docs/troubleshooting.md`](docs/troubleshooting.md) | Simulator and Shield failures |
| [`research/shieldxl.md`](research/shieldxl.md) | GPIO and hardware facts — do not guess pins |

`docs/cursor-*.md` files are task briefs, not operator docs.

## What this is not

- Not a DMX or show engine (do not replace QLC+)
- Not wizbridge, and not a vendor copy of it
- Not Norns OS or a Norns microSD image
- Not a deploy onto `valot.local` / `192.168.88.248`
