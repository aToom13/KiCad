#!/usr/bin/env python3
"""
SAFE-ROVER Carrier Board v3.1 schematic generator (hierarchical).

Produces:
  - carrier_board.kicad_sch        (top sheet with 6 sheet symbols)
  - sheets/power.kicad_sch         (battery + 3-stage buck)
  - sheets/failsafe.kicad_sch      (ESP32-C3 + AO3400 + relay + OE# inv)
  - sheets/mcu.kicad_sch           (ESP32-WROOM + Jetson + level shifter)
  - sheets/motors.kicad_sch        (74HCT245 buffers + 6 motor connectors)
  - sheets/sense.kicad_sch         (24× RC LP filter + CD74HC4067 mux)
  - sheets/interface.kicad_sch     (UART, I2C, brake out, programming, LEDs)

KiCad 10 schematic format (S-expression).
"""

import os
import re
import uuid
import subprocess

OUT_DIR = '/home/atom13/Projeler/KiCad_Design/carrier_board'
SHEETS_DIR = os.path.join(OUT_DIR, 'sheets')
TOP_FILE = os.path.join(OUT_DIR, 'carrier_board.kicad_sch')

KICAD_LIB = '/usr/share/kicad/symbols'

GEN = 'eeschema'
VER = '20260306'

# ── UUID helper ──────────────────────────────────────────────────────────────

_uuid_counter = 0
def uid():
    """Deterministic-ish UUID based on counter, for stable diffs."""
    global _uuid_counter
    _uuid_counter += 1
    return str(uuid.UUID(int=_uuid_counter, version=4))

def reset_uid():
    global _uuid_counter
    _uuid_counter = 0

# ── lib_symbol extraction (string-aware) ─────────────────────────────────────

def extract_sym(lib_path, name):
    with open(lib_path) as f: content = f.read()
    for prefix in [f'\t(symbol "{name}"', f'(symbol "{name}"']:
        idx = content.find(prefix)
        if idx >= 0:
            depth = 0
            in_str = False
            prev = '\0'
            for i, c in enumerate(content[idx:]):
                if in_str:
                    if c == '"' and prev != '\\':
                        in_str = False
                else:
                    if c == '"':
                        in_str = True
                    elif c == '(':
                        depth += 1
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
    """Extract the parent's child symbols (graphics/pins) — string-aware paren tracking."""
    result = []
    lines = parent_text.split('\n')
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith(f'(symbol "{parent_name}_'):
            depth = 0
            in_str = False
            prev = '\0'
            buf = []
            j = i
            while j < len(lines):
                ln = lines[j]
                buf.append(ln)
                for c in ln:
                    if in_str:
                        if c == '"' and prev != '\\': in_str = False
                    else:
                        if c == '"': in_str = True
                        elif c == '(': depth += 1
                        elif c == ')': depth -= 1
                    prev = c
                if depth <= 0:
                    result.append('\n'.join(buf))
                    i = j
                    break
                j += 1
        i += 1
    return result

def extract_meta_blocks(parent_text, prefixes):
    """Extract balanced multi-line s-expressions starting with any of the prefixes."""
    lines = parent_text.split('\n')
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if any(s.startswith(p) for p in prefixes):
            depth = 0
            in_str = False
            prev = '\0'
            buf = []
            j = i
            while j < len(lines):
                ln = lines[j]
                buf.append(ln)
                for c in ln:
                    if in_str:
                        if c == '"' and prev != '\\': in_str = False
                    else:
                        if c == '"': in_str = True
                        elif c == '(': depth += 1
                        elif c == ')': depth -= 1
                    prev = c
                if depth <= 0:
                    out.extend(buf)
                    i = j + 1
                    break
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
        parent_meta = extract_meta_blocks(
            p, ['(in_bom ','(on_board ','(pin_names','(pin_numbers'])
        short = sch_name.split(':')[-1]
        parent_subs = '\n'.join(
            s.replace(f'"{parent_name}_', f'"{short}_')
            for s in get_sub_syms(p, parent_name))
        lines = []
        for line in raw.split('\n'):
            if '(extends ' in line:
                lines.extend(parent_meta)
            else:
                lines.append(line)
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

# ── grid snap ────────────────────────────────────────────────────────────────

GRID = 1.27

def sg(v):
    return round(v / GRID) * GRID

# ── element builders ─────────────────────────────────────────────────────────

def comp(lib_id, ref, value, x, y, rot=0, pins=None, rx=2.5, ry=-1.27, mirror=''):
    mirror_s = f' (mirror {mirror})' if mirror else ''
    pin_lines = ''.join(f'\n    (pin "{p}" (uuid "{uid()}"))' for p in (pins or []))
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

