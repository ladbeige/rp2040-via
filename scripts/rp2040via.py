#!/usr/bin/env python3
"""rp2040via - QMK + VIA firmware for hand-wired RP2040 keyboards, macro pads and pedals.

Subcommands
  check     Find QMK (QMK MSYS on Windows, `qmk` elsewhere) and check qmk_firmware supports RP2040.
  pintest   Build a pin-finder firmware: every GPIO types its own character.
  make      Write a QMK keyboard + VIA keymap + VIA definition JSON for your pins.
  build     Compile a keyboard's VIA keymap to a .uf2.
  flash     Wait for the RPI-RP2 boot drive and copy a .uf2 onto it.

Run `python rp2040via.py <command> -h` for options.
"""
import argparse
import json
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

IS_WIN = os.name == "nt"
MSYS_BASH = Path(r"C:\QMK_MSYS\usr\bin\bash.exe")

# Pin test: GP0..GP29 -> a..z then 1..4
TEST_PINS = list(range(30))
TEST_CHARS = list(string.ascii_lowercase) + ["1", "2", "3", "4"]
TEST_KEYS = [f"KC_{c.upper()}" for c in string.ascii_lowercase] + ["KC_1", "KC_2", "KC_3", "KC_4"]


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def slug(s):
    return re.sub(r"[^a-z0-9_]+", "_", s.lower()).strip("_") or "kb"


def parse_pins(text):
    pins = []
    for p in re.split(r"[,\s]+", text.strip()):
        if not p:
            continue
        m = re.fullmatch(r"(?:GP|gp)?(\d{1,2})", p)
        if not m or int(m.group(1)) > 29:
            die(f"bad pin '{p}' (use GP0..GP29 or 0..29)")
        pins.append(f"GP{int(m.group(1))}")
    if not pins:
        die("no pins given")
    if len(set(pins)) != len(pins):
        die("a pin is listed twice")
    return pins


def default_ids(maker, name):
    letters = (re.sub(r"[^A-Za-z]", "", maker).upper() + "XX")[:2]
    vid = (ord(letters[0]) << 8) | ord(letters[1])
    pid = zlib.crc32(name.encode()) & 0xFFFF
    return f"0x{vid:04X}", f"0x{pid:04X}"


def qmk_home(arg):
    home = Path(arg or os.environ.get("QMK_HOME") or Path.home() / "qmk_firmware").expanduser()
    if not (home / "keyboards").is_dir():
        die(f"no qmk_firmware at {home} (pass --qmk-home)")
    if not (home / "platforms" / "chibios" / "vendors" / "RP").is_dir():
        die(f"{home} is too old for RP2040 (needs QMK from late 2022+). Clone a fresh copy into a NEW folder.")
    return home


def to_msys(p):
    p = str(Path(p).resolve())
    return "/" + p[0].lower() + p[2:].replace("\\", "/") if re.match(r"^[A-Za-z]:", p) else p


def run_qmk(home, args):
    """Run `qmk <args>` with QMK_HOME=home. Uses QMK MSYS bash on Windows via a script file (no quoting games)."""
    if IS_WIN:
        if not MSYS_BASH.exists():
            die("QMK MSYS not found at C:\\QMK_MSYS. Ask the user before installing it.")
        script = Path(tempfile.mkdtemp()) / "run.sh"
        script.write_text(
            f"export QMK_HOME='{to_msys(home)}'\ncd '{to_msys(home)}'\nqmk {' '.join(args)}\n", newline="\n"
        )
        env = dict(os.environ, MSYSTEM="MINGW64", CHERE_INVOKING="1")
        cmd = [str(MSYS_BASH), "-l", to_msys(script)]
    else:
        if not shutil.which("qmk"):
            die("`qmk` not on PATH. See https://docs.qmk.fm/newbs_getting_started")
        env = dict(os.environ, QMK_HOME=str(home))
        cmd = ["qmk", *args]
    proc = subprocess.run(cmd, env=env, cwd=home, capture_output=True, text=True, errors="replace")
    out = proc.stdout + proc.stderr
    return proc.returncode, out


