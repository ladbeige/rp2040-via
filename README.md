# rp2040-via

A Claude Code skill that builds QMK + VIA firmware for hand-wired RP2040 keyboards, macro pads and foot pedals (Waveshare RP2040-Tiny, RP2040-Zero, Pico, KB2040 and similar).

Why: with VIA you remap keys in the browser at usevia.app. No reflashing to change a key, and no KMK/CircuitPython needed.

## Use it with Claude Code

Copy or clone this folder into `~/.claude/skills/rp2040-via`, then ask Claude something like:

> make my RP2040 macro pad work with VIA

## Use the script directly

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
