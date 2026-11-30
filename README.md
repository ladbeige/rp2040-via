# rp2040-via

A Claude Code skill that builds QMK + VIA firmware for hand-wired RP2040 keyboards, macro pads and foot pedals (Waveshare RP2040-Tiny, RP2040-Zero, Pico, KB2040 and similar).

Why: with VIA you remap keys in the browser at usevia.app. No reflashing to change a key, and no KMK/CircuitPython needed.

## Use it with Claude Code

Copy or clone this folder into `~/.claude/skills/rp2040-via`, then ask Claude something like:

> make my RP2040 macro pad work with VIA

## Fast path: universal firmware (any wiring, any layout)

One firmware for every RP2040 board. It scans every pin against every other pin and against ground, so direct pins, COL2ROW, ROW2COL and diode-less boards all work, and you don't need to know your pins.

```
python scripts/rp2040via.py universal --out out          # build once, flash it
# every key now types "<row> <col>": press each key once, left to right, top to bottom, save the lines to keys.txt
python scripts/rp2040via.py layout --name "My Board" --preset 60_ansi --positions keys.txt --out out
```

Presets: `60_ansi`, `65_ansi`, `75_ansi`, `tkl_ansi`, `full_ansi`, `numpad`. You can also use `--kle file.json` (any layout from keyboard-layout-editor.com) or `--grid 1x5`. `layout` writes the VIA definition (`<name>_via.json`, which loads in the Design tab) and builds `rp2040via_universal_<name>.uf2` with a QWERTY keymap from the legends built in. Flash that, load the JSON, and remap the rest in VIA.

Status: the any-to-any scan is tested on hardware (5-switch pedal on a Waveshare RP2040-Tiny). The built-in legend keymap and the 60–100% presets compile but are not yet tested on a real board. GP23–25 are skipped (Pico internals). Reports welcome.

## Use the script directly (per-board firmware)

Requirements:

- Python 3.8+
- QMK MSYS on Windows, or the `qmk` CLI elsewhere
- A `qmk_firmware` checkout from late 2022 or newer (set `$QMK_HOME` or pass `--qmk-home`; default is `~/qmk_firmware`)

Check your setup:

```
python scripts/rp2040via.py check
```

Find out which pin each key is on. This builds a test firmware: flash it, press each key and hit Enter after each one, then read the pin map (a=GP0 ... z=GP25, 1..4=GP26..GP29).

```
python scripts/rp2040via.py pintest --maker yourname --out out
```

Make a direct-wired pedal (one pin per key, in key order, with default keys):

```
python scripts/rp2040via.py make --maker yourname --name "My Pedal" --direct GP13,GP12,GP11,GP10,GP9 --keys B,E,I,G,E --out out
```

Make a matrix pad:

```
python scripts/rp2040via.py make --maker yourname --name "My Pad" --rows GP2,GP3 --cols GP4,GP5,GP6 --diode COL2ROW --keys MPLY,VOLU,VOLD,MUTE,MNXT,MPRV --out out
```

Flash the result (waits for the board in bootloader mode):

```
python scripts/rp2040via.py flash out/yourname_my_pedal_via.uf2
```

## Loading it in VIA

Use Chrome or Edge (VIA needs WebHID).

1. Open usevia.app and go to Settings, then turn on Show Design tab.
2. Go to the Design tab and Load the generated `*_via.json`.
3. Click Authorize device and pick your board.

## Re-flashing later

Any of these puts the board in bootloader mode:

- Hold the first key while plugging in (bootmagic)
- Double-tap the reset button
- Hold BOOT while plugging in

## Troubleshooting

- VIA log shows "Receiving incorrect response for command" with replies shifted by one: two VIA tabs or apps are open. Close all but one, replug the board, and refresh.
- "Fetching v3 definition failed" is normal for a custom board. Ignore it.
- Nothing types: run `pintest`. Old configs may have stale pins.
- The USB ID is derived from the maker and name. Pass `--vid` / `--pid` to choose your own.

## Going back to KMK

Flash the CircuitPython .uf2 for your board (from circuitpython.org) in bootloader mode, then copy KMK back on.

## Credits

Built on [QMK](https://qmk.fm) and [VIA](https://www.caniusevia.com).
