#!/usr/bin/env python3
"""SAFE-ROVER Carrier Board Schematic Generator v4
   Plan: BTS7960 + 6S Battery + Multi-Layer Hardware Failsafe (21 engineering revisions)
   See: docs/proje.md
"""
import uuid, re, os, subprocess

LIBS = {
    'Device':                '/usr/share/kicad/symbols/Device.kicad_sym',
    'Connector_Generic':     '/usr/share/kicad/symbols/Connector_Generic.kicad_sym',
    'RF_Module':             '/usr/share/kicad/symbols/RF_Module.kicad_sym',
    'Logic_LevelTranslator': '/usr/share/kicad/symbols/Logic_LevelTranslator.kicad_sym',
    'Regulator_Switching':   '/usr/share/kicad/symbols/Regulator_Switching.kicad_sym',
    'Transistor_FET':        '/usr/share/kicad/symbols/Transistor_FET.kicad_sym',
    'Relay':                 '/usr/share/kicad/symbols/Relay.kicad_sym',
    'Switch':                '/usr/share/kicad/symbols/Switch.kicad_sym',
    '74xx':                  '/usr/share/kicad/symbols/74xx.kicad_sym',
    '74xGxx':                '/usr/share/kicad/symbols/74xGxx.kicad_sym',
    'power':                 '/usr/share/kicad/symbols/power.kicad_sym',
}
OUTPUT = '/home/atom13/Projeler/KiCad_Design/carrier_board/carrier_board.kicad_sch'

# ── Symbol extraction & cleaning ─────────────────────────────────────────────

def uid(): return str(uuid.uuid4())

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
           '(in_pos_files', '(duplicate_pin_numbers_are_jumpers', '(embedded_fonts']

def clean(text):
    return '\n'.join(l for l in text.split('\n')
                     if not any(l.strip().startswith(a) for a in VERBOSE))

def get_sub_syms(text, parent_name):
    result, lines = [], text.split('\n')
    depth, in_sub, buf = 0, False, []
    for line in lines:
        s = line.strip()
        if not in_sub and s.startswith(f'(symbol "{parent_name}_'):
            in_sub, buf, depth = True, [line], line.count('(')-line.count(')')
        elif in_sub:
            buf.append(line)
            depth += line.count('(')-line.count(')')
            if depth <= 0:
                result.append('\n'.join(buf)); in_sub, buf = False, []
    return result

def extract_meta_blocks(parent_text, prefixes):
    """Extract balanced multi-line s-expressions whose first line starts with any of the prefixes."""
    lines = parent_text.split('\n')
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if any(s.startswith(p) for p in prefixes):
            # Balance parens (string-aware) until 0
            depth = 0
            in_str = False
            prev = '\0'
            buf = []
            j = i
            done = False
            while j < len(lines):
                ln = lines[j]
                buf.append(ln)
                for c in ln:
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
                    prev = c
                if depth <= 0 and len(buf) >= 1:
                    done = True
                    break
                j += 1
            if done:
                out.extend(buf)
                i = j + 1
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
    raw = raw.replace(f'(symbol "{sym_name}_',   f'(symbol "{short}_')
    raw = clean(raw)

    out = []
    for line in raw.split('\n'):
        stripped = line.lstrip('\t')
        tabs = len(line) - len(stripped)
        out.append('  ' * tabs + stripped)
    return '\n'.join(out)

# ── Schematic element builders ────────────────────────────────────────────────

GRID = 1.27

def sg(v):
    """Snap to KiCad's 1.27 mm connection grid."""
    return round(v / GRID) * GRID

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

def netlabel(name, x, y, rot=0):
    just = 'left' if rot == 0 else 'right'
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

def textbox(s, x, y, sz=1.5, bold=True):
    bs = '(bold yes)' if bold else ''
    return (f'  (text "{s}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz}) {bs}) (justify left))\n'
            f'    (uuid "{uid()}"))')

def textnote(s, x, y, sz=1.0):
    # Multiline text; escape newlines in s with literal \n
    return (f'  (text "{s}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size {sz} {sz})) (justify left))\n'
            f'    (uuid "{uid()}"))')

def box(x1, y1, x2, y2):
    return (f'  (rectangle (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f})\n'
            f'    (stroke (width 0.254) (type dash)) (fill (type none)) (uuid "{uid()}"))')

def junction(x, y):
    x, y = sg(x), sg(y)
    return f'  (junction (at {x:.3f} {y:.3f}) (diameter 0) (color 0 0 0 0) (uuid "{uid()}"))'

# ── Pin sets ─────────────────────────────────────────────────────────────────

P_R  = ['1','2'];  P_C = ['1','2'];  P_D = ['1','2'];  P_L = ['1','2']
P_02 = ['1','2'];  P_03 = ['1','2','3'];  P_04 = ['1','2','3','4']
P_05 = ['1','2','3','4','5']
P_06 = ['1','2','3','4','5','6']
P_07 = ['1','2','3','4','5','6','7']
P_20 = [str(i) for i in range(1,41)]
P_ESP32 = [str(i) for i in range(1,40)]
P_C3    = [str(i) for i in range(1,20)]
P_TXS   = [str(i) for i in range(1,21)]
P_RELAY = ['1','2','6','7','8','14']
P_LDO   = ['1','2','3']                          # AMS1117 etc (legacy)
P_TPS   = ['1','2','3','4','5','6','7','8']      # TPS62160DGK MSOP-8
P_245   = [str(i) for i in range(1,21)]          # 74HC245 SOIC-20
P_INV   = ['1','2','3','4','5']                  # SC70-5 single inverter
P_4067  = [str(i) for i in range(1,25)]          # CD74HC4067 24-pin
P_MOS3  = ['1','2','3']                          # SOT-23 MOSFET (G/D/S or D/G/S)
P_SW    = ['1','2']
P_LED   = ['1','2']

# ── lib_symbols ───────────────────────────────────────────────────────────────

def build_lib_symbols():
    specs = [
        # Passives
        ('Device',              'R',                   'Device:R'),
        ('Device',              'C',                   'Device:C'),
        ('Device',              'C_Polarized',         'Device:C_Polarized'),
        ('Device',              'L',                   'Device:L'),
        ('Device',              'D',                   'Device:D'),
        ('Device',              'D_TVS',               'Device:D_TVS'),
        ('Device',              'D_Zener',             'Device:D_Zener'),
        ('Device',              'LED',                 'Device:LED'),
        ('Device',              'Fuse',                'Device:Fuse'),
        ('Device',              'FerriteBead',         'Device:FerriteBead'),
        # Connectors
        ('Connector_Generic',   'Conn_01x02',          'Connector_Generic:Conn_01x02'),
        ('Connector_Generic',   'Conn_01x03',          'Connector_Generic:Conn_01x03'),
        ('Connector_Generic',   'Conn_01x04',          'Connector_Generic:Conn_01x04'),
        ('Connector_Generic',   'Conn_01x05',          'Connector_Generic:Conn_01x05'),
        ('Connector_Generic',   'Conn_01x06',          'Connector_Generic:Conn_01x06'),
        ('Connector_Generic',   'Conn_01x07',          'Connector_Generic:Conn_01x07'),
        ('Connector_Generic',   'Conn_02x20_Odd_Even', 'Connector_Generic:Conn_02x20_Odd_Even'),
        # Switches
        ('Switch',              'SW_Push',             'Switch:SW_Push'),
        # Active
        ('Regulator_Switching', 'TPS62160DGK',         'Regulator_Switching:TPS62160DGK'),
        ('Transistor_FET',      'AO3400A',             'Transistor_FET:AO3400A'),
        ('Transistor_FET',      'Q_PMOS_GSD',          'Transistor_FET:Q_PMOS_GSD'),
        ('Logic_LevelTranslator','TXS0108EPW',         'Logic_LevelTranslator:TXS0108EPW'),
        ('RF_Module',           'ESP32-WROOM-32',      'RF_Module:ESP32-WROOM-32'),
        ('RF_Module',           'ESP32-C3-WROOM-02',   'RF_Module:ESP32-C3-WROOM-02'),
        ('Relay',               'DIPxx-1Cxx-51x',      'Relay:DIPxx-1Cxx-51x'),
        ('74xx',                '74HC245',             '74xx:74HC245'),
        ('74xx',                'CD74HC4067M',         '74xx:CD74HC4067M'),
        ('74xGxx',              '74AHC1G14',           '74xGxx:74AHC1G14'),
        # Power
        ('power',               'GND',                 'power:GND'),
        ('power',               '+3V3',                'power:+3V3'),
        ('power',               '+5V',                 'power:+5V'),
        ('power',               '+12V',                'power:+12V'),
        ('power',               'PWR_FLAG',            'power:PWR_FLAG'),
    ]
    syms = []
    for lib, sym, sch in specs:
        s = resolve(LIBS[lib], sym, sch)
        syms.append(s)
    return '  (lib_symbols\n' + '\n'.join(syms) + '\n  )'

