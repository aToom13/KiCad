#!/usr/bin/env python3
"""
SAFE-ROVER Carrier Board v3.1 schematic generator (hierarchical, WIRED).

v6 features:
  - Hierarchical 6-sheet structure (Power, Failsafe, MCU, Motors, Sense, Interface)
  - Pin positions parsed directly from KiCad lib_symbols (lib→sch transform with rotation)
  - Connections via NET LABELS at exact pin world coords (no explicit wires)
  - Power rails via global power symbols (+24V/+12V/+5V/+3V3/GND)
  - Generous A2 layout per sheet, no component overlap

Connection model:
  Each pin receives EITHER a power symbol (for power pins) OR a net label
  (for signal pins) at its exact computed world coordinate. Same-named net
  labels merge into one net automatically.
"""

import os
import re
import math
import uuid
import subprocess

OUT_DIR    = '/home/atom13/Projeler/KiCad_Design/carrier_board'
SHEETS_DIR = os.path.join(OUT_DIR, 'sheets')
TOP_FILE   = os.path.join(OUT_DIR, 'carrier_board.kicad_sch')
KICAD_LIB  = '/usr/share/kicad/symbols'

GEN = 'eeschema'
VER = '20260306'
GRID = 1.27

# ── UUID helper ──────────────────────────────────────────────────────────────

_uuid_counter = 0
def uid():
    global _uuid_counter
    _uuid_counter += 1
    return str(uuid.UUID(int=_uuid_counter, version=4))

def reset_uid():
    global _uuid_counter
    _uuid_counter = 0

def sg(v):
    return round(v / GRID) * GRID

# ── lib symbol extraction (string-aware) ────────────────────────────────────

def extract_sym(lib_path, name):
    with open(lib_path) as f: content = f.read()
    for prefix in [f'\t(symbol "{name}"', f'(symbol "{name}"']:
        idx = content.find(prefix)
        if idx >= 0:
            depth = 0; in_str = False; prev = '\0'
            for i, c in enumerate(content[idx:]):
                if in_str:
                    if c == '"' and prev != '\\': in_str = False
                else:
                    if c == '"': in_str = True
                    elif c == '(': depth += 1
                    elif c == ')':
                        depth -= 1
                        if depth == 0:
                            return content[idx:idx+i+1]
                prev = c
    return None

VERBOSE = ['(exclude_from_sim', '(show_name', '(do_not_autoplace',
           '(in_pos_files', '(duplicate_pin_numbers_are_jumpers',
           '(embedded_fonts']

def clean_sym(text):
    return '\n'.join(l for l in text.split('\n')
                     if not any(l.strip().startswith(a) for a in VERBOSE))

def get_sub_syms(parent_text, parent_name):
    result = []
    lines = parent_text.split('\n')
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith(f'(symbol "{parent_name}_'):
            depth = 0; in_str = False; prev = '\0'
            buf = []; j = i
            while j < len(lines):
                ln = lines[j]; buf.append(ln)
                for c in ln:
                    if in_str:
                        if c == '"' and prev != '\\': in_str = False
                    else:
                        if c == '"': in_str = True
                        elif c == '(': depth += 1
                        elif c == ')': depth -= 1
                    prev = c
                if depth <= 0:
                    result.append('\n'.join(buf)); i = j; break
                j += 1
        i += 1
    return result

def extract_meta_blocks(parent_text, prefixes):
    lines = parent_text.split('\n')
    out = []; i = 0
    while i < len(lines):
        s = lines[i].strip()
        if any(s.startswith(p) for p in prefixes):
            depth = 0; in_str = False; prev = '\0'
            buf = []; j = i
            while j < len(lines):
                ln = lines[j]; buf.append(ln)
                for c in ln:
                    if in_str:
                        if c == '"' and prev != '\\': in_str = False
                    else:
                        if c == '"': in_str = True
                        elif c == '(': depth += 1
                        elif c == ')': depth -= 1
                    prev = c
                if depth <= 0:
                    out.extend(buf); i = j + 1; break
                j += 1
            continue
        i += 1
    return out

def resolve(lib_path, sym_name, sch_name):
    raw = extract_sym(lib_path, sym_name)
    if not raw: raise ValueError(f'{sym_name} not found in {lib_path}')
    ext = re.search(r'\(extends "([^"]+)"\)', raw)
    if ext:
        parent_name = ext.group(1)
        p = extract_sym(lib_path, parent_name)
        if not p: raise ValueError(f'Parent {parent_name} not found')
        parent_meta = extract_meta_blocks(p,
            ['(in_bom ','(on_board ','(pin_names','(pin_numbers'])
        short = sch_name.split(':')[-1]
        parent_subs = '\n'.join(
            s.replace(f'"{parent_name}_', f'"{short}_')
            for s in get_sub_syms(p, parent_name))
        lines = []
        for line in raw.split('\n'):
            if '(extends ' in line: lines.extend(parent_meta)
            else: lines.append(line)
        resolved = '\n'.join(lines)
        last = resolved.rfind('\n\t)')
        if last >= 0:
            resolved = resolved[:last] + '\n' + parent_subs + resolved[last:]
        raw = resolved
    short = sch_name.split(':')[-1]
    raw = raw.replace(f'\t(symbol "{sym_name}"', f'\t(symbol "{sch_name}"')
    raw = raw.replace(f'(symbol "{sym_name}_', f'(symbol "{short}_')
    raw = clean_sym(raw)
    out = []
    for line in raw.split('\n'):
        stripped = line.lstrip('\t')
        tabs = len(line) - len(stripped)
        out.append('  ' * tabs + stripped)
    return '\n'.join(out)

# ── Pin position parsing — empirical, from lib data ─────────────────────────

# Cache: lib_id → {pin_number: (lib_x, lib_y)}
_pin_cache = {}

def _extract_balanced(text, start_idx):
    """Return (block_str, end_idx_exclusive) for the balanced paren block
       starting at text[start_idx]==`(`. String-aware."""
    depth = 0; in_str = False; prev = '\0'
    for i in range(start_idx, len(text)):
        c = text[i]
        if in_str:
            if c == '"' and prev != '\\': in_str = False
        else:
            if c == '"': in_str = True
            elif c == '(': depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    return (text[start_idx:i+1], i+1)
        prev = c
    return (None, len(text))

def parse_pin_positions(lib_id):
    """Parse pin (lib_x, lib_y, rot) positions from a lib symbol.
    Returns {pin_number: (lib_x, lib_y, lib_rot)}. Handles 'extends'."""
    if lib_id in _pin_cache:
        return _pin_cache[lib_id]
    lib_short, sym_name = lib_id.split(':', 1)
    lib_path = os.path.join(KICAD_LIB, f'{lib_short}.kicad_sym')
    raw = extract_sym(lib_path, sym_name)
    if not raw:
        _pin_cache[lib_id] = {}
        return {}
    # If extends, also include parent's body (which has the actual pins)
    ext_match = re.search(r'\(extends "([^"]+)"\)', raw)
    if ext_match:
        parent_raw = extract_sym(lib_path, ext_match.group(1))
        if parent_raw:
            raw = raw + '\n' + parent_raw

    pins = {}
    i = 0
    while True:
        idx = raw.find('(pin ', i)
        if idx < 0: break
        block, end = _extract_balanced(raw, idx)
        if block is None: break
        # Inside block: find (at x y rot) and (number "N" ...)
        at_m = re.search(r'\(at\s+([-\d.]+)\s+([-\d.]+)\s+(\d+)\)', block)
        num_m = re.search(r'\(number\s+"([^"]+)"', block)
        if at_m and num_m:
            lx, ly, lrot = float(at_m.group(1)), float(at_m.group(2)), int(at_m.group(3))
            num = num_m.group(1)
            # Don't overwrite if already present (parent's pins shouldn't override child's)
            if num not in pins:
                pins[num] = (lx, ly, lrot)
        i = end
    _pin_cache[lib_id] = pins
    return pins

def world_pin_pos(lib_id, origin_xy, sym_rot, pin_num):
    """Compute world (x, y) of a pin given symbol origin, rotation, pin number.
    KiCad transform: rotate lib point by sym_rot CCW (math), then negate Y for sch."""
    pins = parse_pin_positions(lib_id)
    if pin_num not in pins:
        return None
    lx, ly, _ = pins[pin_num]
    th = math.radians(sym_rot)
    cos, sin = math.cos(th), math.sin(th)
    # CCW rotation in math (Y-up) coords
    rx = lx * cos - ly * sin
    ry = lx * sin + ly * cos
    # Y-flip for sch (KiCad sch has Y-down; lib has Y-up)
    return (sg(origin_xy[0] + rx), sg(origin_xy[1] - ry))

# ── element builders ────────────────────────────────────────────────────────

def fmt_at(x, y, rot=0):
    return f'(at {sg(x):.3f} {sg(y):.3f} {rot})'