def compile_kb(home, kb, km, out_dir):
    code, out = run_qmk(home, ["compile", "-kb", kb, "-km", km])
    uf2 = home / f"{kb.replace('/', '_')}_{km}.uf2"
    if code != 0 or not uf2.exists():
        errs = [l for l in out.splitlines() if "error" in l.lower()]
        print("\n".join(errs[-20:] or out.splitlines()[-30:]))
        die(f"compile failed for {kb}:{km}")
    out_dir.mkdir(parents=True, exist_ok=True)
    dest = out_dir / uf2.name
    shutil.copy2(uf2, dest)
    print(f"built {dest}  ({dest.stat().st_size} bytes)")
    return dest


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii", newline="\n")


def keyboard_json(maker, name, vid, pid, matrix_pins, layout, extra=None):
    kb = {
        "manufacturer": maker,
        "keyboard_name": name,
        "maintainer": slug(maker),
        "processor": "RP2040",
        "bootloader": "rp2040",
        "usb": {"vid": vid, "pid": pid, "device_version": "1.0.0"},
        "features": {"bootmagic": True, "extrakey": True, "mousekey": True},
        "bootmagic": {"matrix": [0, 0]},
        "matrix_pins": matrix_pins,
        "layouts": {"LAYOUT": {"layout": layout}},
    }
    if extra:
        kb.update(extra)
    return json.dumps(kb, indent=4) + "\n"


CONFIG_H = "#pragma once\n\n// Double-tap the reset button to enter the UF2 bootloader.\n#define RP2040_BOOTLOADER_DOUBLE_TAP_RESET\n"


# ---------------------------------------------------------------- commands
def cmd_check(a):
    if IS_WIN:
        print(f"QMK MSYS: {'found' if MSYS_BASH.exists() else 'NOT FOUND'} ({MSYS_BASH})")
    else:
        print(f"qmk CLI: {shutil.which('qmk') or 'NOT FOUND'}")
    home = qmk_home(a.qmk_home)
    print(f"qmk_firmware: {home} (RP2040 support OK)")
    code, out = run_qmk(home, ["--version"])
    print(f"qmk version: {out.strip().splitlines()[-1] if out.strip() else '?'}")


def cmd_pintest(a):
    home = qmk_home(a.qmk_home)
    kb = f"{slug(a.maker)}/pintest"
    d = home / "keyboards" / slug(a.maker) / "pintest"
    pins = [f"GP{n}" for n in TEST_PINS]
    vid, _ = default_ids(a.maker, "pintest")
    layout = [{"matrix": [0, i], "x": i, "y": 0} for i in range(len(pins))]
    write(d / "keyboard.json", keyboard_json(a.maker, "RP2040 pin test", vid, "0x7E57",
                                             {"direct": [pins]}, layout))
    write(d / "config.h", CONFIG_H)
    write(d / "keymaps" / "default" / "keymap.c",
          "#include QMK_KEYBOARD_H\n\nconst uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {\n"
          f"    [0] = LAYOUT({', '.join(TEST_KEYS)})\n}};\n")
    uf2 = compile_kb(home, kb, "default", Path(a.out))
    print("\nPin map (press a key, read the character):")
    for n, c in zip(TEST_PINS, TEST_CHARS):
        print(f"  {c} = GP{n}")
    print(f"\nFlash {uf2.name}, open a text editor, press each key once with Enter after it.")