def hlabel(name, x, y, rot=0, shape='passive'):
    """Hierarchical label inside a child sheet — connects to a sheet pin in parent."""
    just = 'left' if rot in (0, 270) else 'right'
    x, y = sg(x), sg(y)
    return (f'  (hierarchical_label "{name}" (shape {shape})\n'
            f'    (at {x:.3f} {y:.3f} {rot})\n'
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

def textbox(s, x, y, sz=1.5, bold=True):
    bs = '(bold yes)' if bold else ''
    return (f'  (text "{s}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz}) {bs}) (justify left))\n'
            f'    (uuid "{uid()}"))')

def textnote(s, x, y, sz=1.0):
    return (f'  (text "{s}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz})) (justify left))\n'
            f'    (uuid "{uid()}"))')

def box(x1, y1, x2, y2):
    return (f'  (rectangle (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f})\n'
            f'    (stroke (width 0.254) (type dash)) (fill (type none)) (uuid "{uid()}"))')

# ── helpers for placing 2-pin verticals with auto-wired endpoints ────────────

def pin_2pin(x, y, rot, pin):
    """Return (px, py) for a 2-pin vertical symbol (R, C, D, L, etc.).
    KiCad Device:R has pin 1 at (0, +3.81), pin 2 at (0, -3.81) at rot=0.
    Rotation is CCW positive in the schematic XY plane (Y axis points down)."""
    # local coords
    lx, ly = 0.0, 3.81 if pin == 1 else -3.81
    # rotation matrix (KiCad: CCW in XY where Y points down → equivalent to CW in math)
    import math
    th = math.radians(rot)
    # Apply rotation: (x', y') = (x*cos - y*sin, x*sin + y*cos) — but Y is flipped.
    # Empirically: at rot=90, pin1 should be at (-3.81, 0) for CCW with screen Y-down.
    cos, sin = math.cos(th), math.sin(th)
    rx_ = lx * cos - ly * sin
    ry_ = lx * sin + ly * cos
    return (sg(x + rx_), sg(y + ry_))

# ── sheet wrapper ────────────────────────────────────────────────────────────

def sheet_file(elements, lib_symbols_str, paper='A3',
               title='SAFE-ROVER Carrier Board',
               subtitle='', sheet_uuid=None):
    """Wrap elements (already-formatted strings) into a complete .kicad_sch file."""
    su = sheet_uuid or uid()
    if isinstance(elements, list):
        body = '\n'.join(elements)
    else:
        body = elements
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

# ── lib_symbols (per-sheet inclusion) ───────────────────────────────────────

# Master spec list of all symbols used in the project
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

# Power / flag symbols (always-included set)
# Note: +22V is not in stock KiCad lib; we use net labels instead.
POWER_SPECS = [
    ('power', 'GND',        'power:GND'),
    ('power', '+12V',       'power:+12V'),
    ('power', '+5V',        'power:+5V'),
    ('power', '+3V3',       'power:+3V3'),
    ('power', '+24V',       'power:+24V'),     # used as +22V proxy when needed
    ('power', 'PWR_FLAG',   'power:PWR_FLAG'),
]

def build_lib_symbols(specs):
    """Build a (lib_symbols ...) block including only the specs used on the sheet."""
    syms = []
    for lib_short, sym_name, sch_name in specs:
        lib_path = os.path.join(KICAD_LIB, f'{lib_short}.kicad_sym')
        if not os.path.exists(lib_path):
            print(f'  WARN: lib not found: {lib_path}')
            continue
        try:
            r = resolve(lib_path, sym_name, sch_name)
            syms.append(r)
        except ValueError as e:
            print(f'  WARN: {e}')
    return '  (lib_symbols\n' + '\n'.join(syms) + '\n  )'

# ── sheet symbol (in top sheet) ──────────────────────────────────────────────

def sheet_symbol(name, file, x, y, w=50.8, h=38.1, pins=None):
    """A sheet block in the top schematic. pins = [(name, side, offset, shape), ...]
       side: 'L' (left edge), 'R', 'T', 'B'; offset: distance from top-left corner along that side.
       shape: 'input', 'output', 'bidirectional', 'tri_state', 'passive'"""
    x, y = sg(x), sg(y)
    pin_str = ''
    for pname, side, off, shape in (pins or []):
        if side == 'L':
            px, py, rot = x, y + sg(off), 180
        elif side == 'R':
            px, py, rot = x + w, y + sg(off), 0
        elif side == 'T':
            px, py, rot = x + sg(off), y, 90
        else:  # 'B'
            px, py, rot = x + sg(off), y + h, 270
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
        f'      (effects (font (size 1.27 1.27)) (justify left bottom)))\n'
        f'    (property "Sheetfile" "{file}" (at {x:.3f} {y+h+1.27:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27)) (justify left top)))\n'
        f'{pin_str}'
        f'  )'
    )