def comp_only(lib_id, ref, value, x, y, rot=0, pins_n=2, rx=2.5, ry=-1.27, mirror=''):
    """Place a component (no labels)."""
    mirror_s = f' (mirror {mirror})' if mirror else ''
    pin_lines = ''.join(f'\n    (pin "{i}" (uuid "{uid()}"))' for i in range(1, pins_n+1))
    x, y = sg(x), sg(y)
    return (f'  (symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} {rot}){mirror_s} (unit 1)\n'
            f'    (in_bom yes) (on_board yes) (uuid "{uid()}")\n'
            f'    (property "Reference" "{ref}" (at {x+rx:.3f} {y+ry:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27))))\n'
            f'    (property "Value" "{value}" (at {x+rx:.3f} {y+ry+2.54:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27)))){pin_lines})')

def pwrsym(lib_id, ref, x, y, rot=0):
    val = lib_id.split(':')[-1]
    x, y = sg(x), sg(y)
    return (f'  (symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} {rot}) (unit 1)\n'
            f'    (in_bom yes) (on_board yes) (uuid "{uid()}")\n'
            f'    (property "Reference" "{ref}" (at {x:.3f} {y+sg(3):.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Value" "{val}" (at {x:.3f} {y-sg(2):.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27))))\n'
            f'    (pin "1" (uuid "{uid()}")))')

def netlabel(name, x, y, rot=0):
    just = 'left' if rot in (0, 270) else 'right'
    x, y = sg(x), sg(y)
    return (f'  (label "{name}" (at {x:.3f} {y:.3f} {rot}) (fields_autoplaced yes)\n'
            f'    (effects (font (size 1.27 1.27)) (justify {just}))\n'
            f'    (uuid "{uid()}"))')

def wire(x1, y1, x2, y2):
    x1, y1, x2, y2 = sg(x1), sg(y1), sg(x2), sg(y2)
    return (f'  (wire (pts (xy {x1:.3f} {y1:.3f}) (xy {x2:.3f} {y2:.3f}))\n'
            f'    (stroke (width 0) (type default)) (uuid "{uid()}"))')

def noconn(x, y):
    x, y = sg(x), sg(y)
    return f'  (no_connect (at {x:.3f} {y:.3f}) (uuid "{uid()}"))'

def junction(x, y):
    x, y = sg(x), sg(y)
    return f'  (junction (at {x:.3f} {y:.3f}) (diameter 0) (color 0 0 0 0) (uuid "{uid()}"))'

def _esc(s):
    """Escape newlines and quotes for KiCad string literal."""
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')

def textbox(s, x, y, sz=1.5, bold=True):
    bs = '(bold yes)' if bold else ''
    return (f'  (text "{_esc(s)}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz}) {bs}) (justify left))\n'
            f'    (uuid "{uid()}"))')

def textnote(s, x, y, sz=1.0):
    return (f'  (text "{_esc(s)}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz})) (justify left))\n'
            f'    (uuid "{uid()}"))')

def box(x1, y1, x2, y2):
    return (f'  (rectangle (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f})\n'
            f'    (stroke (width 0.254) (type dash)) (fill (type none)) (uuid "{uid()}"))')

# ── high-level placer: component + pin labels ───────────────────────────────

def place(elems, lib_id, ref, value, x, y, rot=0, pins_n=2,
          rx=2.5, ry=-1.27, mirror='', nets=None, power_pins=None):
    """Place component and emit netlabels/power symbols at each pin's world coord.
    nets: dict {pin_num_str: net_name}    — emits netlabel at pin
    power_pins: dict {pin_num_str: 'power:+5V'} — emits power symbol at pin"""
    elems.append(comp_only(lib_id, ref, value, x, y, rot=rot, pins_n=pins_n,
                           rx=rx, ry=ry, mirror=mirror))
    nets = nets or {}
    power_pins = power_pins or {}
    for i in range(1, pins_n + 1):
        pin = str(i)
        pos = world_pin_pos(lib_id, (x, y), rot, pin)
        if pos is None:
            continue
        px, py = pos
        if pin in power_pins:
            # Heuristic: GND symbols face down (rot=0), VCC symbols face up (rot=180)
            sym_rot = 180 if 'GND' not in power_pins[pin] else 0
            elems.append(pwrsym(power_pins[pin], f'#PWR_{ref}_{pin}', px, py, rot=sym_rot))
        elif pin in nets:
            net = nets[pin]
            # Choose label rotation based on pin's outward direction (lib pin rot + sym rot)
            elems.append(netlabel(net, px, py, rot=0))

def section_box(elems, title, x1, y1, x2, y2, hdr_dy=-3):
    elems.append(box(x1, y1, x2, y2))
    elems.append(textbox(title, x1 + 2, y1 + hdr_dy, sz=1.6))

# ── sheet wrapper ───────────────────────────────────────────────────────────

def sheet_file(elements, lib_symbols_str, paper='A2',
               title='SAFE-ROVER Carrier Board', subtitle='', sheet_uuid=None):
    su = sheet_uuid or uid()
    body = '\n'.join(elements) if isinstance(elements, list) else elements
    return (
        f'(kicad_sch (version {VER}) (generator "{GEN}") (generator_version "10.0")\n'
        f'  (uuid "{su}")\n'
        f'  (paper "{paper}")\n'
        f'  (title_block\n'
        f'    (title "{title}")\n'
        f'    (rev "v3.1")\n'
        f'    (date "2026-05-09")\n'
        f'    (company "TEKNOFEST 2026 IKA Team")\n'
        f'    (comment 1 "{subtitle}")\n'
        f'    (comment 2 "BTS7960 H-Bridge + 6S Battery + Multi-Layer Hardware Failsafe")\n'
        f'  )\n'
        f'{lib_symbols_str}\n'
        f'{body}\n'
        f')\n'
    )

# ── lib_symbols spec ────────────────────────────────────────────────────────

POWER_SPECS = [
    ('power', 'GND',        'power:GND'),
    ('power', '+12V',       'power:+12V'),
    ('power', '+5V',        'power:+5V'),
    ('power', '+3V3',       'power:+3V3'),
    ('power', '+24V',       'power:+24V'),
    ('power', 'PWR_FLAG',   'power:PWR_FLAG'),
]

ALL_SPECS = [
    ('Device',               'R',                   'Device:R'),
    ('Device',               'C',                   'Device:C'),
    ('Device',               'C_Polarized',         'Device:C_Polarized'),
    ('Device',               'L',                   'Device:L'),
    ('Device',               'D',                   'Device:D'),
    ('Device',               'D_TVS',               'Device:D_TVS'),
    ('Device',               'D_Zener',             'Device:D_Zener'),
    ('Device',               'D_Schottky',          'Device:D_Schottky'),
    ('Device',               'LED',                 'Device:LED'),
    ('Device',               'Fuse',                'Device:Fuse'),
    ('Device',               'FerriteBead',         'Device:FerriteBead'),
    ('Connector_Generic',    'Conn_01x02',          'Connector_Generic:Conn_01x02'),
    ('Connector_Generic',    'Conn_01x03',          'Connector_Generic:Conn_01x03'),
    ('Connector_Generic',    'Conn_01x04',          'Connector_Generic:Conn_01x04'),
    ('Connector_Generic',    'Conn_01x05',          'Connector_Generic:Conn_01x05'),
    ('Connector_Generic',    'Conn_01x06',          'Connector_Generic:Conn_01x06'),
    ('Connector_Generic',    'Conn_01x07',          'Connector_Generic:Conn_01x07'),
    ('Connector_Generic',    'Conn_02x20_Odd_Even', 'Connector_Generic:Conn_02x20_Odd_Even'),
    ('Switch',               'SW_Push',             'Switch:SW_Push'),
    ('RF_Module',            'ESP32-WROOM-32E',     'RF_Module:ESP32-WROOM-32E'),
    ('RF_Module',            'ESP32-C3-WROOM-02U',  'RF_Module:ESP32-C3-WROOM-02U'),
    ('Logic_LevelTranslator','TXS0108EPW',          'Logic_LevelTranslator:TXS0108EPW'),
    ('Relay',                'DIPxx-1Cxx-51x',      'Relay:DIPxx-1Cxx-51x'),
    ('74xx',                 '74HC245',             '74xx:74HC245'),
    ('74xx',                 'CD74HC4067M',         '74xx:CD74HC4067M'),
    ('74xGxx',               '74AHC1G14',           '74xGxx:74AHC1G14'),
    ('Regulator_Switching',  'TPS62160DGK',         'Regulator_Switching:TPS62160DGK'),
    ('Transistor_FET',       'AO3400A',             'Transistor_FET:AO3400A'),
    ('Transistor_FET',       'Q_PMOS_GSD',          'Transistor_FET:Q_PMOS_GSD'),
]

