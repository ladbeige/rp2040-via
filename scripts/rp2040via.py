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
