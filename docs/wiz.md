# WiZ

wizbridge remains a **separate** program (see the wiz-bridge repository). This repo does not modify production wizbridge in 0.1.

## Role

QLC+ Art-Net universe 0 → wizbridge → WiZ local UDP (`setPilot` / `getPilot`).

## OLED

`WiZ {online}/{expected}` from status fusion, not from “we sent Art-Net”.

Diagnostics page: per-fixture OK / `--` and RSSI when known.

WIZ → INFO: lamps join the AP slowly after boot and then show in DEVICES. If a lamp is still missing after 10 minutes, power-cycle it. K2 back.

## Cold boot

See `docs/networking.md`. Show `WAIT` while AP is up but lamps have not joined. No automatic network restart.

## Expected count

`config` `wiz.expected` (default 6). UI must not hardcode six lamps.

## DMX channel mode

The bridge default is **legacy** (`Dim, R, G, B, White Mode, CTC`) via `Environment=WIZBRIDGE_CHANNEL_MODE=legacy` in `wizbridge.service`. Slot addresses stay 6 channels.

For PAR-compatible `R, G, B, W, Amber, UV` (QLC mode `6ch RGBWAUV`, used by `chaser-lab.qxw`), leave the unit file alone and add a drop-in:

```
/etc/systemd/system/wizbridge.service.d/channel-mode.conf
```

```
[Service]
Environment=WIZBRIDGE_CHANNEL_MODE=par6
```

Then `sudo systemctl daemon-reload` and restart the bridge the same way WIZ CONTROL does (`light-console-wiz bridge-stop` / `bridge-start`). Confirm `journalctl -u wizbridge` shows `WiZ channel mode: par6`.

Back to legacy: delete the drop-in or set `legacy` in it, reload, restart. Do not enable wizbridge at boot. Do not change this on the production Pi.