def build_lib_symbols(specs):
    syms = []
    for lib_short, sym_name, sch_name in specs:
        lib_path = os.path.join(KICAD_LIB, f'{lib_short}.kicad_sym')
        if not os.path.exists(lib_path):
            print(f'  WARN: lib not found: {lib_path}'); continue
        try:
            r = resolve(lib_path, sym_name, sch_name); syms.append(r)
        except ValueError as e:
            print(f'  WARN: {e}')
    return '  (lib_symbols\n' + '\n'.join(syms) + '\n  )'

# ── sheet symbol (in top sheet) ─────────────────────────────────────────────

def sheet_symbol(name, file, x, y, w=80, h=60, pins=None):
    x, y = sg(x), sg(y)
    pin_str = ''
    for pname, side, off, shape in (pins or []):
        if side == 'L':   px, py, rot = x,       y + sg(off), 180
        elif side == 'R': px, py, rot = x + w,   y + sg(off), 0
        elif side == 'T': px, py, rot = x + sg(off), y,        90
        else:             px, py, rot = x + sg(off), y + h,    270
        pin_str += (f'    (pin "{pname}" {shape}\n'
                    f'      (at {px:.3f} {py:.3f} {rot})\n'
                    f'      (effects (font (size 1.27 1.27)) (justify left))\n'
                    f'      (uuid "{uid()}"))\n')
    return (
        f'  (sheet (at {x:.3f} {y:.3f}) (size {w:.3f} {h:.3f})\n'
        f'    (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)\n'
        f'    (fields_autoplaced yes)\n'
        f'    (stroke (width 0.1524) (type solid))\n'
        f'    (fill (color 0 0 0 0.0000))\n'
        f'    (uuid "{uid()}")\n'
        f'    (property "Sheetname" "{name}" (at {x:.3f} {y-1.27:.3f} 0)\n'
        f'      (effects (font (size 2.0 2.0) (bold yes)) (justify left bottom)))\n'
        f'    (property "Sheetfile" "{file}" (at {x:.3f} {y+h+1.27:.3f} 0)\n'
        f'      (effects (font (size 1.0 1.0) italic) (justify left top)))\n'
        f'{pin_str}'
        f'  )'
    )

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 1: POWER
# ─────────────────────────────────────────────────────────────────────────────