MATRIXTEST_C = r"""// Matrix finder: drive each pin low in turn, see which others follow.
// Prints "<driven> <read>" + Enter for each new connection (one key at a time).
#include QMK_KEYBOARD_H
#include "matrix.h"

static const pin_t pins[] = { PIN_LIST };
#define NP (sizeof(pins) / sizeof(pins[0]))
static uint32_t seen[NP];      // connections already reported
static uint32_t last[NP];      // previous scan, for a 2-scan debounce
static uint32_t gnd_seen;      // pins tied straight to ground
static uint16_t queue[64];
static uint8_t qh, qt;

static void push(uint8_t d, uint8_t r) {
    uint8_t n = (uint8_t)((qh + 1) & 63);
    if (n != qt) { queue[qh] = (uint16_t)((d << 8) | r); qh = n; }
}

void matrix_init_custom(void) {
    for (uint8_t i = 0; i < NP; i++) gpio_set_pin_input_high(pins[i]);
}

bool matrix_scan_custom(matrix_row_t current_matrix[]) {
    uint32_t gnd = 0;
    for (uint8_t j = 0; j < NP; j++) if (!gpio_read_pin(pins[j])) gnd |= 1UL << j;
    for (uint8_t j = 0; j < NP; j++)
        if ((gnd & (1UL << j)) && !(gnd_seen & (1UL << j))) { gnd_seen |= 1UL << j; push(j, 255); }
    for (uint8_t i = 0; i < NP; i++) {
        if (gnd & (1UL << i)) continue;
        gpio_set_pin_output(pins[i]);
        gpio_write_pin_low(pins[i]);
        wait_us(30);
        uint32_t now = 0;
        for (uint8_t j = 0; j < NP; j++)
            if (j != i && !(gnd & (1UL << j)) && !gpio_read_pin(pins[j])) now |= 1UL << j;
        gpio_set_pin_input_high(pins[i]);
        wait_us(30);
        uint32_t stable = now & last[i];
        uint32_t fresh = stable & ~seen[i];
        for (uint8_t j = 0; j < NP; j++) if (fresh & (1UL << j)) push(i, j);
        seen[i] = (seen[i] | stable) & now;  // forget on release so a key can be re-reported
        last[i] = now;
    }
    current_matrix[0] = 0;
    return false;
}

static void send_num(uint8_t v) {
    char b[4]; uint8_t n = 0;
    if (v >= 10) b[n++] = (char)('0' + v / 10);
    b[n++] = (char)('0' + v % 10); b[n] = 0;
    send_string(b);
}

void housekeeping_task_user(void) {
    if (qt == qh) return;
    uint16_t e = queue[qt]; qt = (uint8_t)((qt + 1) & 63);
    static const uint8_t gp[] = { GP_NUMS };
    uint8_t d = e >> 8, r = e & 0xFF;
    send_num(gp[d]);
    if (r == 255) send_string(" g\n"); else { send_string(" "); send_num(gp[r]); send_string("\n"); }
}
"""


def cmd_matrixtest(a):
    home = qmk_home(a.qmk_home)
    nums = [int(p[2:]) for p in parse_pins(a.pins)] if a.pins else TEST_PINS
    kb = f"{slug(a.maker)}/matrixtest"
    d = home / "keyboards" / slug(a.maker) / "matrixtest"
    vid, _ = default_ids(a.maker, "matrixtest")
    kbj = json.loads(keyboard_json(a.maker, "RP2040 matrix test", vid, "0x7E58",
                                   {"custom_lite": True}, [{"matrix": [0, 0], "x": 0, "y": 0}]))
    kbj["matrix_size"] = {"rows": 1, "cols": 1}
    kbj["features"] = {"extrakey": False, "mousekey": False}
    kbj.pop("bootmagic")
    write(d / "keyboard.json", json.dumps(kbj, indent=4) + "\n")
    write(d / "config.h", CONFIG_H)
    write(d / "rules.mk", "SRC += matrix.c\n")
    write(d / "matrix.c", MATRIXTEST_C.replace("PIN_LIST", ", ".join(f"GP{n}" for n in nums))
          .replace("GP_NUMS", ", ".join(str(n) for n in nums)))
    write(d / "keymaps" / "default" / "keymap.c",
          "#include QMK_KEYBOARD_H\n\nconst uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {\n"
          "    [0] = LAYOUT(KC_NO)\n};\n")
    uf2 = compile_kb(home, kb, "default", Path(a.out))
    print(f"\nFlash {uf2.name} (BOOT button / double-tap reset), open a text editor, press keys ONE AT A TIME.")
    print("Each key types '<driven pin> <read pin>'. A line like '5 g' means GP5 is wired to ground (direct switch).")
    print("Save the output to a file and run:  matrixparse <file>")