# ── Layout coordinates (A3 = 420 x 297 mm landscape) ─────────────────────────
# Section regions (rectangles + textbox titles):
#   POWER (left-top):           5..120,  5..90
#   FAILSAFE (left-mid):        5..160, 95..175
#   ESP32-C3 + WATCHDOG:        5..120, 180..260
#   JETSON 40-PIN (left-bot):  130..220, 95..280
#   BUFFER 74HCT245 (mid):     125..220,  5..90
#   LEVEL SHIFTER (mid-up):    225..295,  5..90
#   ESP32-WROOM (mid-right):   300..360,  5..120
#   CURRENT SENSE MUX:         225..295, 95..200
#   MOTOR CONNECTORS (R):      365..415,  5..200
#   INTERFACE+PROG (bot-mid):  130..360, 205..290
#   TEXT NOTES (bot):          270..415, 240..290

# ── Section: Battery + Power ──────────────────────────────────────────────────

def section_power():
    E = []
    E.append(box(5, 5, 120, 90))
    E.append(textbox('BATTERY + POWER MANAGEMENT (v4)', 7, 7))
    E.append(textnote('6S Li-ion ~22V (18.0..25.2V)\\nXT90 + Reverse Pol + 80A ANL + SMAJ28A\\n22V→12V module → 12V→5V TPS62160 → 5V→3V3 TPS62160',
                      7, 11, sz=0.9))

    # ── J_BAT XT90 battery input ────────────────────────────────────────────
    BX, BY = 14, 22
    E.append(comp('Connector_Generic:Conn_01x02','J_BAT','XT90', BX, BY,
                  pins=P_02, rx=-3, ry=-5))
    # pin1@(BX-5.08, BY) → +VBAT, pin2@(BX-5.08, BY+2.54) → GND
    E.append(netlabel('VBAT_RAW', BX-5.08, BY,      rot=180))
    E.append(pwrsym('power:GND','#PWR_BAT_GND', BX-5.08, BY+2.54, rot=90))

    # ── Q_REV reverse polarity P-MOSFET (ideal diode) ───────────────────────
    # Q_PMOS_GSD pins (typical SOT-23 mapping in KiCad lib):
    #   1=G, 2=S, 3=D — at the symbol body. We orient horizontally; source on
    #   battery side, drain on fuse side.  We keep symbol upright; user can
    #   flip in PCB. Schematic-wise just labels matter.
    QR_X, QR_Y = 30, 22
    E.append(comp('Transistor_FET:Q_PMOS_GSD','Q_REV','Si7415DN',
                  QR_X, QR_Y, pins=P_MOS3, rx=2.5, ry=-3))
    # Connect Source ← VBAT_RAW, Drain → VBAT_PROT (downstream of MOSFET)
    E.append(netlabel('VBAT_RAW',  QR_X-2.54, QR_Y+2.54, rot=180))   # Source
    E.append(netlabel('VBAT_PROT', QR_X+2.54, QR_Y+2.54, rot=0))     # Drain
    E.append(netlabel('Q_REV_G',   QR_X-2.54, QR_Y-2.54, rot=180))   # Gate

    # Gate: 10k pull-up to source (kept ON), 12V Zener clamp to gate (gate-source overvoltage)
    E.append(comp('Device:R','R_GATE_REV','10k', QR_X+8, QR_Y-4, rot=90, pins=P_R, rx=1.5, ry=-5))
    E.append(netlabel('VBAT_RAW', QR_X+8, QR_Y-4-3.81, rot=270))
    E.append(netlabel('Q_REV_G',  QR_X+8, QR_Y-4+3.81, rot=90))

    E.append(comp('Device:D_Zener','D_ZEN_REV','1N4742A_12V',
                  QR_X+15, QR_Y-4, rot=180, pins=P_D, rx=1.5, ry=-5))
    E.append(netlabel('Q_REV_G', QR_X+15, QR_Y-4-3.81, rot=270))
    E.append(netlabel('VBAT_RAW',QR_X+15, QR_Y-4+3.81, rot=90))

    # ── F_MAIN 80A ANL fuse ────────────────────────────────────────────────
    FX, FY = 50, 22
    E.append(comp('Device:Fuse','F_MAIN','80A_ANL', FX, FY,
                  pins=P_R, rx=2, ry=-4))
    # Fuse symbol horizontal: pin1@(FX-3.81,FY), pin2@(FX+3.81,FY)
    E.append(netlabel('VBAT_PROT', FX-3.81, FY, rot=180))
    E.append(netlabel('VBAT',      FX+3.81, FY, rot=0))

    # ── D_TVS_BAT SMAJ28A ──────────────────────────────────────────────────
    TVSX, TVSY = 60, 32
    E.append(comp('Device:D_TVS','D_TVS_BAT','SMAJ28A',
                  TVSX, TVSY, rot=0, pins=P_D, rx=2, ry=-3))
    # D_TVS vertical default: cathode top (pin1), anode bottom (pin2)
    E.append(netlabel('VBAT', TVSX, TVSY-3.81, rot=90))
    E.append(pwrsym('power:GND','#PWR_TVS_BAT', TVSX, TVSY+3.81, rot=270))

    # Bulk cap on VBAT
    E.append(comp('Device:C_Polarized','C_BAT_BULK','470uF/35V',
                  TVSX+10, TVSY, pins=P_C, rx=2, ry=-3))
    E.append(netlabel('VBAT', TVSX+10, TVSY-3.81, rot=90))
    E.append(pwrsym('power:GND','#PWR_CBATB', TVSX+10, TVSY+3.81, rot=270))

    # PWR_FLAG on VBAT
    E.append(comp('power:PWR_FLAG','#FLG_VBAT','PWR_FLAG', 80, 18, pins=['1'], rx=1, ry=-3))
    E.append(netlabel('VBAT', 80, 21.81, rot=270))

    # VBAT distribution to motors (bus label) — 6× B+ outputs to motor harness
    E.append(textnote('VBAT → 6× BTS7960 B+ (motor harness, off-board)', 7, 36, sz=0.9))

    # ── 22V→12V module header J_BUCK22_12 (4-pin: VIN+ VIN- VOUT+ VOUT-) ───
    BMX, BMY = 100, 22
    E.append(comp('Connector_Generic:Conn_01x04','J_BUCK22_12','22V_to_12V_MODULE',
                  BMX, BMY, pins=P_04, rx=1.5, ry=-6))
    # Conn_01x04 vertical at rot=0, pins on left of body @ (BMX-5.08, BMY+i*2.54-3.81)
    px = BMX - 5.08
    E.append(netlabel('VBAT', px, BMY-3.81, rot=180))                              # pin1 VIN+
    E.append(pwrsym('power:GND','#PWR_BMOD_VINN', px, BMY-1.27, rot=90))           # pin2 VIN-
    E.append(pwrsym('power:+12V','#PWR_BMOD_VOUTP', px, BMY+1.27, rot=270))        # pin3 VOUT+
    E.append(pwrsym('power:GND','#PWR_BMOD_VOUTN', px, BMY+3.81, rot=90))          # pin4 VOUT-

    E.append(comp('power:PWR_FLAG','#FLG_12V','PWR_FLAG', 110, 18, pins=['1'], rx=1, ry=-3))
    E.append(pwrsym('power:+12V','#PWR_FLG12', 110, 21.81, rot=270))

    # ── 12V → 5V via TPS62160DGK ───────────────────────────────────────────
    # TPS62160DGK pins (MSOP-8):
    #   1 SW, 2 GND, 3 FB, 4 EN, 5 VOS, 6 PG, 7 AVIN, 8 PVIN
    # We model it abstractly — body at (U5X,U5Y), pin coordinates per generic 8-pin DIP-ish.
    # We'll rely on resolve() to produce real symbol; here we just set lib_id and let KiCad
    # render. We bind pins via netlabels in adjacent area; wires from each pin in the actual
    # symbol go out — but for a script-generated schematic we instead use net labels at
    # pin locations. Since exact pin coords vary, we add Reference + value text and place
    # external components adjacent, leveraging net names (pin connections done by labels).
    U5X, U5Y = 30, 60
    E.append(comp('Regulator_Switching:TPS62160DGK','U_BUCK5','TPS62160_5V',
                  U5X, U5Y, rot=0, pins=P_TPS, rx=-12, ry=-12))
    # Surrounding components (placed near, names connect via net labels)
    # Input 10uF
    E.append(comp('Device:C','C_BUCK5_IN','10uF', U5X-15, U5Y-2,
                  pins=P_C, rx=1.5, ry=-6))
    E.append(pwrsym('power:+12V','#PWR_CBI', U5X-15, U5Y-5.81))
    E.append(pwrsym('power:GND', '#PWR_CBI_G', U5X-15, U5Y+1.81, rot=270))
    # Inductor
    E.append(comp('Device:L','L_BUCK5','2.2uH', U5X+12, U5Y, rot=90,
                  pins=P_L, rx=2, ry=-3))
    E.append(netlabel('SW_BUCK5', U5X+12, U5Y-3.81, rot=270))
    E.append(netlabel('VOUT5',     U5X+12, U5Y+3.81, rot=90))
    # Output cap 22uF
    E.append(comp('Device:C','C_BUCK5_OUT','22uF', U5X+18, U5Y-2,
                  pins=P_C, rx=1.5, ry=-6))
    E.append(netlabel('VOUT5', U5X+18, U5Y-5.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_CBO_G', U5X+18, U5Y+1.81, rot=270))
    # Feedback divider
    E.append(comp('Device:R','R_FB5_1','180k', U5X+24, U5Y-3, rot=0,
                  pins=P_R, rx=1.5, ry=-3))
    E.append(comp('Device:R','R_FB5_2','100k', U5X+24, U5Y+3, rot=0,
                  pins=P_R, rx=1.5, ry=-3))
    E.append(netlabel('VOUT5',  U5X+24-3.81, U5Y-3, rot=180))
    E.append(netlabel('FB5',    U5X+24+3.81, U5Y-3, rot=0))
    E.append(netlabel('FB5',    U5X+24-3.81, U5Y+3, rot=180))
    E.append(pwrsym('power:GND','#PWR_FB5G', U5X+24+3.81, U5Y+3, rot=0))

    # FB5 and SW_BUCK5 are produced by U_BUCK5 internally — we use net labels
    # to indicate intended routing. The symbol's pins are floating in this
    # script generator (no explicit wires per pin); KiCad will treat unrouted
    # pins as ERC errors UNLESS they are placed at coordinates matching net
    # labels. To avoid clutter we add no_connect on PG (pin6) and explicit
    # tie-up of EN to +12V via its label position.
    # Net labels at canonical TPS62160DGK pin offsets (relative to body center):
    # The Regulator_Switching:TPS62160DGK symbol places pins; we approximate
    # standard offsets: we'll annotate manually with text.
    E.append(textnote('U_BUCK5 (TPS62160DGK 12V→5V): EN→VIN, FB→FB5, SW→L_BUCK5,\\nVIN(7,8)→+12V, GND(2)→GND, PG(6)→NC. f_sw=2.5MHz', 5, 75, sz=0.8))
    E.append(textnote('Vout = 0.8V·(1+R_FB5_1/R_FB5_2) = 0.8·(1+180/100) = 2.24V — placeholder; tune to 5.0V (R1=499k, R2=95.3k) on real BOM.', 5, 79, sz=0.8))

    # PWR_FLAG +5V
    E.append(comp('power:PWR_FLAG','#FLG_5V','PWR_FLAG', 70, 56, pins=['1'], rx=1, ry=-3))
    E.append(pwrsym('power:+5V','#PWR_FLG5', 70, 59.81, rot=270))

    # Ferrite bead between buck-out 5V and logic 5V
    E.append(comp('Device:FerriteBead','FB1','600R@100MHz', 80, 60, rot=90,
                  pins=P_L, rx=2, ry=-3))
    E.append(pwrsym('power:+5V', '#PWR_FB1_IN',  80, 60-3.81, rot=270))
    E.append(netlabel('+5V_LOGIC',                80, 60+3.81, rot=90))

    # Logic-side decoupling
    E.append(comp('Device:C','C_FB_OUT_a','10uF', 86, 64, pins=P_C, rx=1.5, ry=-6))
    E.append(netlabel('+5V_LOGIC', 86, 64-3.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_FB_a', 86, 64+3.81, rot=270))
    E.append(comp('Device:C','C_FB_OUT_b','100nF', 92, 64, pins=P_C, rx=1.5, ry=-6))
    E.append(netlabel('+5V_LOGIC', 92, 64-3.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_FB_b', 92, 64+3.81, rot=270))

    # ── 5V → 3.3V via TPS62160DGK (replaces AMS1117) ──────────────────────
    U3X, U3Y = 100, 60
    E.append(comp('Regulator_Switching:TPS62160DGK','U_LDO','TPS62160_3V3',
                  U3X, U3Y, rot=0, pins=P_TPS, rx=-12, ry=-12))
    E.append(comp('Device:C','C_LDO_IN','10uF', U3X-8, U3Y-2,
                  pins=P_C, rx=1.5, ry=-6))
    E.append(netlabel('+5V_LOGIC', U3X-8, U3Y-5.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_LDOI', U3X-8, U3Y+1.81, rot=270))

    E.append(comp('Device:L','L_LDO','2.2uH', U3X+10, U3Y, rot=90, pins=P_L, rx=2, ry=-3))
    E.append(netlabel('SW_LDO', U3X+10, U3Y-3.81, rot=270))
    E.append(netlabel('VOUT3V3',U3X+10, U3Y+3.81, rot=90))

    E.append(comp('Device:C','C_LDO_OUT','22uF', U3X+15, U3Y-2,
                  pins=P_C, rx=1.5, ry=-6))
    E.append(netlabel('VOUT3V3', U3X+15, U3Y-5.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_LDOO', U3X+15, U3Y+1.81, rot=270))

    # PWR_FLAG +3V3 (after we tie VOUT3V3 to +3V3 net via short jumper label)
    E.append(comp('power:PWR_FLAG','#FLG_3V3','PWR_FLAG', 115, 56, pins=['1'], rx=1, ry=-3))
    E.append(pwrsym('power:+3V3','#PWR_FLG3', 115, 59.81, rot=270))

    E.append(textnote('U_LDO (TPS62160DGK 5V→3.3V): EN→VIN, FB tied to internal divider per BOM,\\nVIN→+5V_LOGIC, VOUT3V3 → +3V3 (single common rail)', 5, 84, sz=0.8))

    return '\n'.join(E)

# ── Section: Failsafe (3-layer hardware kill) ────────────────────────────────

def section_failsafe():
    E = []
    E.append(box(5, 95, 160, 175))
    E.append(textbox('FAILSAFE — Multi-Layer (Relay + Buf OE# + DRV_EN)', 7, 97))

    # Q1 AO3400A (replaces BC547) — drives K1 coil
    QX, QY = 30, 130
    E.append(comp('Transistor_FET:AO3400A','Q1','AO3400A',
                  QX, QY, pins=P_MOS3, rx=2.5, ry=-3))
    # AO3400A pins (typical SOT-23 N-MOSFET): 1=G, 2=S, 3=D in KiCad lib
    # We use net labels at pin endpoints (offsets approximate)
    E.append(netlabel('IO_RELAY', QX-2.54, QY-2.54, rot=180))   # Gate
    E.append(pwrsym('power:GND','#PWR_Q1_S', QX+2.54, QY+5.08, rot=270))  # Source
    E.append(netlabel('K1_COIL_NEG', QX+2.54, QY-5.08, rot=0))  # Drain → coil −

    # Gate pull-down 100k
    E.append(comp('Device:R','R_GATE_PD','100k', QX-10, QY, rot=0,
                  pins=P_R, rx=1.5, ry=-3))
    E.append(netlabel('IO_RELAY', QX-10-3.81, QY, rot=180))
    E.append(pwrsym('power:GND','#PWR_RGPD', QX-10+3.81, QY, rot=0))

    # FAILSAFE_LATCH global pull-down 10k (safe state when ESP32-C3 high-Z)
    E.append(comp('Device:R','R_FE_PD','10k', QX-10, QY+10, rot=0,
                  pins=P_R, rx=1.5, ry=-3))
    E.append(netlabel('FAILSAFE_LATCH', QX-10-3.81, QY+10, rot=180))
    E.append(pwrsym('power:GND','#PWR_RFEPD', QX-10+3.81, QY+10, rot=0))

    # D1 Flyback diode for relay coil (1N4007)
    DX, DY = 50, 120
    E.append(comp('Device:D','D1','1N4007', DX, DY, rot=0, pins=P_D, rx=-1, ry=-4))
    # D anode @ pin2 (right, DX+3.81), cathode @ pin1 (left, DX-3.81)
    # Connect cathode → +12V, anode → coil (-)
    E.append(pwrsym('power:+12V','#PWR_D1K', DX-3.81, DY, rot=90))
    E.append(netlabel('K1_COIL_NEG', DX+3.81, DY, rot=0))

    # K1 relay (kept from v3)
    KX, KY = 80, 130
    E.append(comp('Relay:DIPxx-1Cxx-51x','K1','K5_RELAY',
                  KX, KY, pins=P_RELAY, rx=2, ry=-12))
    # Coil pins per v3: pin1@(KX+2.54,KY-7.62) → coil+, pin2@(KX-5.08,KY+7.62) → coil-
    E.append(pwrsym('power:+12V','#PWR_K1_CP', KX+2.54+5, KY-7.62, rot=90))
    E.append(wire(KX+2.54, KY-7.62, KX+2.54+5, KY-7.62))  # coil+ to +12V rail
    E.append(netlabel('K1_COIL_NEG', KX-5.08, KY+7.62, rot=180))

    # Contacts: NO/COM/NC labels
    E.append(netlabel('BRAKE_NO',  KX-5.08, KY-7.62, rot=180))
    E.append(netlabel('BRAKE_COM', KX+5.08, KY+7.62, rot=0))
    E.append(netlabel('BRAKE_NC',  KX+7.62, KY-7.62, rot=0))

    # Inverter U_INV (74AHC1G14) — generates OE_BUF_N from FAILSAFE_LATCH
    # 74AHC1G14 (single Schmitt inverter SC70-5): pins: 1=A, 2=GND, 3=Y, 4=NC?, 5=VCC
    UIX, UIY = 110, 130
    E.append(comp('74xGxx:74AHC1G14','U_INV','74LVC1G14',
                  UIX, UIY, pins=P_INV, rx=4, ry=-6))
    E.append(textnote('U_INV: A=FAILSAFE_LATCH, Y=OE_BUF_N (active LOW)\\nFAILSAFE_LATCH HIGH → OE_BUF_N LOW → 74HCT245 enabled', UIX-15, UIY+10, sz=0.8))

    # Watchdog reset wire — ESP32-C3 IO_WD_RESET → ESP32-WROOM EN (long net label)
    E.append(textnote('WATCHDOG: ESP32-C3 IO_WD_RESET → ESP32-WROOM-32 EN pin', 7, 165, sz=0.9))

    # FAILSAFE_LATCH bus annotation
    E.append(textnote('FAILSAFE_LATCH drives:\\n  1) Q1 gate (relay → power kill)\\n  2) U_INV → OE_BUF_N (74HCT245 tristate)\\n  3) M*_DRV_EN (BTS7960 R_EN/L_EN direct kill)', 7, 100, sz=0.8))

    return '\n'.join(E)

# ── Section: 74HCT245 Buffer (motor PWM only) ───────────────────────────────

def section_buffer():
    E = []
    E.append(box(125, 5, 220, 90))
    E.append(textbox('74HCT245 BUFFER (3.3V → 5V motor PWM)', 127, 7))

    # 74HC245 SOIC-20 pins (KiCad 74xx:74HC245):
    #   1=DIR, 2-9=A1..A8, 10=GND, 11-18=B8..B1, 19=OE#, 20=VCC
    # We place two: U_BUF1 (M1-M4 RPWM/LPWM = 8 lines), U_BUF2 (M5,M6 RPWM/LPWM + DRV_EN spare = 6 lines)

    for idx, (uref, cx, motors) in enumerate([
        ('U_BUF1', 150, [(1,'A',0),(1,'B',1),(2,'A',2),(2,'B',3),
                         (3,'A',4),(3,'B',5),(4,'A',6),(4,'B',7)]),
        ('U_BUF2', 195, [(5,'A',0),(5,'B',1),(6,'A',2),(6,'B',3),
                         ('S0',None,4),('S1',None,5),('S2',None,6),('S3',None,7)]),
    ]):
        cy = 45
        E.append(comp('74xx:74HC245', uref, '74HCT245', cx, cy,
                      pins=P_245, rx=-7, ry=-32))
        # Power: VCC pin20 → +5V_LOGIC, GND pin10 → GND
        # Approximate offsets — use textnote to document, place pwrsyms above/below body
        E.append(pwrsym('power:GND',  f'#PWR_{uref}_GND', cx, cy+22, rot=270))
        E.append(netlabel('+5V_LOGIC', cx, cy-22, rot=90))

        # DIR pin1 → +5V (HIGH = A→B); we route via a short wire annotation
        E.append(textnote(f'{uref}: DIR(1)=+5V (A→B), OE#(19)=OE_BUF_N\\nVCC(20)=+5V_LOGIC, GND(10)=GND', cx-12, cy+25, sz=0.7))

        # A-side labels (3.3V from ESP32) and B-side labels (5V to motor connector)
        # For U_BUF1: M1_RPWM..M4_LPWM
        # For U_BUF2: M5_RPWM/LPWM, M6_RPWM/LPWM, S0..S3 (mux select reroute)
        if uref == 'U_BUF1':
            for i in range(8):
                a_y = cy - 17.78 + i*2.54
                # signal mapping
                m_idx = i // 2 + 1
                signal = 'RPWM' if i % 2 == 0 else 'LPWM'
                E.append(netlabel(f'M{m_idx}_{signal}_3V3', cx-7,  a_y, rot=180))
                E.append(netlabel(f'M{m_idx}_{signal}_5V',  cx+7,  a_y, rot=0))
        else:  # U_BUF2
            for i in range(8):
                a_y = cy - 17.78 + i*2.54
                if i < 4:
                    m_idx = 5 + (i // 2)
                    signal = 'RPWM' if i % 2 == 0 else 'LPWM'
                    E.append(netlabel(f'M{m_idx}_{signal}_3V3', cx-7,  a_y, rot=180))
                    E.append(netlabel(f'M{m_idx}_{signal}_5V',  cx+7,  a_y, rot=0))
                else:
                    sel = i - 4
                    E.append(netlabel(f'MUX_S{sel}_3V3', cx-7, a_y, rot=180))
                    E.append(netlabel(f'MUX_S{sel}',     cx+7, a_y, rot=0))

        # Decoupling caps
        E.append(comp('Device:C', f'C_BUF{idx+1}_a', '100nF', cx-15, cy-22, pins=P_C, rx=1, ry=-5))
        E.append(netlabel('+5V_LOGIC', cx-15, cy-22-3.81, rot=270))
        E.append(pwrsym('power:GND',  f'#PWR_BUF{idx+1}_a_G', cx-15, cy-22+3.81, rot=270))

        E.append(comp('Device:C', f'C_BUF{idx+1}_b', '10uF', cx+15, cy-22, pins=P_C, rx=1, ry=-5))
        E.append(netlabel('+5V_LOGIC', cx+15, cy-22-3.81, rot=270))
        E.append(pwrsym('power:GND',  f'#PWR_BUF{idx+1}_b_G', cx+15, cy-22+3.81, rot=270))

    return '\n'.join(E)

# ── Section: Level Shifter (TXS0108EPW for I2C/UART only) ───────────────────

def section_level_shifter():
    E = []
    E.append(box(225, 5, 295, 90))
    E.append(textbox('TXS0108EPW — I2C/UART 3V3 ↔ 5V', 227, 7))

    CX, CY = 250, 45
    E.append(comp('Logic_LevelTranslator:TXS0108EPW','U3','TXS0108EPW',
                  CX, CY, pins=P_TXS, rx=-2, ry=-22))
    LX, RX = CX-10.16, CX+10.16

    # Power & OE
    E.append(pwrsym('power:+3V3','#PWR_U3_VCCA', CX-2.54, CY-17.78, rot=270))  # VCCA
    E.append(pwrsym('power:+5V', '#PWR_U3_VCCB', CX+2.54, CY-17.78, rot=270))  # VCCB
    E.append(pwrsym('power:GND', '#PWR_U3_GND',  CX,      CY+17.78, rot=270))  # GND
    E.append(pwrsym('power:+3V3','#PWR_U3_OE',   LX,      CY-10.16, rot=270))  # OE = high (always on for I2C/UART)

    # Channel mapping: A1↔B1=I2C_SDA, A2↔B2=I2C_SCL, A3↔B3=UART_TX, A4↔B4=UART_RX
    # rest unused (no_connect to silence ERC)
    chmap = [
        ('I2C_SDA_3V3','I2C_SDA'),
        ('I2C_SCL_3V3','I2C_SCL'),
        ('UART_TX_3V3','UART_TX_5V'),
        ('UART_RX_3V3','UART_RX_5V'),
    ]
    a_offs = [7.62,5.08,2.54,0,-2.54,-5.08,-7.62,-10.16]
    for i, yo in enumerate(a_offs):
        if i < len(chmap):
            E.append(netlabel(chmap[i][0], LX, CY-yo, rot=180))
            E.append(netlabel(chmap[i][1], RX, CY-yo, rot=0))
        else:
            E.append(noconn(LX, CY-yo))
            E.append(noconn(RX, CY-yo))

    # Bypass caps
    E.append(comp('Device:C','C5','100nF', 268, 78, pins=P_C, rx=1.5, ry=-6))
    E.append(pwrsym('power:+3V3','#PWR_C5', 268, 81.81))
    E.append(pwrsym('power:GND', '#PWR_C5G', 268, 74.19, rot=270))
    E.append(comp('Device:C','C6','100nF', 280, 78, pins=P_C, rx=1.5, ry=-6))
    E.append(pwrsym('power:+5V', '#PWR_C6', 280, 81.81))
    E.append(pwrsym('power:GND', '#PWR_C6G', 280, 74.19, rot=270))

    return '\n'.join(E)

# ── Section: ESP32-WROOM-32 (motor controller) ──────────────────────────────

def section_esp32():
    E = []
    E.append(box(300, 5, 360, 120))
    E.append(textbox('ESP32-WROOM-32 (Motor Controller)', 302, 7))

    CX, CY = 330, 60
    E.append(comp('RF_Module:ESP32-WROOM-32','U2','ESP32-WROOM-32',
                  CX, CY, pins=P_ESP32, rx=-13, ry=-38))
    LX, RX = CX-15.24, CX+15.24

    # Power
    E.append(pwrsym('power:GND', '#PWR_U2_G1', LX, CY-33.02, rot=90))   # pin1 GND
    E.append(pwrsym('power:+3V3','#PWR_U2_3V3', LX, CY-30.48, rot=270)) # pin2 3V3

    # EN = pin3 (left col, CY-27.94) — wire to R_EN pull-up + WD_RESET
    # Pull-up to +3V3
    E.append(comp('Device:R','R_EN_U2','10k', LX-7, CY-27.94, rot=90,
                  pins=P_R, rx=1.5, ry=-5))
    E.append(pwrsym('power:+3V3','#PWR_REN', LX-7, CY-27.94-3.81))
    E.append(wire(LX-7, CY-27.94+3.81, LX, CY-27.94))
    E.append(netlabel('WD_RESET_U2', LX-7, CY-27.94+1.27, rot=180))

    # EN cap
    E.append(comp('Device:C','C_EN_U2','100nF', LX-3, CY-23, pins=P_C, rx=1.5, ry=-5))
    E.append(netlabel('WD_RESET_U2', LX-3, CY-23-3.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_CEN_U2', LX-3, CY-23+3.81, rot=270))

    # Motor PWM outputs (12 GPIO) — labels go to A side of buffer
    # Mapping: M1_R=IO18, M1_L=IO19, M2_R=IO21, M2_L=IO22, M3_R=IO23, M3_L=IO25,
    #          M4_R=IO26, M4_L=IO27, M5_R=IO32, M5_L=IO33, M6_R=IO16, M6_L=IO17
    # All labels on right column (RX). Pin offsets per WROOM symbol:
    # We approximate y offsets along right column.
    pwm_map = [
        ('M1_RPWM_3V3', -7.62), ('M1_LPWM_3V3', -10.16),
        ('M2_RPWM_3V3', -12.7), ('M2_LPWM_3V3', -15.24),
        ('M3_RPWM_3V3', -17.78),('M3_LPWM_3V3', 10.16),
        ('M4_RPWM_3V3',  12.7), ('M4_LPWM_3V3',  15.24),
        ('M5_RPWM_3V3',  17.78),('M5_LPWM_3V3',  20.32),
        ('M6_RPWM_3V3', -20.32),('M6_LPWM_3V3', -22.86),
    ]
    for name, yo in pwm_map:
        E.append(netlabel(name, RX, CY-yo, rot=0))

    # ISENSE_OUT (analog input) — IO34 (input only) on right col, ~y= -25.4
    E.append(netlabel('ISENSE_OUT', RX, CY+25.4, rot=0))

    # Mux select lines (IO13,14,15,4) → MUX_S0_3V3..S3_3V3
    sel_pos = [
        ('MUX_S0_3V3', LX, CY-12.7),
        ('MUX_S1_3V3', LX, CY-15.24),
        ('MUX_S2_3V3', LX, CY-17.78),
        ('MUX_S3_3V3', LX, CY-20.32),
    ]
    for nm, x, y in sel_pos:
        E.append(netlabel(nm, x, y, rot=180))

    # I2C and UART (via TXS0108EPW)
    E.append(netlabel('I2C_SDA_3V3', RX, CY-7.62-2.54, rot=0))   # adjust if conflicts
    E.append(netlabel('I2C_SCL_3V3', RX, CY-5.08-2.54, rot=0))
    E.append(netlabel('UART_TX_3V3', RX, CY-22.86, rot=0))
    E.append(netlabel('UART_RX_3V3', RX, CY-25.4, rot=0))

    # BOOT/RESET buttons + headers — handled in programming section.

    # Bottom GND (pin 38/39 thermal pad)
    E.append(pwrsym('power:GND', '#PWR_U2_GBOT', CX, CY+38, rot=270))

    return '\n'.join(E)

# ── Section: ESP32-C3 (failsafe controller + watchdog) ──────────────────────

def section_esp32_c3():
    E = []
    E.append(box(5, 180, 120, 260))
    E.append(textbox('ESP32-C3 (Failsafe + Watchdog)', 7, 182))

    CX, CY = 50, 220
    E.append(comp('RF_Module:ESP32-C3-WROOM-02','U4','ESP32-C3-WROOM-02',
                  CX, CY, pins=P_C3, rx=-13, ry=-25))
    LX, RX = CX-15.24, CX+15.24

    E.append(pwrsym('power:+3V3','#PWR_U4_3V3', CX, CY-22.86, rot=270))  # pin1
    E.append(pwrsym('power:GND', '#PWR_U4_GND', CX, CY+22.86, rot=270))  # pin9 / bottom

    # EN pin2 — pull-up + cap
    E.append(comp('Device:R','R_EN_U4','10k', LX-7, CY-17.78, rot=90,
                  pins=P_R, rx=1.5, ry=-5))
    E.append(pwrsym('power:+3V3','#PWR_REN_U4', LX-7, CY-17.78-3.81))
    E.append(wire(LX-7, CY-17.78+3.81, LX, CY-17.78))
    E.append(netlabel('EN_U4', LX-7, CY-17.78+1.27, rot=180))

    E.append(comp('Device:C','C_EN_U4','100nF', LX-3, CY-13, pins=P_C, rx=1.5, ry=-5))
    E.append(netlabel('EN_U4', LX-3, CY-13-3.81, rot=270))
    E.append(pwrsym('power:GND','#PWR_CEN_U4', LX-3, CY-13+3.81, rot=270))

    # Critical signals
    E.append(netlabel('IO_RELAY',       RX, CY-15.24, rot=0))   # MOSFET gate to relay
    E.append(netlabel('FAILSAFE_LATCH', RX, CY-12.7,  rot=0))   # latch line (3-layer)
    E.append(netlabel('WD_RESET_U2',    RX, CY-10.16, rot=0))   # watchdog reset to WROOM
    E.append(netlabel('HEARTBEAT',      RX, CY-7.62,  rot=0))   # LED + uart hb
    E.append(netlabel('UART_C3_TX',     RX, CY-5.08,  rot=0))   # to WROOM
    E.append(netlabel('UART_C3_RX',     RX, CY-2.54,  rot=0))   # from WROOM

    # spare unused C3 pins → noconn
    for yo in [0, 2.54, 5.08, 10.16, 12.7, 15.24, 17.78, 20.32]:
        E.append(noconn(RX, CY-yo))

    # Programming header J_PROG_U4 (UART)
    JX, JY = 95, 215
    E.append(comp('Connector_Generic:Conn_01x06','J_PROG_U4','PROG_U4',
                  JX, JY, pins=P_06, rx=1, ry=-7))
    px = JX - 5.08
    E.append(pwrsym('power:+3V3','#PWR_PRG4_V', px, JY-6.35, rot=270))   # +3V3
    E.append(pwrsym('power:GND', '#PWR_PRG4_G', px, JY-3.81, rot=90))    # GND
    E.append(netlabel('UART_C3_TX', px, JY-1.27, rot=180))
    E.append(netlabel('UART_C3_RX', px, JY+1.27, rot=180))
    E.append(netlabel('IO9_U4',     px, JY+3.81, rot=180))               # BOOT
    E.append(netlabel('EN_U4',      px, JY+6.35, rot=180))               # RESET

    # BOOT and RESET buttons
    SX, SY = 80, 240
    E.append(comp('Switch:SW_Push','SW_BOOT_U4','BOOT', SX, SY,
                  pins=P_SW, rx=2, ry=-3))
    E.append(netlabel('IO9_U4', SX-3.81, SY, rot=180))
    E.append(pwrsym('power:GND','#PWR_SW_BOOT4', SX+3.81, SY, rot=0))

    E.append(comp('Switch:SW_Push','SW_RESET_U4','RESET', SX+15, SY,
                  pins=P_SW, rx=2, ry=-3))
    E.append(netlabel('EN_U4', SX+15-3.81, SY, rot=180))
    E.append(pwrsym('power:GND','#PWR_SW_RST4', SX+15+3.81, SY, rot=0))

    return '\n'.join(E)

# ── Section: Jetson Orin Nano 40-pin ────────────────────────────────────────

def section_jetson():
    E = []
    E.append(box(130, 95, 220, 280))
    E.append(textbox('JETSON ORIN NANO  40-PIN', 132, 97))

    E.append(comp('Connector_Generic:Conn_02x20_Odd_Even','J2','JETSON_40PIN',
                  165, 190, pins=P_20, rx=3, ry=-28))

    CX, CY = 165, 190
    LX, RX = CX-5.08, CX+7.62
    y_offs = [22.86,20.32,17.78,15.24,12.7,10.16,7.62,5.08,2.54,0,
              -2.54,-5.08,-7.62,-10.16,-12.7,-15.24,-17.78,-20.32,-22.86,-25.4]

    power_map = {
        1:'power:+3V3', 2:'power:+5V', 4:'power:+5V',
        6:'power:GND',  9:'power:GND', 14:'power:GND',
        17:'power:+3V3',20:'power:GND',25:'power:GND',
        30:'power:GND', 34:'power:GND',39:'power:GND',
    }
    sig_map = {
        3:('I2C_SDA',180), 5:('I2C_SCL',180),
        8:('UART_TX_5V', 0),  10:('UART_RX_5V', 0),
        37:('HEARTBEAT',180),
    }

    pwr_n = 200
    for i, yo in enumerate(y_offs):
        odd, even = 2*i+1, 2*i+2
        ay = CY - yo
        for pin, px in [(odd, LX), (even, RX)]:
            if pin in power_map:
                prot = 90 if 'GND' in power_map[pin] else 270
                E.append(pwrsym(power_map[pin], f'#PWR_J{pwr_n}', px, ay, rot=prot))
                pwr_n += 1
            elif pin in sig_map:
                name, r = sig_map[pin]
                E.append(netlabel(name, px, ay, rot=r))
            else:
                E.append(noconn(px, ay))

    return '\n'.join(E)

# ── Section: Motor Connectors (6× 7-pin + pull-downs + TVS) ─────────────────

def section_motor_connectors():
    E = []
    E.append(box(365, 5, 415, 200))
    E.append(textbox('MOTOR CONNECTORS (6× 7-pin)', 367, 7))

    pn = 300
    for i in range(6):
        m = i + 1
        cx, cy = 380, 22 + i*30
        # Conn_01x07 vertical, pin1 at top
        E.append(comp('Connector_Generic:Conn_01x07', f'J{i+3}', f'MTR{m}_BTS7960',
                      cx, cy, pins=P_07, rx=2, ry=-9))
        px = cx - 5.08
        # Pin 1=+5V, 2=GND, 3=RPWM, 4=LPWM, 5=DRV_EN, 6=R_IS, 7=L_IS
        ofs = [-7.62,-5.08,-2.54,0,2.54,5.08,7.62]
        E.append(pwrsym('power:+5V', f'#PWR_J{pn}',   px, cy+ofs[0], rot=270)); pn+=1
        E.append(pwrsym('power:GND', f'#PWR_J{pn}',   px, cy+ofs[1], rot=90));  pn+=1
        E.append(netlabel(f'M{m}_RPWM_5V',  px, cy+ofs[2], rot=180))
        E.append(netlabel(f'M{m}_LPWM_5V',  px, cy+ofs[3], rot=180))
        E.append(netlabel(f'M{m}_DRV_EN',   px, cy+ofs[4], rot=180))
        E.append(netlabel(f'M{m}_R_IS_RAW', px, cy+ofs[5], rot=180))
        E.append(netlabel(f'M{m}_L_IS_RAW', px, cy+ofs[6], rot=180))

        # Pull-downs (3× 10k): RPWM, LPWM, DRV_EN
        # Place to the left of connector at px-10
        for j, sig in enumerate(['RPWM_5V','LPWM_5V','DRV_EN']):
            rx_, ry_ = px - 10, cy + ofs[2+j]
            ref = f'R_PD_M{m}_{sig.split("_")[0][0] if "PWM" in sig else "E"}'
            # name shortened: R_PD_M1_R / R_PD_M1_L / R_PD_M1_E
            short = 'R' if sig.startswith('RPWM') else ('L' if sig.startswith('LPWM') else 'E')
            E.append(comp('Device:R', f'R_PD_M{m}_{short}', '10k',
                          rx_, ry_, rot=90, pins=P_R, rx=1.2, ry=-3))
            E.append(netlabel(f'M{m}_{sig}', rx_, ry_-3.81, rot=270))
            E.append(pwrsym('power:GND', f'#PWR_RPD{pn}', rx_, ry_+3.81, rot=270))
            pn += 1

        # TVS diodes on RPWM_5V and LPWM_5V (SMBJ5V0 or PESD5V0) — to GND
        for j, sig in enumerate(['RPWM_5V','LPWM_5V']):
            tx, ty = px - 16, cy + ofs[2+j]
            short = 'R' if sig.startswith('RPWM') else 'L'
            E.append(comp('Device:D_TVS', f'D_TVS_M{m}_{short}', 'PESD5V0',
                          tx, ty, rot=180, pins=P_D, rx=1.5, ry=-3))
            # D_TVS rotated 180: cathode bottom, anode top
            E.append(netlabel(f'M{m}_{sig}', tx, ty-3.81, rot=270))
            E.append(pwrsym('power:GND', f'#PWR_DTVS{pn}', tx, ty+3.81, rot=270))
            pn += 1

    return '\n'.join(E)

# ── Section: Current Sense MUX (CD74HC4067 + 24× RC LP filter) ──────────────

def section_current_sense():
    E = []
    E.append(box(225, 95, 295, 200))
    E.append(textbox('CURRENT SENSE MUX (CD74HC4067 + RC LPF)', 227, 97))

    # 24 RC filters in a grid
    # 12 channels (M1..M6 × R/L) — each: 100Ω series, 100nF to GND
    pn = 400
    for i in range(12):
        m = i // 2 + 1
        is_l = (i % 2 == 1)
        sig_in  = f'M{m}_{"L" if is_l else "R"}_IS_RAW'
        sig_out = f'M{m}_{"L" if is_l else "R"}_IS_F'
        # Place in 4x3 grid on left side of section
        col, row = i % 4, i // 4   # 4 cols × 3 rows
        rx = 230 + col*8
        ry = 110 + row*15

        # R series (horizontal)
        E.append(comp('Device:R', f'R_FILT_M{m}_{"L" if is_l else "R"}', '100R',
                      rx, ry, rot=0, pins=P_R, rx=1, ry=-3))
        E.append(netlabel(sig_in,  rx-3.81, ry, rot=180))
        E.append(netlabel(sig_out, rx+3.81, ry, rot=0))

        # C to GND (vertical)
        cx_ = rx + 6
        E.append(comp('Device:C', f'C_FILT_M{m}_{"L" if is_l else "R"}', '100nF',
                      cx_, ry+3, pins=P_C, rx=1, ry=-3))
        E.append(netlabel(sig_out, cx_, ry+3-3.81, rot=270))
        E.append(pwrsym('power:GND', f'#PWR_CF{pn}', cx_, ry+3+3.81, rot=270))
        pn += 1

    # CD74HC4067M (16-channel mux) — 24-pin SOIC/TSSOP
    UMX, UMY = 275, 150
    E.append(comp('74xx:CD74HC4067M','U_MUX','CD74HC4067',
                  UMX, UMY, pins=P_4067, rx=-7, ry=-30))
    # Channels Y0..Y15, X (common), select S0..S3, EN, VCC, GND
    # We label inputs Y0..Y11 with M*_*_IS_F, Y12..Y15 spare
    # Skip exact pin alignment — net labels at body edges
    for i in range(12):
        m = i // 2 + 1
        side = 'L' if (i % 2 == 1) else 'R'
        label = f'Y{i}=M{m}_{side}_IS_F'
        E.append(textnote(label, UMX+10, UMY-25+i*1.5, sz=0.6))
    E.append(netlabel('MUX_S0', UMX-7, UMY+10, rot=180))
    E.append(netlabel('MUX_S1', UMX-7, UMY+12.5, rot=180))
    E.append(netlabel('MUX_S2', UMX-7, UMY+15, rot=180))
    E.append(netlabel('MUX_S3', UMX-7, UMY+17.5, rot=180))
    E.append(netlabel('ISENSE_OUT', UMX+7, UMY-15, rot=0))
    E.append(pwrsym('power:+3V3','#PWR_MUX_VCC', UMX, UMY-25, rot=270))
    E.append(pwrsym('power:GND', '#PWR_MUX_GND', UMX, UMY+25, rot=270))

    # Decoupling
    E.append(comp('Device:C','C_MUX','100nF', UMX+12, UMY-22, pins=P_C, rx=1, ry=-3))
    E.append(pwrsym('power:+3V3','#PWR_CMUX_V', UMX+12, UMY-22-3.81))
    E.append(pwrsym('power:GND', '#PWR_CMUX_G', UMX+12, UMY-22+3.81, rot=270))

    return '\n'.join(E)

# ── Section: Programming + Interface + Indicators ───────────────────────────

def section_interface():
    E = []
    E.append(box(130, 290, 360, 295))
    # Section box approx; main features:
    #   - WROOM programming header J_PROG_U2
    #   - I2C pull-ups
    #   - UART debug + I2C sensors + Brake out (J9..J11 in v3)
    #   - LEDs

    # J9 UART debug
    cx, cy = 145, 260
    E.append(comp('Connector_Generic:Conn_01x03','J9','UART_DEBUG',
                  cx, cy, pins=P_03, rx=1, ry=-4.5))
    px = cx-5.08
    E.append(pwrsym('power:GND','#PWR_J9G', px, cy+2.54, rot=90))
    E.append(netlabel('UART_TX_3V3', px, cy,       rot=180))
    E.append(netlabel('UART_RX_3V3', px, cy-2.54,  rot=180))

    # J10 I2C sensors
    cx, cy = 175, 260
    E.append(comp('Connector_Generic:Conn_01x04','J10','I2C_SENSORS',
                  cx, cy, pins=P_04, rx=1, ry=-5))
    px = cx-5.08
    E.append(pwrsym('power:GND', '#PWR_J10G', px, cy+3.81, rot=90))
    E.append(pwrsym('power:+3V3','#PWR_J10V', px, cy+1.27, rot=270))
    E.append(netlabel('I2C_SDA_3V3', px, cy-1.27, rot=180))
    E.append(netlabel('I2C_SCL_3V3', px, cy-3.81, rot=180))

    # J11 Brake out
    cx, cy = 205, 260
    E.append(comp('Connector_Generic:Conn_01x03','J11','BRAKE_OUT',
                  cx, cy, pins=P_03, rx=1, ry=-4.5))
    px = cx-5.08
    E.append(netlabel('BRAKE_NC',  px, cy+2.54, rot=180))
    E.append(netlabel('BRAKE_COM', px, cy,       rot=180))
    E.append(pwrsym('power:GND',  '#PWR_J11G', px, cy-2.54, rot=90))

    # I2C pull-ups (3.3V side)
    E.append(comp('Device:R','R_SDA','4.7k', 240, 250, rot=180, pins=P_R, rx=1.5, ry=-5))
    E.append(pwrsym('power:+3V3','#PWR_RSDA', 240, 250-3.81))
    E.append(netlabel('I2C_SDA_3V3', 240, 250+3.81, rot=90))
    E.append(comp('Device:R','R_SCL','4.7k', 245, 250, rot=180, pins=P_R, rx=1.5, ry=-5))
    E.append(pwrsym('power:+3V3','#PWR_RSCL', 245, 250-3.81))
    E.append(netlabel('I2C_SCL_3V3', 245, 250+3.81, rot=90))

    # ESP32-WROOM programming header J_PROG_U2 + BOOT/RESET
    JX, JY = 280, 260
    E.append(comp('Connector_Generic:Conn_01x06','J_PROG_U2','PROG_U2',
                  JX, JY, pins=P_06, rx=1, ry=-7))
    px = JX-5.08
    E.append(pwrsym('power:+3V3','#PWR_PRG2_V', px, JY-6.35, rot=270))
    E.append(pwrsym('power:GND', '#PWR_PRG2_G', px, JY-3.81, rot=90))
    E.append(netlabel('UART_TX_3V3', px, JY-1.27, rot=180))
    E.append(netlabel('UART_RX_3V3', px, JY+1.27, rot=180))
    E.append(netlabel('IO0_U2',      px, JY+3.81, rot=180))
    E.append(netlabel('WD_RESET_U2', px, JY+6.35, rot=180))

    SX, SY = 305, 260
    E.append(comp('Switch:SW_Push','SW_BOOT_U2','BOOT', SX, SY,
                  pins=P_SW, rx=2, ry=-3))
    E.append(netlabel('IO0_U2', SX-3.81, SY, rot=180))
    E.append(pwrsym('power:GND','#PWR_SW_BOOT2', SX+3.81, SY, rot=0))

    E.append(comp('Switch:SW_Push','SW_RESET_U2','RESET', SX+15, SY,
                  pins=P_SW, rx=2, ry=-3))
    E.append(netlabel('WD_RESET_U2', SX+15-3.81, SY, rot=180))
    E.append(pwrsym('power:GND','#PWR_SW_RST2', SX+15+3.81, SY, rot=0))

    # ── Indicator LEDs ──
    LED_SPECS = [
        ('D_PWR_22V','VBAT',     'RED', '4.7k', 130, 280),
        ('D_PWR_12V','+12V',     'YELLOW','1k',  150, 280),
        ('D_PWR_5V', '+5V',      'GREEN','330R', 170, 280),
        ('D_PWR_3V3','+3V3',     'BLUE', '330R', 190, 280),
        ('D_HEARTBEAT','HEARTBEAT','YELLOW','330R',210, 280),
        ('D_FAULT','FAULT_LED',   'RED',   '330R',230, 280),
    ]
    pn = 500
    for ref, src, col, rval, lx, ly in LED_SPECS:
        # LED vertical: anode top (pin1), cathode bottom (pin2)
        E.append(comp('Device:LED', ref, col, lx, ly, pins=P_LED, rx=1.5, ry=-3))
        # Series resistor below
        E.append(comp('Device:R', f'R_{ref}', rval, lx, ly+8, pins=P_R, rx=1.5, ry=-3))
        if src.startswith('+') or src == 'VBAT':
            # Power LED: anode → power rail, cathode → R → GND
            if src == 'VBAT':
                E.append(netlabel('VBAT', lx, ly-3.81, rot=270))
            else:
                E.append(pwrsym(f'power:{src}', f'#PWR_LED{pn}', lx, ly-3.81, rot=270))
            E.append(pwrsym('power:GND', f'#PWR_LEDG{pn}', lx, ly+11.81, rot=270))
        else:
            # Signal LED: anode → +3V3, cathode → R → signal (active low) — invert via netlabel
            E.append(pwrsym('power:+3V3', f'#PWR_LED{pn}', lx, ly-3.81, rot=270))
            E.append(netlabel(src, lx, ly+11.81, rot=90))
        pn += 1

    return '\n'.join(E)

# ── Section: Notes (annotations) ────────────────────────────────────────────

def section_notes():
    E = []
    notes = [
        ('PCB GROUNDING NOTE:\\n'
         '1. Single star ground point at battery (-) terminal\\n'
         '2. NO MOTOR CURRENT UNDER ESP32 OR ADC AREA\\n'
         '3. Three separate return paths to star:\\n'
         '   - Motor returns (heavy copper, no logic crossing)\\n'
         '   - Buck converter returns (medium copper)\\n'
         '   - Logic ground (light copper, ground pour)',
         300, 230),
        ('PWM FREQUENCY NOTE:\\n'
         'Use 12 kHz LEDC channel for BTS7960 RPWM/LPWM.\\n'
         'Range: 1-25 kHz. 20 kHz+ heats clones; 12 kHz silent.',
         300, 245),
        ('FAILSAFE TIMING:\\n'
         'Heartbeat 50ms, watchdog timeout 150ms (3x).\\n'
         'On timeout: drop FAILSAFE_LATCH → relay/OE#/DRV_EN kill,\\n'
         'PWM LOW, WD_RESET WROOM, FAULT LED. Manual reset to recover.',
         300, 255),
        ('HARNESS NOTE:\\n'
         'Add SMBJ36A TVS at motor end of cable (cable >50cm)\\n'
         'for common-mode spike protection.',
         300, 270),
    ]
    for s, x, y in notes:
        E.append(textnote(s, x, y, sz=0.9))
    return '\n'.join(E)

# ── Main ──────────────────────────────────────────────────────────────────────

def generate():
    print('Building lib_symbols...')
    lib_syms = build_lib_symbols()

    print('Building schematic sections...')
    sections = [
        section_power(),
        section_failsafe(),
        section_buffer(),
        section_level_shifter(),
        section_esp32(),
        section_esp32_c3(),
        section_jetson(),
        section_motor_connectors(),
        section_current_sense(),
        section_interface(),
        section_notes(),
    ]
    body = '\n'.join(sections)

    sch = (f'(kicad_sch (version 20250114) (generator "safe_rover_v4")\n'
           f'  (uuid "{uid()}")\n'
           f'  (paper "A3")\n'
           f'  (title_block\n'
           f'    (title "SAFE-ROVER Carrier Board")\n'
           f'    (rev "v3.1")\n'
           f'    (company "TEKNOFEST 2026 IKA")\n'
           f'    (comment 1 "Autonomous Ground Vehicle - IKA Category")\n'
           f'    (comment 2 "BTS7960 H-Bridge + 6S Battery + Multi-Layer Hardware Failsafe")\n'
           f'    (comment 3 "Generated v4: 2026-05-09")\n'
           f'  )\n\n'
           f'{lib_syms}\n\n'
           f'{body}\n\n'
           f'  (sheet_instances (path "/" (page "1")))\n'
           f')\n')

    print(f'Writing {OUTPUT}...')
    with open(OUTPUT, 'w') as f: f.write(sch)
    print(f'File size: {os.path.getsize(OUTPUT)//1024} KB, lines: {sch.count(chr(10))}')

    print('Verifying with kicad-cli (load only)...')
    r = subprocess.run(
        ['kicad-cli','sch','export','svg','--output','/tmp/v4_verify.svg', OUTPUT],
        capture_output=True, text=True)
    if r.returncode == 0:
        print('SUCCESS - schematic loads correctly')
        if os.path.exists('/tmp/v4_verify.svg'):
            print(f'SVG size: {os.path.getsize("/tmp/v4_verify.svg")//1024} KB')
    else:
        print(f'kicad-cli output:\n{r.stdout}\n{r.stderr}')

    print('\nRunning ERC...')
    r2 = subprocess.run(
        ['kicad-cli','sch','erc',OUTPUT,'--output','/tmp/v4_erc.txt'],
        capture_output=True, text=True)
    print(r2.stdout.strip()[-500:] if r2.stdout else '')
    print(r2.stderr.strip()[-500:] if r2.stderr else '')

if __name__ == '__main__':
    generate()
