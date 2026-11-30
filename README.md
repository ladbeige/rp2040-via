# rp2040-via

Flash one file, press your keys, remap in VIA. Works with any hand-wired RP2040 keyboard, macro pad or pedal. No QMK install, no pin config.

![Pressing each key of a 5-key pedal fills in the layout page, then the VIA JSON is ready to download](docs/demo.gif)

*A real 5-key pedal on the layout page: each key press types its position, and the preview fills in.*

## Quick start (no tools)

1. Download `rp2040via_universal.uf2` from Releases (https://github.com/ladbeige/rp2040-via/releases/latest). Hold BOOT while plugging in the board, then drag the file onto the RPI-RP2 drive.
2. Open the layout page (https://ladbeige.github.io/rp2040-via/), click the box and press every key once, left to right and top to bottom.
3. Pick your layout (60%, 65%, 75%, TKL, full-size, numpad, a grid, or your own keyboard-layout-editor JSON) and download the VIA JSON.
4. Go to usevia.app in Chrome or Edge: Settings, then Show Design tab; Design, then Load the JSON; Authorize device; set keys in Configure. Keys show as POS until set.

## How it works

Every pin is scanned against every other pin and against ground, so direct wiring, COL2ROW, ROW2COL and diode-less boards all work. The matrix is 30 rows (driven pin) by 31 cols (read pin, with col 30 meaning ground). If there's no diode, only the lower-pin position is kept. GP23-25 are skipped (Pico internals), and pins that are low at power-up are ignored. Re-enter the bootloader with BOOT or a double-tap on reset.

## Status

Tested end to end on a 5-switch foot pedal (Waveshare RP2040-Tiny):

- Universal firmware: flashing, pin detection (all 5 switches found on the right pins), and making the VIA JSON on the layout page.
- Per-board firmware (`pintest` + `make`): built, flashed, connected and remapped in VIA.

Not tested yet: remapping in VIA on the universal firmware, full keyboards, and the 60–100% presets. Reports welcome via Issues.

## Advanced

### Use it with Claude Code (the skill)

Copy or clone this folder into `~/.claude/skills/rp2040-via`, then ask Claude something like:

> make my RP2040 macro pad work with VIA

### The script

Requirements: Python 3.8+. The `check`, `universal` and `layout --json-only` commands need no QMK. Building firmware needs QMK MSYS on Windows or the `qmk` CLI elsewhere, plus a `qmk_firmware` checkout from late 2022 or newer (set `$QMK_HOME` or pass `--qmk-home`; default is `~/qmk_firmware`).

```
python scripts/rp2040via.py check
python scripts/rp2040via.py universal --out out
python scripts/rp2040via.py layout --name "My Board" --preset 60_ansi --positions keys.txt --out out
python scripts/rp2040via.py layout --name "My Board" --preset 60_ansi --positions keys.txt --out out --json-only
```

- `check` verifies your setup.
- `universal` builds the universal firmware. Every key types "<row> <col>"; press each key once, left to right, top to bottom, and save the lines to `keys.txt`.
- `layout` takes presets `60_ansi`, `65_ansi`, `75_ansi`, `tkl_ansi`, `full_ansi`, `numpad`, or `--kle file.json` (any layout from keyboard-layout-editor.com), or `--grid 1x5`. It writes the VIA definition (`<name>_via.json`) and also builds `rp2040via_universal_<name>.uf2` with a QWERTY keymap from the legends built in.
- `--json-only` writes only the VIA JSON, with no QMK needed.

### Per-board firmware

Find out which pin each key is on. This builds a test firmware: flash it, press each key and hit Enter after each one, then read the pin map (a=GP0 ... z=GP25, 1..4=GP26..GP29).

```
python scripts/rp2040via.py pintest --maker yourname --out out
```

`matrixtest` and `matrixparse` help check a matrix wiring in the same way: build and flash the test firmware, then parse what it typed.

Make a direct-wired pedal (one pin per key, in key order, with default keys):

```
python scripts/rp2040via.py make --maker yourname --name "My Pedal" --direct GP13,GP12,GP11,GP10,GP9 --keys B,E,I,G,E --out out
```

Make a matrix pad:

```
python scripts/rp2040via.py make --maker yourname --name "My Pad" --rows GP2,GP3 --cols GP4,GP5,GP6 --diode COL2ROW --keys MPLY,VOLU,VOLD,MUTE,MNXT,MPRV --out out
```

`build` compiles an existing config, and `flash` writes the result (it waits for the board in bootloader mode):

```
python scripts/rp2040via.py flash out/yourname_my_pedal_via.uf2
```

### Re-flashing later

Any of these puts the board in bootloader mode: hold the first key while plugging in (bootmagic), double-tap the reset button, or hold BOOT while plugging in.

### Troubleshooting

- VIA log shows "Receiving incorrect response for command" with replies shifted by one: two VIA tabs or apps are open. Close all but one, replug the board, and refresh.
- "Fetching v3 definition failed" is normal for a custom board. Ignore it.
- Nothing types: run `pintest`. Old configs may have stale pins.
- The USB ID is derived from the maker and name. Pass `--vid` / `--pid` to choose your own.

### Going back to KMK

Flash the CircuitPython .uf2 for your board (from circuitpython.org) in bootloader mode, then copy KMK back on.

## Credits and license

Built on [QMK](https://qmk.fm) and [VIA](https://www.caniusevia.com). See the LICENSE file for the license.