# ── cross-sheet signal map ───────────────────────────────────────────────────
# Defines signals that cross sheet boundaries, with shape conventions.
# Direction is from the perspective of each sheet:
#   power.kicad_sch produces power rails (output)
#   failsafe.kicad_sch produces FAILSAFE_LATCH (output), consumes ESP32 UART (passive)
#   etc.
# Top sheet just has matching pins.

GLOBAL_POWER = ['+22V', '+12V', '+5V', '+3V3', 'GND']

# ── Sheet builders ───────────────────────────────────────────────────────────

# ── shared helpers for component-only placement ─────────────────────────────

def place(lib_id, ref, value, x, y, rot=0, pins_n=2, rx=2.5, ry=-1.27, mirror=''):
    """Place a single component (no wiring). pins_n auto-generates pin list 1..N."""
    pins = [str(i) for i in range(1, pins_n+1)]
    return comp(lib_id, ref, value, x, y, rot=rot, pins=pins, rx=rx, ry=ry, mirror=mirror)

def section(elems, title, x1, y1, x2, y2, hdr_dy=-3):
    """Append a titled rectangle section to elems list."""
    elems.append(box(x1, y1, x2, y2))
    elems.append(textbox(title, x1 + 2, y1 + hdr_dy, sz=1.6))

def sheet_power():
    """Battery + reverse polarity + fuse + TVS + 3-stage buck + ferrite.
       A2 paper (594×420mm) for plenty of working space."""
    E = []
    # ─────────────────────────────────────────────────────────────────────────
    # Section A: Battery input + reverse polarity + fuse + TVS (top-left)
    # ─────────────────────────────────────────────────────────────────────────
    section(E, 'A. BATTERY INPUT (XT90, 6S Li-ion 18–25.2V)', 20, 30, 200, 130)
    E.append(place('Connector_Generic:Conn_01x02','J_BAT','XT90',          40, 60))
    E.append(place('Transistor_FET:Q_PMOS_GSD','Q_REV','Si7415DN',         70, 60, pins_n=3))
    E.append(place('Device:R','R_GATE_REV','10k',                          70, 90))
    E.append(place('Device:D_Zener','D_ZEN_REV','1N4742A_12V',             90, 90))
    E.append(place('Device:Fuse','F_MAIN','80A_ANL',                      110, 60))
    E.append(place('Device:D_TVS','D_TVS_BAT','SMAJ28A',                  140, 80))
    E.append(place('Device:C_Polarized','C_BAT_BULK','470uF/35V',         170, 80))
    # Power symbols for reference net entry (user wires)
    E.append(pwrsym('power:GND','#PWR_BAT_G',  40, 80))
    E.append(pwrsym('power:GND','#PWR_TVS_G', 140, 105))
    E.append(pwrsym('power:GND','#PWR_BLK_G', 170, 105))
    E.append(pwrsym('power:PWR_FLAG','#FLG_VBAT', 50, 30, rot=180))

    # ─────────────────────────────────────────────────────────────────────────
    # Section B: 22V→12V buck module header (top-middle)
    # ─────────────────────────────────────────────────────────────────────────
    section(E, 'B. 22V→12V Buck Module (MP4560 or eq.) — external module',
            220, 30, 360, 130)
    E.append(place('Connector_Generic:Conn_01x04','J_BUCK22_12','VIN/GND/VOUT/GND',
                   270, 70, pins_n=4))
    E.append(pwrsym('power:+12V', '#PWR_12V_OUT', 310, 50))
    E.append(pwrsym('power:GND',  '#PWR_BMOD_G', 310, 105))
    E.append(pwrsym('power:PWR_FLAG','#FLG_12V', 320, 50, rot=0))

    # ─────────────────────────────────────────────────────────────────────────
    # Section C: 12V → 5V TPS62160 buck (top-right)
    # ─────────────────────────────────────────────────────────────────────────
    section(E, 'C. 12V → 5V TPS62160 (3A switching, 17V max)',
            380, 30, 580, 200)
    E.append(place('Regulator_Switching:TPS62160DGK','U_BUCK5','TPS62160DGK',
                   460, 80, pins_n=8, rx=8, ry=-15))
    E.append(place('Device:C','C_BUCK5_IN','10uF',                420, 80))
    E.append(place('Device:L','L_BUCK5','2.2uH',                 500, 70, rot=90))
    E.append(place('Device:C','C_BUCK5_OUT','22uF',              520, 80))
    E.append(place('Device:R','R_FB5_1','180k',                  540, 70))
    E.append(place('Device:R','R_FB5_2','100k',                  540, 90))
    # Ferrite + decoupling (logic 5V island)
    E.append(place('Device:FerriteBead','FB1','600R@100MHz',     460, 130, rot=90))
    E.append(place('Device:C','C_FB_OUT_a','10uF',               490, 130))
    E.append(place('Device:C','C_FB_OUT_b','100nF',              510, 130))
    E.append(pwrsym('power:+12V','#PWR_C5IV', 420, 70))
    E.append(pwrsym('power:GND', '#PWR_C5IG', 420, 90))
    E.append(pwrsym('power:+5V', '#PWR_C5OV', 520, 70))
    E.append(pwrsym('power:GND', '#PWR_C5OG', 520, 90))
    E.append(pwrsym('power:+5V', '#PWR_FB_V', 490, 120))
    E.append(pwrsym('power:GND', '#PWR_FB_G', 490, 140))
    E.append(pwrsym('power:PWR_FLAG','#FLG_5V', 460, 160, rot=0))

    # ─────────────────────────────────────────────────────────────────────────
    # Section D: 5V → 3.3V TPS62160 buck (bottom-right)
    # ─────────────────────────────────────────────────────────────────────────
    section(E, 'D. 5V → 3.3V TPS62160 (3A switching)',
            380, 220, 580, 380)
    E.append(place('Regulator_Switching:TPS62160DGK','U_LDO','TPS62160DGK',
                   460, 280, pins_n=8, rx=8, ry=-15))
    E.append(place('Device:C','C_LDO_IN','10uF',                 420, 280))
    E.append(place('Device:L','L_LDO','2.2uH',                  500, 270, rot=90))
    E.append(place('Device:C','C_LDO_OUT','22uF',               520, 280))
    E.append(place('Device:R','R_FB3_1','220k',                 540, 270))
    E.append(place('Device:R','R_FB3_2','100k',                 540, 290))
    E.append(pwrsym('power:+5V', '#PWR_C3IV', 420, 270))
    E.append(pwrsym('power:GND', '#PWR_C3IG', 420, 300))
    E.append(pwrsym('power:+3V3','#PWR_C3OV', 520, 270))
    E.append(pwrsym('power:GND', '#PWR_C3OG', 520, 300))
    E.append(pwrsym('power:PWR_FLAG','#FLG_3V3', 460, 320, rot=0))

    # ─────────────────────────────────────────────────────────────────────────
    # Notes (bottom-left)
    # ─────────────────────────────────────────────────────────────────────────
    E.append(textnote(
        'PCB GROUNDING NOTE\\n'
        '- Star ground at battery (-) terminal (single point)\\n'
        '- Three separate return paths: motor (heavy), buck (medium), logic (light)\\n'
        '- NO MOTOR CURRENT under ESP32 or ADC area\\n'
        '\\n'
        'POWER FLOW:\\n'
        'XT90 → Q_REV (P-MOSFET ideal-diode) → F_MAIN (80A) → +22V\\n'
        '+22V → BUCK_HDR (external) → +12V\\n'
        '+12V → U_BUCK5 (TPS62160) → +5V → FB1 → +5V_LOGIC\\n'
        '+5V → U_LDO (TPS62160) → +3V3',
        20, 200, sz=1.0))

    return E