def cmd_matrixparse(a):
    text = Path(a.file).read_text(errors="replace") if a.file != "-" else sys.stdin.read()
    pairs, gnd = [], []
    for line in text.splitlines():
        m = re.fullmatch(r"\s*(\d+)\s+(\d+|g)\s*", line)
        if not m:
            continue
        if m.group(2) == "g":
            gnd.append(int(m.group(1)))
        else:
            pairs.append((int(m.group(1)), int(m.group(2))))
    if gnd:
        print(f"Direct-to-ground pins (direct wiring): {', '.join(f'GP{p}' for p in dict.fromkeys(gnd))}")
    if not pairs:
        if not gnd:
            die("no '<pin> <pin>' lines found")
        return
    uniq = list(dict.fromkeys(pairs))
    both = {(d, r) for d, r in uniq if (r, d) in uniq}
    if both:
        print("WARNING: some keys conduct both ways, so there's no diode on them (ghosting likely):",
              ", ".join(f"GP{d}-GP{r}" for d, r in sorted(both) if d < r))
    driven = list(dict.fromkeys(d for d, _ in uniq if (d, _) not in both))
    read = list(dict.fromkeys(r for _, r in uniq if (_, r) not in both))
    clash = set(driven) & set(read)
    if clash:
        print(f"WARNING: pins seen as both row and column: {sorted(clash)}. Check for shorts or missing diodes.")
    rows, cols = sorted(set(driven)), sorted(set(read))
    print(f"rows (driven, {len(rows)}): {','.join(f'GP{p}' for p in rows)}")
    print(f"cols (read,   {len(cols)}): {','.join(f'GP{p}' for p in cols)}")
    print("diode: COL2ROW  (QMK drives rows low; this matches how the test drove them)")
    order = [(rows.index(d), cols.index(r)) for d, r in uniq if d in rows and r in cols]
    missing = len(rows) * len(cols) - len(set(order))
    print(f"keys found: {len(set(order))} of {len(rows) * len(cols)} matrix positions"
          + (f" ({missing} empty or not pressed yet)" if missing else ""))
    print(f"\nnext:  make --maker <maker> --name <name> --rows {','.join(f'GP{p}' for p in rows)} "
          f"--cols {','.join(f'GP{p}' for p in cols)} --diode COL2ROW")


# ---------------------------------------------------------------- universal firmware
# Any-to-any scan: row = driven pin (0..29), col = read pin (0..29) or 30 = wired to ground.
# Works for direct pins, COL2ROW, ROW2COL, even diode-less, with no configuration.
UNI_VID, UNI_PID = "0x5250", "0x5649"   # "RP" "VI"
UNI_ROWS, UNI_COLS = 30, 31
UNI_SKIP = [23, 24, 25]  # Pico-internal (SMPS mode, VBUS sense, LED); rarely broken out

UNI_MATRIX_C = r"""#include QMK_KEYBOARD_H
#include "matrix.h"

#define NPINS 30
#define GND_COL 30
static const pin_t pin_of[NPINS] = { GP0, GP1, GP2, GP3, GP4, GP5, GP6, GP7, GP8, GP9, GP10, GP11, GP12, GP13, GP14,
    GP15, GP16, GP17, GP18, GP19, GP20, GP21, GP22, GP23, GP24, GP25, GP26, GP27, GP28, GP29 };
static uint32_t active;  // pins we scan

void matrix_init_custom(void) {
    active = 0x3FFFFFFFUL & ~(SKIP_MASK);
    for (uint8_t i = 0; i < NPINS; i++) if (active & (1UL << i)) gpio_set_pin_input_high(pin_of[i]);
    wait_ms(20);
    // anything already low at power-up is not a switch (pull-down, LED, analog): leave it alone
    for (uint8_t i = 0; i < NPINS; i++) if ((active & (1UL << i)) && !gpio_read_pin(pin_of[i])) active &= ~(1UL << i);
}

static inline uint32_t read_low(void) {
    uint32_t low = 0;
    for (uint8_t j = 0; j < NPINS; j++) if ((active & (1UL << j)) && !gpio_read_pin(pin_of[j])) low |= 1UL << j;
    return low;
}

bool matrix_scan_custom(matrix_row_t m[]) {
    matrix_row_t next[NPINS] = {0};
    uint32_t gnd = read_low();
    for (uint8_t j = 0; j < NPINS; j++) if (gnd & (1UL << j)) next[j] |= (matrix_row_t)1 << GND_COL;
    for (uint8_t i = 0; i < NPINS; i++) {
        if (!(active & (1UL << i)) || (gnd & (1UL << i))) continue;
        gpio_set_pin_output(pin_of[i]);
        gpio_write_pin_low(pin_of[i]);
        wait_us(10);
        next[i] |= read_low() & ~gnd & ~(1UL << i);
        gpio_set_pin_input_high(pin_of[i]);
        wait_us(10);
    }
    // no diode: the switch conducts both ways; keep only the lower-pin-driven position
    for (uint8_t i = 0; i < NPINS; i++)
        for (uint8_t j = 0; j < i; j++)
            if ((next[i] & (1UL << j)) && (next[j] & (1UL << i))) next[i] &= ~(1UL << j);
    bool changed = false;
    for (uint8_t i = 0; i < NPINS; i++) if (m[i] != next[i]) { m[i] = next[i]; changed = true; }
    return changed;
}
"""

