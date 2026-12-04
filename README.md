# APC Mini LEDs

Not affiliated with AKAI Professional.

Desktop app that drives the RGB pads and side-button LEDs on an **AKAI APC mini mk2** plugged in over USB. The window is a live mirror of the hardware: paint from the screen, or from the pads themselves.

This machine currently enumerates the mk2 as ALSA `hw:mk2,0,0` (`APC mini mk2 Control`).

## Run

```bash
cd ~/Documents/apc-mini-leds
./run.sh
```

Opens a GTK window on `http://127.0.0.1:8770/`. Other modes:

```bash
./run.sh --web          # Firefox/system browser instead of the GTK shell
./run.sh --headless     # HTTP only
./run.sh --demo         # UI without MIDI hardware
./run.sh --test         # chase the real LEDs, then exit
./run.sh --effect fire
```

No pip packages. Needs system Python 3, ALSA (`libasound`), and for the window: `python3-gi`, GTK 3, WebKit2.

## What it talks

MIDI on the **Control** port, after the official introduction SysEx (`F0 47 7F 4F 60 …`).

| Surface | MIDI | LED |
|---|---|---|
| 8×8 pads | notes `0–63` (0 = bottom-left) | RGB palette velocity **or** SysEx `0x24` custom RGB |
| Track buttons | notes `0x64–0x6B` | red, off / on / blink |
| Scene launch | notes `0x70–0x77` | green, off / on / blink |
| Shift | note `0x7A` | none |
| Faders | CC `0x30–0x38` | input only |

Pad behaviour is the MIDI channel: solid 10–100%, pulse, or blink, per the mk2 communications protocol v1.0.

## Hardware while the app is open

Red row: Paint, Erase, Toggle, Pick, Fill, Random, Blackout, Identify.

Green row: Paint, Rainbow, Plasma, Fire, Rain, Sparkle, Scanner, Life.

Shift + pad copies that pad's colour. Faders can optionally drive RGB / effect speed / master brightness.

Click a preset slot to load it; Shift-click to save (stored in `~/.config/apc-mini-leds/presets.json`).