# ── Failsafe sheet (BC547→AO3400, OE# inverter, watchdog, relay) ────────────

def sheet_failsafe():
    """ESP32-C3 (failsafe MCU) + AO3400 + relay + 74AHC1G14 inverter."""
    E = []
    section(E, 'A. ESP32-C3 (FAILSAFE WATCHDOG)', 20, 30, 200, 250)
    E.append(place('RF_Module:ESP32-C3-WROOM-02U','U4','ESP32-C3-WROOM-02U',
                   90, 130, pins_n=18, rx=8, ry=-25))
    E.append(place('Device:R','R_EN_U4','10k',                     30, 80))
    E.append(place('Device:C','C_EN_U4','100nF',                   45, 80))
    E.append(place('Switch:SW_Push','SW_RESET_U4','RST',            30, 110, pins_n=2))
    E.append(place('Switch:SW_Push','SW_BOOT_U4','BOOT',            30, 140, pins_n=2))
    E.append(place('Device:R','R_BOOT_U4','10k',                    30, 165))
    E.append(place('Connector_Generic:Conn_01x06','J_PROG_U4','UART_PROG',
                   170, 100, pins_n=6, rx=1, ry=-9))

    section(E, 'B. AO3400 N-MOSFET + RELAY (POWER LAYER)', 220, 30, 420, 200)
    E.append(place('Transistor_FET:AO3400A','Q1','AO3400A',         260, 100, pins_n=3))
    E.append(place('Device:R','R_GATE_PD','100k',                   245, 100))
    E.append(place('Device:R','R_FE_PD','10k',                      290, 100))
    E.append(place('Relay:DIPxx-1Cxx-51x','K1','RELAY_5V_FAILSAFE',
                   360, 110, pins_n=6, rx=8, ry=-15))
    E.append(place('Device:D','D1','1N4007',                        320, 80))

    section(E, 'C. 74AHC1G14 INVERTER (BUFFER OE#)', 440, 30, 580, 130)
    E.append(place('74xGxx:74AHC1G14','U_INV','74AHC1G14',
                   500, 80, pins_n=5, rx=4, ry=-7))

    section(E, 'D. STATUS LEDs', 220, 220, 420, 320)
    E.append(place('Device:LED','D_HEARTBEAT','YEL',                260, 260, pins_n=2))
    E.append(place('Device:R','R_HB','330R',                        290, 260))
    E.append(place('Device:LED','D_FAULT','RED',                    340, 260, pins_n=2))
    E.append(place('Device:R','R_FAULT','330R',                     370, 260))

    # Power & flags
    E.append(pwrsym('power:+3V3', '#PWR_U4V', 90, 95))
    E.append(pwrsym('power:GND',  '#PWR_U4G', 90, 175))
    E.append(pwrsym('power:+5V',  '#PWR_K1V', 380, 90))
    E.append(pwrsym('power:GND',  '#PWR_K1G', 380, 140))
    E.append(pwrsym('power:GND',  '#PWR_Q1G', 260, 130))
    E.append(pwrsym('power:GND',  '#PWR_INVG',500, 100))
    E.append(pwrsym('power:+5V',  '#PWR_INVV',500, 60))
    E.append(pwrsym('power:GND',  '#PWR_LED_HB',260, 290))
    E.append(pwrsym('power:GND',  '#PWR_LED_FT',340, 290))

    E.append(textnote(
        'FAILSAFE MULTI-LAYER ARCHITECTURE:\\n'
        ' Layer 1: K1 relay opens → +5V to BTS7960 cut\\n'
        ' Layer 2: U_INV → 74HCT245 OE# tristates PWM\\n'
        ' Layer 3: FAILSAFE_LATCH → BTS7960 R_EN/L_EN low (DRV_EN)\\n'
        '\\n'
        'Watchdog: heartbeat 50ms, timeout 150ms.\\n'
        'On timeout: drop FAILSAFE_LATCH, set PWMs LOW,\\n'
        '            assert WD_RESET_U2 (reset main ESP32),\\n'
        '            toggle FAULT LED.',
        220, 250, sz=1.0))

    return E