UNI_KEYMAP_C = r"""#include QMK_KEYBOARD_H

// Every position starts as POS: pressing it types "<row> <col>" so you can map your layout.
// Remap them in VIA; POS is under Custom in VIA's keycode list.
#define POS QK_KB_0
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = { [0 ... MATRIX_ROWS - 1] = { [0 ... MATRIX_COLS - 1] = POS } },
    [1] = { [0 ... MATRIX_ROWS - 1] = { [0 ... MATRIX_COLS - 1] = KC_TRNS } },
    [2] = { [0 ... MATRIX_ROWS - 1] = { [0 ... MATRIX_COLS - 1] = KC_TRNS } },
    [3] = { [0 ... MATRIX_ROWS - 1] = { [0 ... MATRIX_COLS - 1] = KC_TRNS } },
};

static void send_num(uint8_t v) {
    char b[3]; uint8_t n = 0;
    if (v >= 10) b[n++] = (char)('0' + v / 10);
    b[n++] = (char)('0' + v % 10); b[n] = 0;
    send_string(b);
}

bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    if (keycode == POS) {
        if (record->event.pressed) {
            send_num(record->event.key.row);
            send_string(" ");
            send_num(record->event.key.col);
            send_string("\n");
        }
        return false;
    }
    return true;
}
"""

UNI_CONFIG_H = CONFIG_H + """
// 30x31 any-to-any matrix x 4 layers needs ~7.5 KB of keymap storage
#define WEAR_LEVELING_BACKING_SIZE 32768
#define WEAR_LEVELING_LOGICAL_SIZE 16384
#define DYNAMIC_KEYMAP_LAYER_COUNT 4
"""


def cmd_universal(a):
    home = qmk_home(a.qmk_home)
    d = home / "keyboards" / "rp2040via" / "universal"
    layout = [{"matrix": [0, 0], "x": 0, "y": 0}]
    kbj = json.loads(keyboard_json("rp2040-via", "RP2040 Universal", UNI_VID, UNI_PID,
                                   {"custom_lite": True}, layout))
    kbj["matrix_size"] = {"rows": UNI_ROWS, "cols": UNI_COLS}
    kbj.pop("bootmagic")
    kbj["features"].pop("bootmagic")
    write(d / "keyboard.json", json.dumps(kbj, indent=4) + "\n")
    write(d / "config.h", UNI_CONFIG_H)
    write(d / "rules.mk", "SRC += matrix.c\n")
    mask = " | ".join(f"(1UL << {p})" for p in UNI_SKIP) or "0"
    write(d / "matrix.c", UNI_MATRIX_C.replace("SKIP_MASK", mask))
    write(d / "keymaps" / "via" / "keymap.c", UNI_KEYMAP_C)
    write(d / "keymaps" / "via" / "rules.mk", "VIA_ENABLE = yes\n")
    compile_kb(home, "rp2040via/universal", "via", Path(a.out))


# ---------------------------------------------------------------- layout -> VIA json
LEGEND_KC = {
    "esc": "KC_ESC", "`": "KC_GRV", "-": "KC_MINS", "=": "KC_EQL", "backspace": "KC_BSPC", "tab": "KC_TAB",
    "[": "KC_LBRC", "]": "KC_RBRC", "\\": "KC_BSLS", "caps": "KC_CAPS", ";": "KC_SCLN", "'": "KC_QUOT",
    "enter": "KC_ENT", "shift": "KC_LSFT", ",": "KC_COMM", ".": "KC_DOT", "/": "KC_SLSH", "ctrl": "KC_LCTL",
    "win": "KC_LGUI", "alt": "KC_LALT", "space": "KC_SPC", "menu": "KC_APP", "fn": "MO(1)", "ins": "KC_INS",
    "home": "KC_HOME", "pgup": "KC_PGUP", "del": "KC_DEL", "end": "KC_END", "pgdn": "KC_PGDN", "up": "KC_UP",
    "left": "KC_LEFT", "down": "KC_DOWN", "right": "KC_RGHT", "prtsc": "KC_PSCR", "scrlk": "KC_SCRL",
    "pause": "KC_PAUS", "numlk": "KC_NUM", "num/": "KC_PSLS", "num*": "KC_PAST", "num-": "KC_PMNS",
    "num+": "KC_PPLS", "num.": "KC_PDOT", "numenter": "KC_PENT",
}
RIGHT_MODS = {"KC_LSFT": "KC_RSFT", "KC_LCTL": "KC_RCTL", "KC_LGUI": "KC_RGUI", "KC_LALT": "KC_RALT"}


