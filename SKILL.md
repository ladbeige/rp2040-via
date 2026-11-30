---
name: rp2040-via
description: Make QMK + VIA firmware for any hand-wired RP2040 keyboard, macro pad or foot pedal (Waveshare RP2040-Tiny/Zero, Pico, KB2040, Sea-Picro...) so it can be remapped in VIA. Use when the user wants their RP2040 board "VIA enabled", wants to move from KMK/CircuitPython/Pog to VIA, needs to find which GPIO pins their keys are on, or needs to build/flash QMK for an RP2040 handwired board.
---

# RP2040 → QMK + VIA

Everything goes through `scripts/rp2040via.py` (Python 3, stdlib only). Run it with `py` on Windows, `python3` elsewhere. Pass `--qmk-home <path>` (before the subcommand) or set `QMK_HOME`.

## 1. Check the toolchain (never install without asking)

```
py scripts/rp2040via.py --qmk-home <qmk_firmware> check
```

- **Windows:** QMK MSYS at `C:\QMK_MSYS`. Before suggesting an install, check the Uninstall registry keys and `C:\QMK_MSYS`. **Never run an installer without the user's OK**: the QMK MSYS installer silently removes and reinstalls an existing copy.
- **qmk_firmware** must be late 2022 or newer for RP2040. The script checks for `platforms/chibios/vendors/RP`. If the user's copy is older, don't update it (it may hold their own keyboards). Ask, then clone a fresh one into a new folder:
  `git clone --depth 1 https://github.com/qmk/qmk_firmware <new>` then `git -C <new> submodule update --init --recursive --depth 1`.
- Elsewhere: the `qmk` CLI on PATH.

## Fast path: universal firmware (any wiring, any layout, no pins needed)

One `.uf2` works on every RP2040 board. It scans every pin against every other pin and against ground, so direct wiring, COL2ROW, ROW2COL and even diode-less boards all work without configuration.

1. Build it once: `py scripts/rp2040via.py --qmk-home <qmk> universal --out <dir>`. Flash it (step 4).
2. Every key starts as **POS**: pressing it types `<row> <col>`. Have the user open Notepad and **press every key once, in layout order: left to right, top to bottom**. Save the lines to a text file.
3. Make the VIA files:
   `py scripts/rp2040via.py layout --name "<Name>" --preset 60_ansi --positions keys.txt --out <dir>`
   - Presets: `60_ansi`, `65_ansi`, `75_ansi`, `tkl_ansi`, `full_ansi`, `numpad`.
   - `--kle file.json` takes any layout from keyboard-layout-editor.com (Download JSON).
   - `--grid 1x5` makes a plain macro pad or pedal layout.

   The key order in the layout must match the order the keys were pressed.
   This writes `<name>_via.json` and builds `rp2040via_universal_<name>.uf2`, which has the keymap from the legends built in (QWERTY, F-keys, nav, numpad, and Fn becomes MO(1)). Keys with unknown legends keep typing their position.
4. Flash `rp2040via_universal_<name>.uf2`. In VIA, load `<name>_via.json` in the **Design** tab and authorize the device. All further remapping happens in VIA.

**Status:** tested on a 5-switch pedal (Waveshare RP2040-Tiny). The universal firmware found every pin, and the layout page made the JSON. The per-board path works fully in VIA. Not yet tested: remapping in VIA on the universal firmware, the built-in legend keymap, and the 60–100% presets on a real board. Tell the user that.

Limits: GP23, GP24 and GP25 are skipped (Pico internals), and pins that read low at power-up are ignored. Use the per-board path below if a board needs those pins, encoders, RGB or a split.

## Per-board firmware

## 2. Find the pins

Existing configs (KMK `pog.json`/`code.py`, old QMK `info.json`, ZMK overlays) are hints only: **wiring is often redone, and old configs go stale.** For direct-wired boards (each switch between a GPIO and GND), confirm with the pin test:

```
py scripts/rp2040via.py --qmk-home <qmk> pintest --maker <maker> --out <dir>
```

Every GPIO types its own character (a=GP0 … z=GP25, 1–4=GP26–29). Flash it (step 4), then have the user open Notepad and **press each key once, in layout order, with Enter after each one**. Without the Enters the letters run together and you can't tell which key typed what. Each line gives you that key's pin.

Matrix boards (rows/cols with diodes): the pin test can't read a matrix. Get rows, cols and diode direction from the user's schematic or old config. The default is COL2ROW, with the diode band toward the row.

## 3. Generate + build

```
# direct wiring, pins in key order
py scripts/rp2040via.py --qmk-home <qmk> make --maker <maker> --name "<Name>" --direct GP13,GP12,GP11 --keys B,E,I --out <dir>
# matrix
py scripts/rp2040via.py --qmk-home <qmk> make --maker <maker> --name "<Name>" --rows GP0,GP1 --cols GP2,GP3,GP4 --diode COL2ROW --out <dir>
```

This writes `keyboards/<maker>/<name>/` (`keyboard.json`, `config.h`, `keymaps/via`) and `<dir>/<name>_via.json` (the VIA v3 definition), then compiles `<dir>/<maker>_<name>_via.uf2`. Options:
- `--per-row N` wraps direct keys into rows in VIA.
- `--keys` sets the default keymap, using QMK names without `KC_` (MPLY, VOLU, F13…).
- `--vid/--pid` override the USB ID, which is otherwise derived from the maker and name.
- `--force` overwrites an existing keyboard folder.
- `--no-build` writes the files without compiling.

You get 4 VIA layers, bootmagic on key [0,0], and double-tap-reset to bootloader. Rebuild later with `build <maker>/<name>`.

## 4. Flash

```
py scripts/rp2040via.py flash <dir>/<file>.uf2
```

This waits up to 3 minutes for the `RPI-RP2` drive and copies the file onto it. Tell the user how to enter the bootloader:
- **First flash from KMK/CircuitPython:** hold BOOT on the board while plugging it in. Resetting over the serial REPL is unreliable when KMK owns the port.
- **Once our QMK firmware is on:** hold the first key while plugging in (bootmagic), or double-tap reset.

Check it worked: on Windows, `Get-PnpDevice -PresentOnly | ? InstanceId -match 'VID_<vid>&PID_<pid>'` should list the device with status OK.

## 5. VIA

Use usevia.app in Chrome or Edge (not Firefox).
1. **Settings**: turn on **Show Design tab** and turn off V2 definitions.
2. **Design**: **Load** `<name>_via.json`.
3. **Authorize device +**, then pick the board.

Troubleshooting:
- **"Fetching v3 definition failed"** is normal, because the board isn't in VIA's online repo.
- **"Receiving incorrect response for command"**, with each reply matching the *previous* command: two VIA clients are connected (two usevia tabs, or the desktop app). Close all but one, replug, and refresh.
- **The board loads but nothing types:** the pins are wrong. Run the pin test again.
- **Key Tester shows nothing:** the VIA tab must have focus, or use "Test Matrix".

## Going back

To return to KMK, flash the board's CircuitPython `.uf2` from circuitpython.org, then copy the KMK files back. Ask the user to keep their old KMK folder before you replace anything.

## Windows notes

`rp2040via.py` runs `qmk` inside QMK MSYS through a temp bash script with `MSYSTEM=MINGW64`. Don't pipe qmk commands through PowerShell `bash -lc '... | grep'`: the quoting breaks.