# ── MCU sheet (ESP32-WROOM-32 + Jetson + level shifter) ─────────────────────

def sheet_mcu():
    """ESP32-WROOM-32E (motor controller) + Jetson Orin Nano 40-pin + TXS0108E."""
    E = []
    section(E, 'A. ESP32-WROOM-32E (MOTOR CONTROLLER)', 20, 30, 250, 320)
    E.append(place('RF_Module:ESP32-WROOM-32E','U2','ESP32-WROOM-32E',
                   130, 170, pins_n=39, rx=10, ry=-50))
    E.append(place('Device:R','R_EN_U2','10k',                      40, 90))
    E.append(place('Device:C','C_EN_U2','100nF',                    55, 90))
    E.append(place('Switch:SW_Push','SW_RESET_U2','RST',            40, 120, pins_n=2))
    E.append(place('Switch:SW_Push','SW_BOOT_U2','BOOT',            40, 150, pins_n=2))
    E.append(place('Device:R','R_BOOT_U2','10k',                    40, 175))
    E.append(place('Connector_Generic:Conn_01x06','J_PROG_U2','UART_PROG',
                   220, 100, pins_n=6, rx=1, ry=-9))

    section(E, 'B. JETSON ORIN NANO 40-PIN GPIO (J1)', 270, 30, 480, 320)
    E.append(place('Connector_Generic:Conn_02x20_Odd_Even','J1','JETSON_40P',
                   380, 170, pins_n=40, rx=12, ry=-50))

    section(E, 'C. TXS0108EPW LEVEL SHIFTER (3.3V↔5V)', 500, 30, 680, 200)
    E.append(place('Logic_LevelTranslator:TXS0108EPW','U3','TXS0108EPW',
                   570, 110, pins_n=20, rx=8, ry=-25))
    E.append(place('Device:C','C5','100nF',                         610, 70))
    E.append(place('Device:C','C6','100nF',                         625, 70))

    # Power & flags
    E.append(pwrsym('power:+3V3','#PWR_U2V', 130, 110))
    E.append(pwrsym('power:GND', '#PWR_U2G', 130, 230))
    E.append(pwrsym('power:+3V3','#PWR_J1V', 380, 110))
    E.append(pwrsym('power:GND', '#PWR_J1G', 380, 230))
    E.append(pwrsym('power:+5V', '#PWR_J1_5V', 410, 110))
    E.append(pwrsym('power:+3V3','#PWR_U3VA',570, 80))
    E.append(pwrsym('power:+5V', '#PWR_U3VB',570, 50))
    E.append(pwrsym('power:GND', '#PWR_U3G', 570, 145))

    E.append(textnote(
        'ESP32 GPIO ALLOCATION:\\n'
        '  M1: GPIO18(R)/GPIO19(L)   M2: GPIO21(R)/GPIO22(L)\\n'
        '  M3: GPIO23(R)/GPIO25(L)   M4: GPIO26(R)/GPIO27(L)\\n'
        '  M5: GPIO32(R)/GPIO33(L)   M6: GPIO16(R)/GPIO17(L)\\n'
        '  ISENSE_OUT → ADC1 (GPIO34)  MUX_S0..S3 → free GPIOs',
        20, 340, sz=1.0))

    return E