def sheet_power():
    """Battery + reverse polarity + fuse + TVS + 3-stage buck.
       A2 paper. Components placed with auto-wired pin labels."""
    E = []

    # ─── Section A: Battery input + reverse polarity + fuse ─────────────────
    section_box(E, 'A. BATTERY + REVERSE POLARITY + 80A FUSE', 25, 30, 320, 200)

    # J_BAT XT90
    place(E, 'Connector_Generic:Conn_01x02', 'J_BAT', 'XT90', 50, 80, rot=180,
          pins_n=2, rx=-15, ry=-2,
          nets={'1': 'VBAT_RAW'},
          power_pins={'2': 'power:GND'})

    # Q_REV P-MOSFET
    # Q_PMOS_GSD: G(1)=(-5.08,0)  S(2)=(2.54,-5.08)  D(3)=(2.54,5.08)
    place(E, 'Transistor_FET:Q_PMOS_GSD', 'Q_REV', 'Si7415DN', 100, 90, rot=0,
          pins_n=3, rx=6, ry=0,
          nets={'1': 'Q_REV_GATE', '2': 'VBAT_RAW', '3': 'VBAT_FUSED'})

    # R_GATE_REV — between Q_REV gate and VBAT_RAW source
    place(E, 'Device:R', 'R_GATE_REV', '10k', 80, 110, rot=0,
          pins_n=2, rx=-12, ry=-1,
          nets={'1': 'VBAT_RAW', '2': 'Q_REV_GATE'})

    # D_ZEN_REV — Zener clamp gate-source. K(1)=top → source, A(2)=bottom → gate
    place(E, 'Device:D_Zener', 'D_ZEN_REV', '1N4742A_12V', 110, 130, rot=180,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'VBAT_RAW', '2': 'Q_REV_GATE'})

    # F_MAIN — 80A ANL fuse
    place(E, 'Device:Fuse', 'F_MAIN', '80A_ANL', 160, 90, rot=90,
          pins_n=2, rx=0, ry=-7,
          nets={'1': 'VBAT_FUSED', '2': '+22V_RAIL'})

    # D_TVS_BAT — TVS across +22V and GND. Vertical, K=top → +22V, A=bottom → GND
    place(E, 'Device:D_TVS', 'D_TVS_BAT', 'SMAJ28A', 200, 100, rot=180,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+22V_RAIL'},
          power_pins={'2': 'power:GND'})

    # C_BAT_BULK — 470uF/35V, vertical, +(1)=top, -(2)=bottom
    place(E, 'Device:C_Polarized', 'C_BAT_BULK', '470uF/35V', 240, 100, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+22V_RAIL'},
          power_pins={'2': 'power:GND'})

    # +22V → +24V power symbol bridge (KiCad has no +22V stock; use +24V proxy)
    # Place +24V symbol at +22V_RAIL pin point — but here we need a junction.
    # Simpler: place a label-to-power-symbol bridge using a small explicit jumper.
    E.append(pwrsym('power:+24V', '#PWR_VBUS', 285, 90, rot=0))
    E.append(netlabel('+22V_RAIL', 285, 95, rot=0))

    # PWR_FLAG on +22V_RAIL
    E.append(pwrsym('power:PWR_FLAG', '#FLG_22V', 285, 75, rot=0))
    E.append(netlabel('+22V_RAIL', 285, 80, rot=0))

    # ─── Section B: 22V→12V buck module header ──────────────────────────────
    section_box(E, 'B. 22V → 12V BUCK MODULE (external — MP4560 or eq.)',
                340, 30, 560, 200)

    # Conn_01x04 pins: VIN/GND/VOUT/GND (typical buck module pinout)
    place(E, 'Connector_Generic:Conn_01x04', 'J_BUCK22_12', 'BUCK_HDR',
          400, 100, rot=180, pins_n=4, rx=-15, ry=-1,
          nets={'1': '+22V_RAIL', '3': '+12V_RAIL'},
          power_pins={'2': 'power:GND', '4': 'power:GND'})

    # Output side: +12V power symbol (using stock +12V) + PWR_FLAG
    E.append(pwrsym('power:+12V', '#PWR_12V_OUT', 480, 100, rot=0))
    E.append(netlabel('+12V_RAIL', 480, 105, rot=0))
    E.append(netlabel('+12V_RAIL', 460, 105, rot=0))
    E.append(pwrsym('power:PWR_FLAG', '#FLG_12V', 480, 80, rot=0))
    E.append(netlabel('+12V_RAIL', 480, 85, rot=0))

    # ─── Section C: 12V→5V TPS62160 (full discrete buck) ────────────────────
    section_box(E, 'C. 12V → 5V TPS62160 (3A switching, 17V max)',
                25, 220, 560, 410)

    # TPS62160DGK pins (MSOP-8):
    #   1=PGND (lib at 0,-10.16, rot=90)
    #   2=VIN  (lib at -10.16, 7.62, rot=0)
    #   3=EN   (lib at -10.16, 5.08, rot=0)
    #   4=AGND (lib at 2.54, -10.16, rot=90)
    #   5=FB   (lib at 10.16, 2.54, rot=180)
    #   6=VOS  (lib at 10.16, 5.08, rot=180)
    #   7=SW   (lib at 10.16, 7.62, rot=180)
    #   8=PG   (lib at -10.16, -2.54, rot=0) — open collector
    place(E, 'Regulator_Switching:TPS62160DGK', 'U_BUCK5', 'TPS62160DGK',
          200, 290, rot=0, pins_n=8, rx=-25, ry=-15,
          nets={'2':'+12V_BUCK_IN', '3':'+12V_BUCK_IN',
                '5':'BUCK5_FB', '6':'BUCK5_FB', '7':'BUCK5_SW'},
          power_pins={'1':'power:GND','4':'power:GND','8':'power:GND'})

    # C_BUCK5_IN — 10uF input cap
    place(E, 'Device:C', 'C_BUCK5_IN', '10uF', 150, 290, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': '+12V_BUCK_IN'},
          power_pins={'2': 'power:GND'})

    # +12V power symbol on input
    E.append(pwrsym('power:+12V', '#PWR_BUCK5_IN', 130, 286, rot=0))
    E.append(netlabel('+12V_BUCK_IN', 130, 290, rot=0))
    E.append(netlabel('+12V_RAIL', 130, 280, rot=0))
    # Bridge +12V_RAIL ↔ +12V_BUCK_IN labels at same point
    E.append(netlabel('+12V_RAIL', 130, 290, rot=0))

    # L_BUCK5 — 2.2uH, between SW and VOUT
    place(E, 'Device:L', 'L_BUCK5', '2.2uH', 250, 280, rot=90,
          pins_n=2, rx=2, ry=-7,
          nets={'1': 'BUCK5_SW', '2': '+5V_BUCK_OUT'})

    # C_BUCK5_OUT — 22uF output cap
    place(E, 'Device:C', 'C_BUCK5_OUT', '22uF', 290, 290, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+5V_BUCK_OUT'},
          power_pins={'2': 'power:GND'})

    # R_FB5_1 (180k, top) and R_FB5_2 (100k, bottom), feedback divider
    # Top of R_FB5_1 → +5V_BUCK_OUT, mid → BUCK5_FB, bottom → GND
    place(E, 'Device:R', 'R_FB5_1', '180k', 320, 285, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+5V_BUCK_OUT', '2': 'BUCK5_FB'})
    place(E, 'Device:R', 'R_FB5_2', '100k', 320, 305, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'BUCK5_FB'},
          power_pins={'2': 'power:GND'})

    # +5V intermediate label and PWR_FLAG
    E.append(netlabel('+5V_BUCK_OUT', 350, 290, rot=0))

    # FB1 ferrite bead — between +5V_BUCK_OUT and +5V (logic island)
    place(E, 'Device:FerriteBead', 'FB1', '600R@100MHz', 400, 280, rot=90,
          pins_n=2, rx=2, ry=-5,
          nets={'1': '+5V_BUCK_OUT', '2': '+5V_LOGIC'})

    # C_FB_OUT_a, C_FB_OUT_b — decoupling on +5V_LOGIC
    place(E, 'Device:C', 'C_FB_OUT_a', '10uF', 440, 290, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+5V_LOGIC'},
          power_pins={'2': 'power:GND'})
    place(E, 'Device:C', 'C_FB_OUT_b', '100nF', 470, 290, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+5V_LOGIC'},
          power_pins={'2': 'power:GND'})

    # +5V power symbol — bridges +5V_LOGIC to global +5V net
    E.append(pwrsym('power:+5V', '#PWR_5V_BUS', 510, 285, rot=0))
    E.append(netlabel('+5V_LOGIC', 510, 290, rot=0))
    E.append(pwrsym('power:PWR_FLAG', '#FLG_5V', 510, 270, rot=0))
    E.append(netlabel('+5V_LOGIC', 510, 275, rot=0))

    # ─── Section D: 5V→3.3V TPS62160 ────────────────────────────────────────
    section_box(E, 'D. 5V → 3.3V TPS62160 (3A switching)',
                25, 430, 560, 600)

    place(E, 'Regulator_Switching:TPS62160DGK', 'U_LDO', 'TPS62160DGK',
          200, 500, rot=0, pins_n=8, rx=-25, ry=-15,
          nets={'2':'+5V_LDO_IN','3':'+5V_LDO_IN',
                '5':'LDO_FB','6':'LDO_FB','7':'LDO_SW'},
          power_pins={'1':'power:GND','4':'power:GND','8':'power:GND'})

    place(E, 'Device:C', 'C_LDO_IN', '10uF', 150, 500, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': '+5V_LDO_IN'},
          power_pins={'2': 'power:GND'})
    E.append(pwrsym('power:+5V', '#PWR_LDO_IN', 130, 496, rot=0))
    E.append(netlabel('+5V_LDO_IN', 130, 500, rot=0))

    place(E, 'Device:L', 'L_LDO', '2.2uH', 250, 490, rot=90,
          pins_n=2, rx=2, ry=-7,
          nets={'1': 'LDO_SW', '2': '+3V3_OUT'})

    place(E, 'Device:C', 'C_LDO_OUT', '22uF', 290, 500, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+3V3_OUT'},
          power_pins={'2': 'power:GND'})

    place(E, 'Device:R', 'R_FB3_1', '220k', 320, 495, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+3V3_OUT', '2': 'LDO_FB'})
    place(E, 'Device:R', 'R_FB3_2', '100k', 320, 515, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'LDO_FB'},
          power_pins={'2': 'power:GND'})

    # +3V3 power symbol bridging +3V3_OUT to global +3V3
    E.append(pwrsym('power:+3V3', '#PWR_3V3_BUS', 380, 495, rot=0))
    E.append(netlabel('+3V3_OUT', 380, 500, rot=0))
    E.append(pwrsym('power:PWR_FLAG', '#FLG_3V3', 380, 480, rot=0))
    E.append(netlabel('+3V3_OUT', 380, 485, rot=0))

    # ─── Notes ──────────────────────────────────────────────────────────────
    E.append(textnote(
        'POWER FLOW:\n'
        '  XT90 (J_BAT) → Q_REV (P-MOSFET ideal-diode) → F_MAIN (80A ANL)\n'
        '  → D_TVS_BAT (SMAJ28A) + C_BAT_BULK (470µF) → +22V (rail)\n'
        '  → BUCK_HDR (external module) → +12V\n'
        '  → U_BUCK5 (TPS62160) → FB1 → +5V_LOGIC\n'
        '  → U_LDO (TPS62160) → +3V3\n'
        '\n'
        'GROUNDING (PCB note):\n'
        '  - Star ground at battery (-) terminal (single point)\n'
        '  - Three separate return paths: motor, buck, logic\n'
        '  - NO motor current under ESP32 or ADC area\n'
        '\n'
        'NET NAMING:\n'
        '  +22V_RAIL bridges to global +24V power symbol (KiCad has no +22V stock)\n'
        '  +5V_LOGIC and +3V3_OUT bridge to global +5V/+3V3 power symbols',
        25, 605, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 2: FAILSAFE (ESP32-C3 + AO3400 + relay + inverter)
# ─────────────────────────────────────────────────────────────────────────────

def sheet_failsafe():
    E = []

    # ─── Section A: ESP32-C3 watchdog MCU ───────────────────────────────────
    section_box(E, 'A. ESP32-C3-WROOM-02U (FAILSAFE WATCHDOG MCU)',
                25, 30, 280, 380)

    # ESP32-C3-WROOM-02U has 18 pins. Pin map (from RF_Module lib):
    # 1=GND, 2=3V3, 3=EN, 4=IO4, 5=IO5, 6=IO6, 7=IO7, 8=IO8, 9=IO9,
    # 10=IO10, 11=GND, 12=RXD0/IO20, 13=TXD0/IO21, 14=GND, 15=IO0,
    # 16=IO1, 17=IO2, 18=IO3
    # We'll only label the GPIO pins we use; rest unconnected (warning).
    place(E, 'RF_Module:ESP32-C3-WROOM-02U', 'U4', 'ESP32-C3-WROOM-02U',
          150, 200, rot=0, pins_n=18, rx=-30, ry=-50,
          nets={
              '3':  'C3_EN',
              '4':  'FAILSAFE_LATCH',
              '5':  'WD_RESET_U2',
              '6':  'HEARTBEAT_LED',
              '7':  'FAULT_LED',
              '12': 'UART_C3_RX',
              '13': 'UART_C3_TX',
              '15': 'C3_BOOT',
          },
          power_pins={'1':'power:GND','2':'power:+3V3',
                      '11':'power:GND','14':'power:GND'})

    # EN pull-up + cap
    place(E, 'Device:R', 'R_EN_U4', '10k', 60, 100, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'C3_EN'},
          power_pins={'2': 'power:+3V3'})
    place(E, 'Device:C', 'C_EN_U4', '100nF', 90, 100, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'C3_EN'},
          power_pins={'2': 'power:GND'})

    # Reset switch (pulls C3_EN to GND)
    place(E, 'Switch:SW_Push', 'SW_RESET_U4', 'RST', 60, 130, rot=0,
          pins_n=2, rx=-9, ry=-1,
          nets={'1': 'C3_EN'},
          power_pins={'2': 'power:GND'})

    # Boot switch (pulls C3_BOOT to GND)
    place(E, 'Switch:SW_Push', 'SW_BOOT_U4', 'BOOT', 60, 160, rot=0,
          pins_n=2, rx=-9, ry=-1,
          nets={'1': 'C3_BOOT'},
          power_pins={'2': 'power:GND'})

    # Boot pull-up
    place(E, 'Device:R', 'R_BOOT_U4', '10k', 60, 190, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'C3_BOOT'},
          power_pins={'2': 'power:+3V3'})

    # Programming header (6-pin: GND, +3V3, RX, TX, RST, BOOT)
    place(E, 'Connector_Generic:Conn_01x06', 'J_PROG_U4', 'UART_PROG_C3',
          250, 290, rot=0, pins_n=6, rx=4, ry=-9,
          nets={'3': 'UART_C3_RX', '4': 'UART_C3_TX',
                '5': 'C3_EN', '6': 'C3_BOOT'},
          power_pins={'1': 'power:GND', '2': 'power:+3V3'})

    # ─── Section B: AO3400 + Relay (POWER LAYER of failsafe) ────────────────
    section_box(E, 'B. AO3400 N-MOSFET + K1 RELAY (POWER LAYER)',
                300, 30, 580, 280)

    # AO3400A: G(1)=(-1.27,0)  D(2)=(0,2.54,90)  S(3)=(0,-2.54,270)
    # Wait — AO3400A extends Q_NMOS_GSD which has:
    # G(1)=(-5.08,0,0)  S(2)=(2.54,-5.08,90)  D(3)=(2.54,5.08,270)
    place(E, 'Transistor_FET:AO3400A', 'Q1', 'AO3400A', 380, 130, rot=0,
          pins_n=3, rx=4, ry=0,
          nets={'1': 'FAILSAFE_LATCH', '3': 'K1_COIL_LO'},
          power_pins={'2': 'power:GND'})

    # R_GATE_PD — 100k from gate to GND (prevents floating gate)
    place(E, 'Device:R', 'R_GATE_PD', '100k', 340, 130, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'FAILSAFE_LATCH'},
          power_pins={'2': 'power:GND'})

    # R_FE_PD — 10k from FAILSAFE_LATCH to GND (additional pull-down)
    place(E, 'Device:R', 'R_FE_PD', '10k', 340, 160, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'FAILSAFE_LATCH'},
          power_pins={'2': 'power:GND'})

    # D1 — 1N4007 flyback diode across relay coil
    place(E, 'Device:D', 'D1', '1N4007', 440, 100, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'K1_COIL_LO', '2': 'K1_COIL_HI'})

    # K1 Relay DIPxx-1Cxx-51x: pins 1=COIL_HI, 8=COIL_LO,
    #   6=NO, 7=COM, 14=NC, 2=NC2 (for SPDT, depending on layout)
    # KiCad's DIPxx-1Cxx-51x typically: 1,8 = coil; 2,3 = COM/NO/NC contacts
    place(E, 'Relay:DIPxx-1Cxx-51x', 'K1', 'RELAY_5V_FAILSAFE',
          500, 130, rot=0, pins_n=8, rx=8, ry=-15,
          nets={'1': 'K1_COIL_HI',
                '6': 'BRAKE_NC', '7': 'BRAKE_COM', '8': 'K1_COIL_LO',
                '14': 'BRAKE_NO'})
    # Coil HI also connects to +5V via short jumper
    E.append(pwrsym('power:+5V', '#PWR_K1_COIL', 460, 100, rot=0))
    E.append(netlabel('K1_COIL_HI', 460, 105, rot=0))

    # ─── Section C: 74AHC1G14 single inverter (OE# of buffer) ───────────────
    section_box(E, 'C. 74AHC1G14 INVERTER (FAILSAFE_LATCH → OE#_BUF)',
                300, 300, 580, 410)

    # 74AHC1G14 SC70-5: pin map varies by package but standard:
    # 1=A (input), 2=GND, 3=Y (output), 4=Vcc, 5=NC (or NC pin)
    # extends 74xGxx_NoInv_Schmitt or similar
    place(E, '74xGxx:74AHC1G14', 'U_INV', '74AHC1G14', 420, 360, rot=0,
          pins_n=5, rx=8, ry=-7,
          nets={'1': 'FAILSAFE_LATCH', '3': 'OE_BUF'},
          power_pins={'2': 'power:GND', '4': 'power:+5V'})
    # Pin 5 (NC on most variants) — leave unconnected; user may need (no_connect)

    # ─── Section D: Status LEDs ─────────────────────────────────────────────
    section_box(E, 'D. STATUS LEDs (heartbeat + fault)',
                25, 410, 280, 530)

    place(E, 'Device:LED', 'D_HEARTBEAT', 'YEL', 90, 460, rot=270,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'HEARTBEAT_LED', '2': 'HB_LED_K'})
    place(E, 'Device:R', 'R_HB', '330R', 130, 460, rot=90,
          pins_n=2, rx=4, ry=-7,
          nets={'1': 'HB_LED_K'},
          power_pins={'2': 'power:GND'})

    place(E, 'Device:LED', 'D_FAULT', 'RED', 200, 460, rot=270,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'FAULT_LED', '2': 'FT_LED_K'})
    place(E, 'Device:R', 'R_FAULT', '330R', 240, 460, rot=90,
          pins_n=2, rx=4, ry=-7,
          nets={'1': 'FT_LED_K'},
          power_pins={'2': 'power:GND'})

    E.append(textnote(
        'FAILSAFE MULTI-LAYER ARCHITECTURE:\n'
        '  Layer 1 (POWER): K1 relay opens → +5V to BTS7960 cut\n'
        '  Layer 2 (BUFFER): U_INV → 74HCT245 OE# tristates PWM\n'
        '  Layer 3 (DRIVER): FAILSAFE_LATCH → BTS7960 R_EN/L_EN low (on Motors sheet)\n'
        '\n'
        'WATCHDOG TIMING:\n'
        '  Main ESP32 sends heartbeat every 50 ms\n'
        '  ESP32-C3 timeout: 150 ms (3× heartbeat)\n'
        '  On timeout, ESP32-C3:\n'
        '    1. Drop FAILSAFE_LATCH (relay opens, OE# tristates, DRV_EN low)\n'
        '    2. Set its PWM outputs LOW (defensive)\n'
        '    3. Assert WD_RESET_U2 (resets main ESP32)\n'
        '    4. Toggle FAULT_LED\n'
        '  Recovery: manual reset button or power cycle',
        300, 430, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 3: MCU (ESP32-WROOM-32 + Jetson + level shifter)
# ─────────────────────────────────────────────────────────────────────────────

def sheet_mcu():
    E = []

    # ─── Section A: ESP32-WROOM-32E ─────────────────────────────────────────
    section_box(E, 'A. ESP32-WROOM-32E (MAIN MOTOR CONTROLLER)',
                25, 30, 350, 480)

    # Pin map for ESP32-WROOM-32E (from RF_Module lib, 39 pins):
    # 1=GND, 2=3V3, 3=EN, 4=IO36/SENSOR_VP, 5=IO39/SENSOR_VN,
    # 6=IO34, 7=IO35, 8=IO32, 9=IO33, 10=IO25, 11=IO26, 12=IO27,
    # 13=IO14, 14=IO12, 15=GND, 16=IO13, 17=SD2, 18=SD3, 19=CMD,
    # 20=CLK, 21=SD0, 22=SD1, 23=IO15, 24=IO2, 25=IO0, 26=IO4,
    # 27=IO16, 28=IO17, 29=IO5, 30=IO18, 31=IO19, 32=NC,
    # 33=IO21, 34=RXD0/IO3, 35=TXD0/IO1, 36=IO22, 37=IO23, 38=GND, 39=GND
    # GPIO allocation per plan:
    #   M1: 30(IO18)/31(IO19)   M2: 33(IO21)/36(IO22)
    #   M3: 37(IO23)/10(IO25)   M4: 11(IO26)/12(IO27)
    #   M5: 8(IO32)/9(IO33)     M6: 27(IO16)/28(IO17)
    place(E, 'RF_Module:ESP32-WROOM-32E', 'U2', 'ESP32-WROOM-32E',
          180, 250, rot=0, pins_n=39, rx=-30, ry=-90,
          nets={
              '3':  'U2_EN',                          # EN
              '6':  'ISENSE_OUT',                     # IO34 (ADC1_CH6)
              '8':  'M5_RPWM_3V3',  '9':  'M5_LPWM_3V3',
              '10': 'M3_LPWM_3V3', '11': 'M4_RPWM_3V3', '12': 'M4_LPWM_3V3',
              '13': 'M1_DRV_EN',  '14': 'M2_DRV_EN', '16': 'M3_DRV_EN',
              '23': 'M4_DRV_EN', '24': 'M5_DRV_EN', '25': 'M6_DRV_EN',
              '26': 'MUX_S0', '27': 'M6_RPWM_3V3', '28': 'M6_LPWM_3V3',
              '29': 'MUX_S1',
              '30': 'M1_RPWM_3V3', '31': 'M1_LPWM_3V3',
              '33': 'M2_RPWM_3V3',
              '34': 'UART_RX_3V3', '35': 'UART_TX_3V3',
              '36': 'M2_LPWM_3V3', '37': 'M3_RPWM_3V3',
              # I2C and watchdog
              '4':  'I2C_SCL_3V3', '5':  'I2C_SDA_3V3',
              '7':  'WD_RESET_U2',
              '17': 'MUX_S2', '18': 'MUX_S3',
              '19': 'UART_C3_RX_TO_WROOM',  # to C3 TX
              '20': 'UART_C3_TX_FROM_WROOM',# to C3 RX
              '21': 'BRAKE_OUT',
              '22': 'AUX1',
          },
          power_pins={'1':'power:GND','2':'power:+3V3',
                      '15':'power:GND','38':'power:GND','39':'power:GND'})

    # EN circuit: pull-up + cap + reset button
    place(E, 'Device:R', 'R_EN_U2', '10k', 50, 100, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'U2_EN'},
          power_pins={'2': 'power:+3V3'})
    place(E, 'Device:C', 'C_EN_U2', '100nF', 80, 100, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': 'U2_EN'},
          power_pins={'2': 'power:GND'})
    place(E, 'Switch:SW_Push', 'SW_RESET_U2', 'RST', 50, 130, rot=0,
          pins_n=2, rx=-9, ry=-1,
          nets={'1': 'U2_EN'},
          power_pins={'2': 'power:GND'})

    # Boot circuit
    place(E, 'Switch:SW_Push', 'SW_BOOT_U2', 'BOOT', 50, 160, rot=0,
          pins_n=2, rx=-9, ry=-1,
          nets={'1': 'U2_BOOT'},
          power_pins={'2': 'power:GND'})
    place(E, 'Device:R', 'R_BOOT_U2', '10k', 50, 190, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'U2_BOOT'},
          power_pins={'2': 'power:+3V3'})

    # Programming header
    place(E, 'Connector_Generic:Conn_01x06', 'J_PROG_U2', 'UART_PROG_WROOM',
          310, 380, rot=0, pins_n=6, rx=4, ry=-9,
          nets={'3': 'UART_RX_3V3', '4': 'UART_TX_3V3',
                '5': 'U2_EN', '6': 'U2_BOOT'},
          power_pins={'1': 'power:GND', '2': 'power:+3V3'})

    # ─── Section B: Jetson Orin Nano 40-pin GPIO header ─────────────────────
    section_box(E, 'B. JETSON ORIN NANO — 40-PIN GPIO HEADER (J1)',
                380, 30, 660, 530)

    # Conn_02x20_Odd_Even (40 pins), Jetson Orin Nano style
    # Pin 1=3V3, 2=5V, 4=5V, 6=GND, 8=UART_TX, 9=GND, 10=UART_RX, 14=GND
    # Pin 27=I2C_SDA, 28=I2C_SCL (some boards)
    # Just connect power + UART + I2C; rest are user-routable
    place(E, 'Connector_Generic:Conn_02x20_Odd_Even', 'J1', 'JETSON_40P_HDR',
          520, 280, rot=0, pins_n=40, rx=15, ry=-50,
          nets={'8': 'UART_TX_3V3', '10': 'UART_RX_3V3',
                '3': 'I2C_SDA_3V3', '5': 'I2C_SCL_3V3'},
          power_pins={'1':'power:+3V3','2':'power:+5V',
                      '4':'power:+5V','6':'power:GND',
                      '9':'power:GND','14':'power:GND',
                      '20':'power:GND','25':'power:GND',
                      '30':'power:GND','34':'power:GND',
                      '39':'power:GND'})

    # ─── Section C: TXS0108EPW level shifter ────────────────────────────────
    section_box(E, 'C. TXS0108EPW LEVEL SHIFTER (3.3V↔5V for I2C/UART)',
                25, 510, 350, 660)

    # TXS0108EPW: 20 pins
    # 1=OE, 2=A1, 3=A2, ..., 9=A8, 10=GND_A, 11=GND_B,
    # 12=B8, ..., 19=B1, 20=VCCB, 21=NC (varies)
    # Wait: TXS0108E has 20 pins: VCCA(1), A1-A8(2-9), GND(10),
    #   B1-B8(11-18), VCCB(19), OE(20) — varies by package.
    # For now we just connect VCCA, VCCB, GND, OE; rest is user.
    place(E, 'Logic_LevelTranslator:TXS0108EPW', 'U3', 'TXS0108EPW',
          150, 590, rot=0, pins_n=20, rx=8, ry=-25,
          nets={'1': 'TXS_OE'},
          power_pins={'10':'power:GND','11':'power:GND',
                      '20':'power:+5V', '19':'power:+3V3'})
    # OE → +3V3 (always enabled for I2C/UART per plan)
    E.append(pwrsym('power:+3V3', '#PWR_TXS_OE', 80, 590, rot=0))
    E.append(netlabel('TXS_OE', 80, 595, rot=0))

    place(E, 'Device:C', 'C5', '100nF', 80, 615, rot=0,
          pins_n=2, rx=4, ry=-1, nets={'1':'+3V3_DEC'},
          power_pins={'2':'power:GND'})
    E.append(pwrsym('power:+3V3', '#PWR_C5_DEC', 80, 605, rot=0))
    E.append(netlabel('+3V3_DEC', 80, 615, rot=0))

    place(E, 'Device:C', 'C6', '100nF', 230, 615, rot=0,
          pins_n=2, rx=4, ry=-1, nets={'1':'+5V_DEC'},
          power_pins={'2':'power:GND'})
    E.append(pwrsym('power:+5V', '#PWR_C6_DEC', 230, 605, rot=0))
    E.append(netlabel('+5V_DEC', 230, 615, rot=0))

    E.append(textnote(
        'ESP32-WROOM-32E GPIO ALLOCATION (per plan v4):\n'
        '  M1: IO18 (RPWM) / IO19 (LPWM)     M4: IO26 (RPWM) / IO27 (LPWM)\n'
        '  M2: IO21 (RPWM) / IO22 (LPWM)     M5: IO32 (RPWM) / IO33 (LPWM)\n'
        '  M3: IO23 (RPWM) / IO25 (LPWM)     M6: IO16 (RPWM) / IO17 (LPWM)\n'
        '\n'
        '  ISENSE_OUT → IO34 (ADC1_CH6)     I2C_SDA → IO5    I2C_SCL → IO4\n'
        '  UART_TX (debug) → IO1 (TXD0)     UART_RX (debug) → IO3 (RXD0)\n'
        '  WD_RESET_U2 → IO35 (input)       MUX_S0..S3 → IO15/IO13/IO0/IO2\n'
        '\n'
        '  M*_DRV_EN: 6 separate GPIO (some shared with PWMs above)',
        380, 540, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 4: MOTORS (74HCT245 buffers + 6 motor connectors + pull-downs + TVS)
# ─────────────────────────────────────────────────────────────────────────────

def sheet_motors():
    E = []

    # ─── Section A: 74HCT245 buffers (M1-M4 and M5-M6) ──────────────────────
    section_box(E, 'A. 74HCT245 BUFFERS (3.3V→5V, DIR=HIGH, OE#=FAILSAFE)',
                25, 30, 360, 380)

    # 74HC245 pinout (20-pin):
    # 1=DIR, 2-9=A1-A8 (3.3V side, input), 10=GND,
    # 11-18=B8-B1 (5V side, output), 19=OE# (active LOW), 20=VCC
    # We'll route 3.3V PWM in (A side) → 5V PWM out (B side).
    # U_BUF1: M1-M4 RPWM/LPWM (8 signals)
    place(E, '74xx:74HC245', 'U_BUF1', '74HCT245 (M1-M4)',
          120, 200, rot=0, pins_n=20, rx=-30, ry=-25,
          nets={
              '1': 'DIR_HIGH',                         # DIR=HIGH
              '2': 'M1_RPWM_3V3', '3': 'M1_LPWM_3V3',
              '4': 'M2_RPWM_3V3', '5': 'M2_LPWM_3V3',
              '6': 'M3_RPWM_3V3', '7': 'M3_LPWM_3V3',
              '8': 'M4_RPWM_3V3', '9': 'M4_LPWM_3V3',
              # B side (outputs to motor connectors)
              '11': 'M4_LPWM_5V', '12': 'M4_RPWM_5V',
              '13': 'M3_LPWM_5V', '14': 'M3_RPWM_5V',
              '15': 'M2_LPWM_5V', '16': 'M2_RPWM_5V',
              '17': 'M1_LPWM_5V', '18': 'M1_RPWM_5V',
              '19': 'OE_BUF',
          },
          power_pins={'10':'power:GND','20':'power:+5V'})
    # DIR_HIGH = +5V
    E.append(pwrsym('power:+5V', '#PWR_DIR1', 70, 80, rot=0))
    E.append(netlabel('DIR_HIGH', 70, 85, rot=0))

    # U_BUF2: M5-M6 RPWM/LPWM + 4 spare (could be DRV_EN signals)
    place(E, '74xx:74HC245', 'U_BUF2', '74HCT245 (M5-M6 + DRV_EN)',
          280, 200, rot=0, pins_n=20, rx=-30, ry=-25,
          nets={
              '1': 'DIR_HIGH',
              '2': 'M5_RPWM_3V3', '3': 'M5_LPWM_3V3',
              '4': 'M6_RPWM_3V3', '5': 'M6_LPWM_3V3',
              '6': 'M1_DRV_EN',   '7': 'M2_DRV_EN',
              '8': 'M3_DRV_EN',   '9': 'M4_DRV_EN',
              '11': 'M4_DRV_EN_5V','12':'M3_DRV_EN_5V',
              '13': 'M2_DRV_EN_5V','14':'M1_DRV_EN_5V',
              '15': 'M6_LPWM_5V', '16': 'M6_RPWM_5V',
              '17': 'M5_LPWM_5V', '18': 'M5_RPWM_5V',
              '19': 'OE_BUF',
          },
          power_pins={'10':'power:GND','20':'power:+5V'})

    # Decoupling caps on each buffer
    place(E, 'Device:C', 'C_BUF1_a', '100nF', 80, 305, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1':'+5V_DEC'}, power_pins={'2':'power:GND'})
    E.append(pwrsym('power:+5V', '#PWR_BUF1_a', 80, 295, rot=0))
    E.append(netlabel('+5V_DEC', 80, 305, rot=0))

    place(E, 'Device:C', 'C_BUF1_b', '10uF', 110, 305, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1':'+5V_DEC'}, power_pins={'2':'power:GND'})

    place(E, 'Device:C', 'C_BUF2_a', '100nF', 240, 305, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1':'+5V_DEC'}, power_pins={'2':'power:GND'})
    place(E, 'Device:C', 'C_BUF2_b', '10uF', 270, 305, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1':'+5V_DEC'}, power_pins={'2':'power:GND'})

    # ─── Section B: 6 Motor connectors (J3-J8, 7-pin each) + pull-downs + TVS
    section_box(E, 'B. MOTOR CONNECTORS J3-J8 (7-pin) + 18 PULL-DOWNS + 12 TVS',
                400, 30, 1100, 580)

    # Layout: 6 connectors in 3 columns × 2 rows
    # Each block: connector + 3 pull-downs + 2 TVS in a tight cluster
    for i in range(6):
        m = i + 1
        col = i % 3
        row = i // 3
        cx = 460 + col * 220
        cy = 110 + row * 230

        # 7-pin connector (J3..J8): pins 1-7
        # Pin1=+5V, Pin2=GND, Pin3=RPWM_5V, Pin4=LPWM_5V, Pin5=DRV_EN_5V,
        # Pin6=R_IS_RAW, Pin7=L_IS_RAW
        place(E, 'Connector_Generic:Conn_01x07', f'J{m+2}', f'M{m}_DRIVER',
              cx, cy, rot=0, pins_n=7, rx=4, ry=-12,
              nets={'3': f'M{m}_RPWM_5V', '4': f'M{m}_LPWM_5V',
                    '5': f'M{m}_DRV_EN_5V',
                    '6': f'M{m}_R_IS_RAW', '7': f'M{m}_L_IS_RAW'},
              power_pins={'1':'power:+5V', '2':'power:GND'})

        # 3 pull-downs (10k) on RPWM, LPWM, DRV_EN — to GND
        # Place vertically to the left of the connector
        for k, sig in enumerate(['RPWM', 'LPWM', 'DRV_EN']):
            short = sig[0] if k < 2 else 'E'
            ry_ = cy - 20 + k * 12
            place(E, 'Device:R', f'R_PD_M{m}_{short}', '10k',
                  cx - 50, ry_, rot=0,
                  pins_n=2, rx=-7, ry=-1,
                  nets={'1': f'M{m}_{sig}_5V'},
                  power_pins={'2': 'power:GND'})

        # 2 TVS diodes (PESD5V0) on RPWM and LPWM — to GND
        # Place vertically further left
        for k, sig in enumerate(['RPWM', 'LPWM']):
            short = sig[0]
            ry_ = cy - 14 + k * 10
            place(E, 'Device:D_TVS', f'D_TVS_M{m}_{short}', 'PESD5V0',
                  cx - 80, ry_, rot=180,
                  pins_n=2, rx=4, ry=-1,
                  nets={'1': f'M{m}_{sig}_5V'},
                  power_pins={'2': 'power:GND'})

    E.append(textnote(
        'MOTOR HARNESS (BTS7960 modules external):\n'
        '  J3..J8 → BTS7960 logic side via cable harness\n'
        '  Pin1=+5V, Pin2=GND, Pin3=RPWM, Pin4=LPWM,\n'
        '  Pin5=DRV_EN, Pin6=R_IS, Pin7=L_IS\n'
        '\n'
        'PWM frequency: 12 kHz (BTS7960 silent operation)\n'
        '\n'
        'PULL-DOWNS (10k): connector unplug → all signals safely OFF\n'
        'TVS (PESD5V0): protects PWM lines from inductive kick',
        25, 400, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 5: SENSE (24× RC LP filter + CD74HC4067 16-channel mux)
# ─────────────────────────────────────────────────────────────────────────────

def sheet_sense():
    E = []

    # ─── Section A: 12× RC LP filters (12 channels — R_IS and L_IS each motor)
    section_box(E, 'A. RC LOW-PASS FILTERS (R=100Ω, C=100nF, fc=15.9kHz)',
                25, 30, 600, 480)

    # Each of 12 channels has: R series → C to GND; input = M*_*_IS_RAW, output = M*_*_IS_F
    # 4 columns × 3 rows
    for i in range(12):
        m = i // 2 + 1
        side = 'L' if (i % 2 == 1) else 'R'
        col = i % 4
        row = i // 4
        rx0 = 80 + col * 130
        ry0 = 90 + row * 110

        # R series resistor (vertical, top=raw, bottom=filtered)
        place(E, 'Device:R', f'R_FILT_M{m}_{side}', '100R',
              rx0, ry0, rot=0,
              pins_n=2, rx=-7, ry=-1,
              nets={'1': f'M{m}_{side}_IS_RAW',
                    '2': f'M{m}_{side}_IS_F'})

        # C to GND (vertical, top=filtered, bottom=GND)
        place(E, 'Device:C', f'C_FILT_M{m}_{side}', '100nF',
              rx0, ry0 + 16, rot=0,
              pins_n=2, rx=4, ry=-1,
              nets={'1': f'M{m}_{side}_IS_F'},
              power_pins={'2': 'power:GND'})

    # ─── Section B: CD74HC4067 16-channel analog mux ────────────────────────
    section_box(E, 'B. CD74HC4067 16-CH ANALOG MUX', 620, 30, 880, 480)

    # CD74HC4067M pin map (24-pin TSSOP):
    # 1=E (enable, active LOW)  2=Z (common)  3=Y0  4=Y1  5=Y2  6=Y3
    # 7=Y4  8=Y5  9=Y6  10=Y7  11=Y8  12=GND  13=Vcc  14=Y9
    # 15=Y10  16=Y11  17=Y12  18=Y13  19=Y14  20=Y15  21=S3  22=S2  23=S1  24=S0
    # 12 channels in use: Y0..Y11 → M1_R, M1_L, M2_R, M2_L, ... M6_L
    place(E, '74xx:CD74HC4067M', 'U_MUX', 'CD74HC4067',
          750, 250, rot=0, pins_n=24, rx=-25, ry=-50,
          nets={
              '2': 'ISENSE_OUT',
              '3': 'M1_R_IS_F', '4': 'M1_L_IS_F',
              '5': 'M2_R_IS_F', '6': 'M2_L_IS_F',
              '7': 'M3_R_IS_F', '8': 'M3_L_IS_F',
              '9': 'M4_R_IS_F', '10':'M4_L_IS_F',
              '11':'M5_R_IS_F', '14':'M5_L_IS_F',
              '15':'M6_R_IS_F', '16':'M6_L_IS_F',
              # Spare channels Y12..Y15 left unconnected
              '21':'MUX_S3','22':'MUX_S2','23':'MUX_S1','24':'MUX_S0',
          },
          power_pins={'12':'power:GND','13':'power:+3V3'})
    # Enable pin tied to GND (active LOW = always enabled)
    E.append(pwrsym('power:GND', '#PWR_MUX_E', 720, 250, rot=180))
    E.append(netlabel('MUX_E_LOW', 720, 245, rot=0))

    # Decoupling cap
    place(E, 'Device:C', 'C_MUX', '100nF', 700, 350, rot=0,
          pins_n=2, rx=4, ry=-1,
          nets={'1': '+3V3_MUX_DEC'},
          power_pins={'2': 'power:GND'})
    E.append(pwrsym('power:+3V3', '#PWR_MUX_DEC', 700, 340, rot=0))
    E.append(netlabel('+3V3_MUX_DEC', 700, 350, rot=0))

    E.append(textnote(
        'CURRENT SENSE PIPELINE:\n'
        '  BTS7960 R_IS / L_IS → motor connector → R(100Ω) series → C(100nF) to GND\n'
        '  → low-pass filtered (fc = 1/(2π·100·100n) ≈ 15.9 kHz) → CD74HC4067 input\n'
        '  → S0..S3 select channel → Z (common, pin 2) → ESP32 ADC (ISENSE_OUT)\n'
        '\n'
        '  12 channels in use: Y0..Y11 (M1_R, M1_L, M2_R, M2_L, ... M6_L)\n'
        '  4 channels spare: Y12..Y15 (battery voltage, temperature, etc.)\n'
        '\n'
        '  E (enable) tied LOW → mux always enabled. ESP32 controls via S0..S3 only.',
        25, 490, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# SHEET 6: INTERFACE (UART, I2C, brake out, indicator LEDs)
# ─────────────────────────────────────────────────────────────────────────────

def sheet_interface():
    E = []

    # ─── Section A: External I/O connectors ─────────────────────────────────
    section_box(E, 'A. EXTERNAL I/O CONNECTORS', 25, 30, 380, 200)

    # J9: UART debug (3-pin: RX, TX, GND)
    place(E, 'Connector_Generic:Conn_01x03', 'J9', 'UART_DEBUG',
          80, 100, rot=0, pins_n=3, rx=4, ry=-5,
          nets={'1': 'UART_TX_3V3', '2': 'UART_RX_3V3'},
          power_pins={'3': 'power:GND'})

    # J10: I2C sensors (4-pin: +3V3, GND, SDA, SCL)
    place(E, 'Connector_Generic:Conn_01x04', 'J10', 'I2C_SENSORS',
          200, 100, rot=0, pins_n=4, rx=4, ry=-7,
          nets={'3': 'I2C_SDA_3V3', '4': 'I2C_SCL_3V3'},
          power_pins={'1': 'power:+3V3', '2': 'power:GND'})

    # J11: Brake out (3-pin: NC, COM, GND from K1 relay)
    place(E, 'Connector_Generic:Conn_01x03', 'J11', 'BRAKE_OUT',
          320, 100, rot=0, pins_n=3, rx=4, ry=-5,
          nets={'1': 'BRAKE_NC', '2': 'BRAKE_COM'},
          power_pins={'3': 'power:GND'})

    # ─── Section B: I2C pull-ups ────────────────────────────────────────────
    section_box(E, 'B. I2C PULL-UPS (4.7k to +3V3)', 400, 30, 540, 200)

    place(E, 'Device:R', 'R_SDA', '4.7k', 440, 100, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'I2C_SDA_3V3'},
          power_pins={'2': 'power:+3V3'})
    place(E, 'Device:R', 'R_SCL', '4.7k', 480, 100, rot=0,
          pins_n=2, rx=-7, ry=-1,
          nets={'1': 'I2C_SCL_3V3'},
          power_pins={'2': 'power:+3V3'})

    # ─── Section C: Power indicator LEDs ────────────────────────────────────
    section_box(E, 'C. POWER RAIL INDICATOR LEDs', 25, 220, 540, 400)

    # 4 LEDs: +24V, +12V, +5V, +3V3
    rails = [
        ('D_PWR_22V', 'RED', '+24V', 4.7e3, '4.7k'),
        ('D_PWR_12V', 'YEL', '+12V', 1e3,   '1k'),
        ('D_PWR_5V',  'GRN', '+5V',  330,   '330R'),
        ('D_PWR_3V3', 'BLU', '+3V3', 330,   '330R'),
    ]
    for i, (ref, col, rail, _, rval) in enumerate(rails):
        x = 80 + i * 120
        # LED vertical: A(1)=top, K(2)=bottom
        place(E, 'Device:LED', ref, col, x, 280, rot=0,
              pins_n=2, rx=4, ry=-1,
              nets={'2': f'{ref}_K'})
        # Power symbol on anode (top)
        E.append(pwrsym(f'power:{rail}', f'#PWR_{ref}_A', x, 270, rot=0))
        # Series resistor below LED, K → resistor → GND
        place(E, 'Device:R', f'R_{ref[2:]}', rval, x, 320, rot=0,
              pins_n=2, rx=4, ry=-1,
              nets={'1': f'{ref}_K'},
              power_pins={'2': 'power:GND'})

    E.append(textnote(
        'EXTERNAL CONNECTORS:\n'
        '  J9 (3-pin): UART debug — TX (3.3V) / RX (3.3V) / GND\n'
        '  J10 (4-pin): I2C sensors — +3V3 / GND / SDA / SCL\n'
        '  J11 (3-pin): Brake output — NC / COM / GND (K1 relay contacts)\n'
        '\n'
        '  Brake relay activates when failsafe triggers (BRAKE_COM connects to BRAKE_NC).',
        25, 410, sz=1.0))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# TOP SHEET
# ─────────────────────────────────────────────────────────────────────────────

def top_sheet():
    E = []
    E.append(textbox('SAFE-ROVER Carrier Board v3.1', 30, 15, sz=3.0))
    E.append(textnote(
        'BTS7960 H-Bridge architecture\n'
        '6S Li-ion battery (XT90) → 22V/12V/5V/3.3V rails\n'
        'Multi-layer hardware failsafe (relay + 74HCT245 OE# + BTS7960 DRV_EN)\n'
        'Watchdog: ESP32-C3 supervises ESP32-WROOM (50ms heartbeat, 150ms timeout)',
        30, 25, sz=1.4))

    # Sheet symbols arranged in 3×2 grid with generous spacing
    SX, SY = 30, 60
    SW, SH = 80, 60
    GAP_X, GAP_Y = 25, 25
    sheets = [
        ('Power',     'sheets/power.kicad_sch',     0, 0),
        ('Failsafe',  'sheets/failsafe.kicad_sch',  1, 0),
        ('MCU',       'sheets/mcu.kicad_sch',       2, 0),
        ('Motors',    'sheets/motors.kicad_sch',    0, 1),
        ('Sense',     'sheets/sense.kicad_sch',     1, 1),
        ('Interface', 'sheets/interface.kicad_sch', 2, 1),
    ]
    for name, file, col, row in sheets:
        x = SX + col * (SW + GAP_X)
        y = SY + row * (SH + GAP_Y)
        E.append(sheet_symbol(name, file, x, y, SW, SH, pins=[]))

    E.append(textnote(
        'CROSS-SHEET CONNECTIVITY:\n'
        '  Power rails (+24V/+12V/+5V/+3V3/GND) — global via power symbols\n'
        '  Control signals (FAILSAFE_LATCH, M*_PWM, MUX_S*, etc.) — global net labels\n'
        '\n'
        'NOTE: KiCad has no stock +22V symbol; we use +24V symbol with +22V_RAIL label.\n'
        '\n'
        'OPEN any child sheet by double-clicking its block above.',
        30, 200, sz=1.2))

    return E

# ─────────────────────────────────────────────────────────────────────────────
# main
# ─────────────────────────────────────────────────────────────────────────────

def write_sheet(filename, elements, paper='A2', subtitle=''):
    reset_uid()
    lib = build_lib_symbols(POWER_SPECS + ALL_SPECS)
    content = sheet_file(elements, lib, paper=paper, subtitle=subtitle)
    with open(filename, 'w') as f: f.write(content)
    return os.path.getsize(filename)

def write_top(filename, elements, paper='A3'):
    reset_uid()
    lib = build_lib_symbols(POWER_SPECS)
    content = sheet_file(elements, lib, paper=paper, subtitle='Top hierarchical sheet')
    with open(filename, 'w') as f: f.write(content)
    return os.path.getsize(filename)

def main():
    os.makedirs(SHEETS_DIR, exist_ok=True)
    sheet_specs = [
        ('power',     sheet_power,     'A2', 'Battery + 3-stage buck'),
        ('failsafe',  sheet_failsafe,  'A2', 'ESP32-C3 + AO3400 + relay + inverter'),
        ('mcu',       sheet_mcu,       'A2', 'ESP32-WROOM + Jetson + level shifter'),
        ('motors',    sheet_motors,    'A2', '74HCT245 buffers + 6 motor connectors'),
        ('sense',     sheet_sense,     'A2', 'RC LP filters + CD74HC4067 mux'),
        ('interface', sheet_interface, 'A2', 'UART + I2C + brake out + LEDs'),
    ]
    print('Generating wired hierarchical schematic v6...')
    for name, fn, paper, subtitle in sheet_specs:
        path = os.path.join(SHEETS_DIR, f'{name}.kicad_sch')
        try:
            E = fn()
        except Exception as e:
            import traceback; traceback.print_exc()
            print(f'  ERROR in {name}: {e}')
            E = [textbox(f'{name.upper()} (failed: {e})', 30, 30, sz=2.0)]
        sz = write_sheet(path, E, paper=paper, subtitle=subtitle)
        print(f'  sheets/{name}.kicad_sch: {sz//1024} KB')

    print('Generating top sheet carrier_board.kicad_sch...')
    sz = write_top(TOP_FILE, top_sheet(), paper='A3')
    print(f'  carrier_board.kicad_sch: {sz//1024} KB')

    print('Verifying with kicad-cli...')
    r = subprocess.run(
        ['kicad-cli','sch','export','svg','--output','/tmp/v6_verify.svg', TOP_FILE],
        capture_output=True, text=True)
    if r.returncode == 0:
        print('SUCCESS - schematic loads correctly')
        if os.path.isdir('/tmp/v6_verify.svg'):
            for f in sorted(os.listdir('/tmp/v6_verify.svg')):
                p = os.path.join('/tmp/v6_verify.svg', f)
                print(f'  {f}: {os.path.getsize(p)//1024} KB')
    else:
        print('FAILED to load:')
        print(r.stdout); print(r.stderr); return 1

    print('Running ERC...')
    r = subprocess.run(
        ['kicad-cli','sch','erc','--output','/tmp/v6_erc.txt', TOP_FILE],
        capture_output=True, text=True)
    print(r.stdout[-300:] if r.stdout else r.stderr[-300:])
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