def legend_to_kc(legend):
    s = legend.split("\n")[0].strip().lower()
    if len(s) == 1 and s.isalpha():
        return f"KC_{s.upper()}"
    if len(s) == 1 and s.isdigit():
        return f"KC_{s}"
    if re.fullmatch(r"f([1-9]|1[0-9]|2[0-4])", s):
        return f"KC_{s.upper()}"
    if re.fullmatch(r"num[0-9]", s):
        return f"KC_P{s[3]}"
    return LEGEND_KC.get(s, "KC_NO")


def load_kle(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [row for row in data if isinstance(row, list)]


def grid_kle(rows, cols):
    return [[f"{r * cols + c + 1}" for c in range(cols)] for r in range(rows)]


def cmd_layout(a):
    if a.preset:
        kle = load_kle(Path(__file__).resolve().parent.parent / "presets" / f"{a.preset}.json")
    elif a.kle:
        kle = load_kle(a.kle)
    elif a.grid:
        m = re.fullmatch(r"(\d+)x(\d+)", a.grid)
        if not m:
            die("--grid ROWSxCOLS, e.g. 3x4")
        kle = grid_kle(int(m.group(1)), int(m.group(2)))
    else:
        die("give --preset, --kle or --grid")
    legends = [k for row in kle for k in row if isinstance(k, str)]

    # positions typed by the universal firmware, one line per key in layout order
    pos = []
    for line in Path(a.positions).read_text(errors="replace").splitlines():
        m = re.fullmatch(r"\s*(\d+)\s+(\d+)\s*", line)
        if m:
            pos.append((int(m.group(1)), int(m.group(2))))
    if len(pos) != len(legends):
        die(f"layout has {len(legends)} keys but {len(pos)} position lines were typed. "
            "Press every key once, in order (left to right, top to bottom); use Enter-free typing.")
    dupes = {p for p in pos if pos.count(p) > 1}
    if dupes:
        die(f"same matrix position typed twice: {sorted(dupes)}. A key was pressed twice, or two keys share wiring.")

    it = iter(pos)
    keymap, layer = [], [["KC_NO"] * UNI_COLS for _ in range(UNI_ROWS)]
    seen_mods = set()
    for row in kle:
        out = []
        for k in row:
            if isinstance(k, str):
                r, c = next(it)
                out.append(f"{r},{c}")
                kc = legend_to_kc(k)
                if kc in RIGHT_MODS:          # second Shift/Ctrl/Win/Alt is the right-hand one
                    kc = RIGHT_MODS[kc] if kc in seen_mods else kc
                    seen_mods.add(legend_to_kc(k))
                layer[r][c] = kc
            else:
                out.append(k)
        keymap.append(out)

    vid, pid = UNI_VID, UNI_PID
    name = a.name
    via = {
        "name": name, "vendorId": vid, "productId": pid,
        "matrix": {"rows": UNI_ROWS, "cols": UNI_COLS},
        "customKeycodes": [{"name": "POS", "title": "Type this key's matrix position", "shortName": "POS"}],
        "keycodes": ["qmk_lighting"], "menus": [],
        "layouts": {"keymap": keymap},
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    base = slug(name)
    (out / f"{base}_via.json").write_text(json.dumps(via, indent=2) + "\n", encoding="utf-8")
    unmapped = sum(1 for k in legends if legend_to_kc(k) == "KC_NO")
    (out / f"{base}_keymap.layout.json").unlink(missing_ok=True)
    print(f"VIA definition (Design tab): {out / (base + '_via.json')}  ({len(legends)} keys)"
          + (f"\n  {unmapped} keys had no known legend: they type their position until remapped" if unmapped else ""))

    if a.json_only:
        print("JSON only: flash the release rp2040via_universal.uf2 and set keys in VIA (they show as POS).")
        return
    # Bake the legend keymap into a universal build: keys work as soon as it's flashed.
    # (VIA resets its stored keymap to these defaults whenever a new build is flashed.)
    home = qmk_home(a.qmk_home)
    d = home / "keyboards" / "rp2040via" / "universal"
    if not (d / "matrix.c").exists():
        cmd_universal(argparse.Namespace(qmk_home=a.qmk_home, out=a.out))
    rows_txt = []
    for r in range(UNI_ROWS):
        rows_txt.append("        { " + ", ".join("POS" if k == "KC_NO" else k for k in layer[r]) + " }")
    layer0 = "    [0] = {\n" + ",\n".join(rows_txt) + "\n    },"
    km = UNI_KEYMAP_C.replace(
        "    [0] = { [0 ... MATRIX_ROWS - 1] = { [0 ... MATRIX_COLS - 1] = POS } },", layer0)
    write(d / "keymaps" / base / "keymap.c", km)
    write(d / "keymaps" / base / "rules.mk", "VIA_ENABLE = yes\n")
    compile_kb(home, "rp2040via/universal", base, out)


def cmd_make(a):
    home = qmk_home(a.qmk_home)
    maker, name = slug(a.maker), slug(a.name)
    d = home / "keyboards" / maker / name
    if d.exists() and not a.force:
        die(f"{d} exists (use --force to overwrite)")
    vid, pid = default_ids(a.maker, a.name)
    vid, pid = a.vid or vid, a.pid or pid

    if a.direct:
        pins = parse_pins(a.direct)
        rows, cols = 1, len(pins)
        per_row = a.per_row or len(pins)
        matrix_pins = {"direct": [pins]}
        positions = [(0, i, i % per_row, i // per_row) for i in range(len(pins))]  # (r,c,x,y)
        extra = None
    else:
        if not (a.rows and a.cols):
            die("give --direct PINS, or --rows PINS --cols PINS [--diode COL2ROW|ROW2COL]")
        rp, cp = parse_pins(a.rows), parse_pins(a.cols)
        rows, cols = len(rp), len(cp)
        matrix_pins = {"rows": rp, "cols": cp}
        positions = [(r, c, c, r) for r in range(rows) for c in range(cols)]
        extra = {"diode_direction": a.diode}

    layout = [{"matrix": [r, c], "x": x, "y": y} for r, c, x, y in positions]
    write(d / "keyboard.json", keyboard_json(a.maker, a.name, vid, pid, matrix_pins, layout, extra))
    write(d / "config.h", CONFIG_H)

    n = len(positions)
    keys = [f"KC_{k.strip().upper()}" if not k.strip().upper().startswith(("KC_", "QK_", "MO(", "TG(")) else k.strip()
            for k in a.keys.split(",")] if a.keys else []
    if keys and len(keys) != n:
        die(f"--keys has {len(keys)} entries but the board has {n} keys")
    if not keys:
        keys = (TEST_KEYS * 2)[:n]
    trns = ", ".join(["KC_TRNS"] * n)
    write(d / "keymaps" / "via" / "keymap.c",
          "#include QMK_KEYBOARD_H\n\nconst uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {\n"
          f"    [0] = LAYOUT({', '.join(keys)}),\n"
          f"    [1] = LAYOUT({trns}),\n    [2] = LAYOUT({trns}),\n    [3] = LAYOUT({trns})\n}};\n")
    write(d / "keymaps" / "via" / "rules.mk", "VIA_ENABLE = yes\n")

    # VIA v3 definition: KLE rows of "row,col" labels
    by_y = {}
    for r, c, x, y in positions:
        by_y.setdefault(y, []).append((x, f"{r},{c}"))
    kle = [[lab for _, lab in sorted(row)] for _, row in sorted(by_y.items())]
    via = {
        "name": a.name, "vendorId": vid, "productId": pid,
        "matrix": {"rows": rows, "cols": cols},
        "keycodes": ["qmk_lighting"], "menus": [],
        "layouts": {"keymap": kle},
    }
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    via_path = out / f"{name}_via.json"
    via_path.write_text(json.dumps(via, indent=2) + "\n", encoding="ascii")
    print(f"keyboard: {d}\nVIA json: {via_path}\nUSB id:   {vid}:{pid}")
    if not a.no_build:
        compile_kb(home, f"{maker}/{name}", "via", out)


def cmd_build(a):
    home = qmk_home(a.qmk_home)
    compile_kb(home, a.keyboard, a.keymap, Path(a.out))


def boot_drives():
    roots = []
    if IS_WIN:
        roots = [Path(f"{c}:\\") for c in string.ascii_uppercase if c not in "AB"]
    elif sys.platform == "darwin":
        roots = list(Path("/Volumes").glob("*"))
    else:
        roots = list(Path("/media").glob("*/*")) + list(Path("/run/media").glob("*/*")) + list(Path("/mnt").glob("*"))
    found = []
    for r in roots:
        info = r / "INFO_UF2.TXT"
        try:
            if info.exists() and "RPI-RP2" in info.read_text(errors="replace"):
                found.append(r)
        except OSError:
            pass
    return found


def cmd_flash(a):
    uf2 = Path(a.uf2)
    if not uf2.exists():
        die(f"{uf2} not found")
    print("Waiting for the RPI-RP2 drive: hold BOOT (or the first key) while plugging in, or double-tap reset...")
    end = time.time() + a.timeout
    while time.time() < end:
        drives = boot_drives()
        if drives:
            time.sleep(1)
            shutil.copy2(uf2, drives[0] / uf2.name)
            print(f"flashed {uf2.name} to {drives[0]}")
            return
        time.sleep(0.5)
    die("timed out waiting for RPI-RP2")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--qmk-home", help="qmk_firmware folder (default: $QMK_HOME or ~/qmk_firmware)")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("check"); s.set_defaults(fn=cmd_check)

    s = sub.add_parser("pintest"); s.set_defaults(fn=cmd_pintest)
    s.add_argument("--maker", default="handwired")
    s.add_argument("--out", default=".")

    s = sub.add_parser("matrixtest", help="build matrix finder firmware"); s.set_defaults(fn=cmd_matrixtest)
    s.add_argument("--maker", default="handwired")
    s.add_argument("--pins", help="limit to these pins (default GP0..GP29)")
    s.add_argument("--out", default=".")

    s = sub.add_parser("matrixparse", help="turn matrix-test output into rows/cols"); s.set_defaults(fn=cmd_matrixparse)
    s.add_argument("file", help="text file with the typed lines, or - for stdin")

    s = sub.add_parser("universal", help="build the one-size-fits-all firmware"); s.set_defaults(fn=cmd_universal)
    s.add_argument("--out", default=".")

    s = sub.add_parser("layout", help="make a VIA definition for the universal firmware"); s.set_defaults(fn=cmd_layout)
    s.add_argument("--name", required=True)
    g = s.add_mutually_exclusive_group()
    g.add_argument("--preset", help="60_ansi, 65_ansi, 75_ansi, tkl_ansi, full_ansi, numpad")
    g.add_argument("--kle", help="keyboard-layout-editor.com JSON (Download JSON)")
    g.add_argument("--grid", help="plain grid, e.g. 1x5 or 4x4")
    s.add_argument("--positions", required=True, help="text file of '<row> <col>' lines typed by the universal firmware")
    s.add_argument("--json-only", action="store_true", help="only write the VIA JSON (no QMK needed)")
    s.add_argument("--out", default=".")

    s = sub.add_parser("make"); s.set_defaults(fn=cmd_make)
    s.add_argument("--maker", required=True, help="manufacturer / folder name")
    s.add_argument("--name", required=True, help="keyboard name")
    s.add_argument("--direct", help="direct-wired pins in key order, e.g. GP13,GP12,GP11")
    s.add_argument("--per-row", type=int, help="direct wiring: keys per visual row in VIA")
    s.add_argument("--rows", help="matrix row pins")
    s.add_argument("--cols", help="matrix column pins")
    s.add_argument("--diode", default="COL2ROW", choices=["COL2ROW", "ROW2COL"])
    s.add_argument("--keys", help="default keys, comma separated, e.g. B,E,I,G,E or MPLY,VOLU")
    s.add_argument("--vid"); s.add_argument("--pid")
    s.add_argument("--out", default=".")
    s.add_argument("--force", action="store_true")
    s.add_argument("--no-build", action="store_true")

    s = sub.add_parser("build"); s.set_defaults(fn=cmd_build)
    s.add_argument("keyboard", help="e.g. beigelad/footsie")
    s.add_argument("--keymap", default="via")
    s.add_argument("--out", default=".")

    s = sub.add_parser("flash"); s.set_defaults(fn=cmd_flash)
    s.add_argument("uf2")
    s.add_argument("--timeout", type=int, default=180)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