# ── Motors sheet (74HCT245 buffers + 6 motor connectors + pull-downs + TVS)

def sheet_motors():
    """74HCT245 buffers + 6 motor connectors with pull-downs and TVS protection."""
    E = []
    section(E, 'A. 74HCT245 BUFFERS (DIR=HIGH, OE#=FAILSAFE)', 20, 30, 280, 220)
    E.append(place('74xx:74HC245','U_BUF1','74HCT245 (M1-M4)',
                    80, 110, pins_n=20, rx=10, ry=-25))
    E.append(place('Device:C','C_BUF1_a','100nF',  50, 70))
    E.append(place('Device:C','C_BUF1_b','10uF',  140, 70))
    E.append(place('Device:R','R_DIR1','1k',       60, 60))
    E.append(place('74xx:74HC245','U_BUF2','74HCT245 (M5-M6)',
                   220, 110, pins_n=20, rx=10, ry=-25))
    E.append(place('Device:C','C_BUF2_a','100nF', 190, 70))
    E.append(place('Device:C','C_BUF2_b','10uF',  280, 70))
    E.append(place('Device:R','R_DIR2','1k',      200, 60))
    E.append(pwrsym('power:+5V','#PWR_BUF1V',  80, 80))
    E.append(pwrsym('power:GND','#PWR_BUF1G',  80, 145))
    E.append(pwrsym('power:+5V','#PWR_BUF2V', 220, 80))
    E.append(pwrsym('power:GND','#PWR_BUF2G', 220, 145))

    section(E, 'B. MOTOR CONNECTORS J3..J8 (7-pin: 5V/GND/RPWM/LPWM/DRV_EN/R_IS/L_IS)',
            300, 30, 700, 380)
    # 6 motor connectors arranged 3×2
    for i in range(6):
        m = i + 1
        col, row = i % 3, i // 3
        cx = 360 + col * 110
        cy = 90 + row * 150
        E.append(place('Connector_Generic:Conn_01x07', f'J{m+2}', f'M{m}_DRIVER',
                       cx, cy, pins_n=7, rx=1, ry=-12))
        E.append(pwrsym('power:+5V', f'#PWR_J{m+2}V', cx, cy - 20))
        E.append(pwrsym('power:GND', f'#PWR_J{m+2}G', cx, cy + 20))
        # 3 pull-downs (R_PD_M*_R/L/E)
        E.append(place('Device:R', f'R_PD_M{m}_R','10k', cx - 30, cy - 8))
        E.append(place('Device:R', f'R_PD_M{m}_L','10k', cx - 30, cy + 0))
        E.append(place('Device:R', f'R_PD_M{m}_E','10k', cx - 30, cy + 8))
        E.append(pwrsym('power:GND', f'#PWR_PD_M{m}', cx - 30, cy + 18))
        # 2 TVS diodes
        E.append(place('Device:D_TVS', f'D_TVS_M{m}_R','PESD5V0', cx - 50, cy - 8))
        E.append(place('Device:D_TVS', f'D_TVS_M{m}_L','PESD5V0', cx - 50, cy + 0))
        E.append(pwrsym('power:GND', f'#PWR_TV_M{m}', cx - 50, cy + 18))

    E.append(textnote(
        'MOTOR HARNESS (external):\\n'
        '  J3..J8 → BTS7960 modules (cabled, harness)\\n'
        '  Pin1=+5V, Pin2=GND, Pin3=RPWM, Pin4=LPWM,\\n'
        '  Pin5=DRV_EN, Pin6=R_IS (current sense), Pin7=L_IS\\n'
        '\\n'
        'PWM=12kHz (BTS7960 silent operation)',
        300, 390, sz=1.0))

    return E

# ── Sense sheet (24× RC LPF + CD74HC4067 16-channel mux) ────────────────────

def sheet_sense():
    """RC LP filters (12 channels × 2 = 24 components) + CD74HC4067 mux."""
    E = []
    section(E, 'A. RC LOW-PASS FILTERS (Rs=100Ω, Cs=100nF, fc=15.9kHz)',
            20, 30, 500, 380)

    # 12 RC pairs in 4×3 grid
    for i in range(12):
        m = i // 2 + 1
        side = 'L' if (i % 2 == 1) else 'R'
        col, row = i % 4, i // 4
        cx = 60 + col * 100
        cy = 80 + row * 100
        E.append(place('Device:R', f'R_FILT_M{m}_{side}', '100R', cx, cy))
        E.append(place('Device:C', f'C_FILT_M{m}_{side}', '100nF', cx + 25, cy + 8))
        E.append(pwrsym('power:GND', f'#PWR_F_M{m}{side}', cx + 25, cy + 25))
        E.append(textnote(f'M{m}_{side}_IS', cx - 5, cy - 6, sz=0.9))

    section(E, 'B. CD74HC4067 16-CH MUX', 530, 30, 750, 320)
    E.append(place('74xx:CD74HC4067M','U_MUX','CD74HC4067',
                   640, 170, pins_n=24, rx=10, ry=-30))
    E.append(place('Device:C','C_MUX','100nF', 590, 80))
    E.append(pwrsym('power:+3V3','#PWR_MUXV', 640, 110))
    E.append(pwrsym('power:GND', '#PWR_MUXG', 640, 235))

    E.append(textnote(
        'CURRENT SENSE PIPELINE:\\n'
        ' BTS7960 R_IS/L_IS → motor connector → R(100Ω) → C(100nF) to GND\\n'
        ' (filtered) → CD74HC4067 Y0..Y11 → X (common) → ESP32 ADC\\n'
        ' MUX_S0..S3 select channels (0..15, 4 spare)',
        20, 390, sz=1.0))

    return E

# ── Interface sheet (UART, I2C, brake out, LEDs) ────────────────────────────

def sheet_interface():
    """User I/O: UART debug, I2C sensors, brake out, indicator LEDs."""
    E = []
    section(E, 'A. EXTERNAL CONNECTORS', 20, 30, 300, 200)
    E.append(place('Connector_Generic:Conn_01x03','J9','UART_DEBUG',
                    50, 80, pins_n=3, rx=1, ry=-5))
    E.append(place('Connector_Generic:Conn_01x04','J10','I2C_SENSORS',
                   140, 80, pins_n=4, rx=1, ry=-6))
    E.append(place('Connector_Generic:Conn_01x03','J11','BRAKE_OUT',
                   240, 80, pins_n=3, rx=1, ry=-5))
    E.append(pwrsym('power:GND','#PWR_J9G',  50, 110))
    E.append(pwrsym('power:GND','#PWR_J10G',140, 110))
    E.append(pwrsym('power:+3V3','#PWR_J10V',140, 50))
    E.append(pwrsym('power:GND','#PWR_J11G',240, 110))

    section(E, 'B. I2C PULL-UPS', 320, 30, 420, 130)
    E.append(place('Device:R','R_SDA','4.7k', 350, 70))
    E.append(place('Device:R','R_SCL','4.7k', 380, 70))
    E.append(pwrsym('power:+3V3','#PWR_I2CV', 365, 50))

    section(E, 'C. POWER INDICATOR LEDs', 20, 220, 400, 350)
    leds = [
        ('D_PWR_22V','+24V','RED',  60),
        ('D_PWR_12V','+12V','YEL', 130),
        ('D_PWR_5V', '+5V', 'GRN', 200),
        ('D_PWR_3V3','+3V3','BLU', 270),
    ]
    for ref, rail, col, x in leds:
        E.append(place('Device:LED', ref, col, x, 270, pins_n=2))
        E.append(place('Device:R', f'R_{ref[2:]}', '1k', x, 295))
        E.append(pwrsym(f'power:{rail}', f'#PWR_{ref}V', x, 250))
        E.append(pwrsym('power:GND', f'#PWR_{ref}G', x, 320))

    E.append(textnote(
        'EXTERNAL CONNECTORS:\\n'
        ' J9 (3-pin): UART debug — RX/TX/GND\\n'
        ' J10 (4-pin): I2C sensors — +3V3/GND/SDA/SCL\\n'
        ' J11 (3-pin): Brake out — NC/COM/GND (relay K1 contacts)',
        20, 360, sz=1.0))

    return E

# ── top sheet builder ────────────────────────────────────────────────────────

def top_sheet():
    """Top-level schematic with 6 sheet symbols."""
    E = []
    # Title block annotation
    E.append(textbox('SAFE-ROVER Carrier Board v3.1', 30, 15, sz=2.5))
    E.append(textnote(
        'BTS7960 H-Bridge architecture\\n'
        '6S Li-ion (XT90) → 22V/12V/5V/3V3 rails\\n'
        'Multi-layer hardware failsafe (relay + OE# + DRV_EN)',
        30, 22, sz=1.2))

    # Sheet symbols arranged in a 3×2 grid
    # Each sheet ~70×50mm, gaps of 15mm
    SX, SY = 30, 60
    SW, SH = 70, 55
    GAP = 15
    # Sheet pins: ONLY non-power control signals.
    # Power rails (+22V/+12V/+5V/+3V3/GND) propagate globally via KiCad power symbols.
    # Pins added incrementally as child sheets gain matching hierarchical_labels.
    sheets = [
        ('Power',     'sheets/power.kicad_sch',     0, 0, []),
        ('Failsafe',  'sheets/failsafe.kicad_sch',  1, 0, []),
        ('MCU',       'sheets/mcu.kicad_sch',       2, 0, []),
        ('Motors',    'sheets/motors.kicad_sch',    0, 1, []),
        ('Sense',     'sheets/sense.kicad_sch',     1, 1, []),
        ('Interface', 'sheets/interface.kicad_sch', 2, 1, []),
    ]

    for name, file, col, row, pins in sheets:
        x = SX + col * (SW + GAP)
        y = SY + row * (SH + GAP)
        E.append(sheet_symbol(name, file, x, y, SW, SH, pins))

    return E

# ── main ─────────────────────────────────────────────────────────────────────

def write_sheet(filename, elements, paper='A3', subtitle=''):
    reset_uid()  # per-file UUID space
    lib = build_lib_symbols(POWER_SPECS + ALL_SPECS)
    content = sheet_file(elements, lib, paper=paper, subtitle=subtitle)
    with open(filename, 'w') as f:
        f.write(content)
    return os.path.getsize(filename)

def write_top(filename, elements, paper='A3'):
    reset_uid()
    lib = build_lib_symbols(POWER_SPECS)  # top only needs power for visible flags (none here)
    content = sheet_file(elements, lib, paper=paper, subtitle='Top hierarchical sheet')
    with open(filename, 'w') as f:
        f.write(content)
    return os.path.getsize(filename)

def main():
    os.makedirs(SHEETS_DIR, exist_ok=True)
    print('Building lib_symbols (preview)...')

    sheet_specs = [
        ('power',     sheet_power,     'A2', 'Battery + 3-stage buck'),
        ('failsafe',  sheet_failsafe,  'A2', 'ESP32-C3 + AO3400 + relay + inverter'),
        ('mcu',       sheet_mcu,       'A2', 'ESP32-WROOM + Jetson + level shifter'),
        ('motors',    sheet_motors,    'A2', '74HCT245 buffers + 6 motor connectors'),
        ('sense',     sheet_sense,     'A2', 'RC LP filters + CD74HC4067 mux'),
        ('interface', sheet_interface, 'A2', 'UART + I2C + brake out + LEDs'),
    ]
    for name, fn, paper, subtitle in sheet_specs:
        path = os.path.join(SHEETS_DIR, f'{name}.kicad_sch')
        print(f'Generating sheets/{name}.kicad_sch...')
        try:
            E = fn()
        except Exception as e:
            print(f'  ERROR in {name}: {e}')
            E = [textbox(f'{name.upper()} (failed: {e})', 30, 30, sz=2.0)]
        sz = write_sheet(path, E, paper=paper, subtitle=subtitle)
        print(f'  {name}.kicad_sch: {sz//1024} KB')

    # Top
    print('Generating top sheet carrier_board.kicad_sch...')
    sz = write_top(TOP_FILE, top_sheet(), paper='A3')
    print(f'  carrier_board.kicad_sch: {sz//1024} KB')

    # Verify
    print('Verifying with kicad-cli (load only)...')
    r = subprocess.run(
        ['kicad-cli', 'sch', 'export', 'svg', '--output', '/tmp/v5_verify.svg', TOP_FILE],
        capture_output=True, text=True)
    if r.returncode == 0:
        print('SUCCESS - schematic loads correctly')
        if os.path.exists('/tmp/v5_verify.svg'):
            print(f'SVG size: {os.path.getsize("/tmp/v5_verify.svg")//1024} KB')
    else:
        print('FAILED to load:')
        print(r.stdout)
        print(r.stderr)
        return 1

    print('Running ERC...')
    r = subprocess.run(
        ['kicad-cli', 'sch', 'erc', '--output', '/tmp/v5_erc.txt', TOP_FILE],
        capture_output=True, text=True)
    print(r.stdout[-500:] if r.stdout else r.stderr[-500:])

    return 0

if __name__ == '__main__':
    raise SystemExit(main())
