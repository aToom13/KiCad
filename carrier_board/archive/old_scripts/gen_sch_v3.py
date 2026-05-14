#!/usr/bin/env python3
"""SAFE-ROVER Carrier Board Schematic Generator v3 - properly wired, correct format"""

import uuid, re, os, subprocess

LIBS = {
    'Device': '/usr/share/kicad/symbols/Device.kicad_sym',
    'Connector_Generic': '/usr/share/kicad/symbols/Connector_Generic.kicad_sym',
    'RF_Module': '/usr/share/kicad/symbols/RF_Module.kicad_sym',
    'Logic_LevelTranslator': '/usr/share/kicad/symbols/Logic_LevelTranslator.kicad_sym',
    'Regulator_Linear': '/usr/share/kicad/symbols/Regulator_Linear.kicad_sym',
    'Transistor_BJT': '/usr/share/kicad/symbols/Transistor_BJT.kicad_sym',
    'Relay': '/usr/share/kicad/symbols/Relay.kicad_sym',
    'power': '/usr/share/kicad/symbols/power.kicad_sym',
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
            for i, c in enumerate(content[idx:]):
                if c == '(': depth += 1
                elif c == ')':
                    depth -= 1
                    if depth == 0: return content[idx:idx+i+1]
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

def resolve(lib_path, sym_name, sch_name):
    """Extract symbol, resolve extends if any, clean verbose attrs."""
    raw = extract_sym(lib_path, sym_name)
    if not raw: raise ValueError(f'{sym_name} not found')

    ext = re.search(r'\(extends "([^"]+)"\)', raw)
    if ext:
        parent_name = ext.group(1)
        p = extract_sym(lib_path, parent_name)
        if not p: raise ValueError(f'Parent {parent_name} not found')
        parent_meta = [l for l in p.split('\n')
                       if any(l.strip().startswith(a)
                              for a in ['(in_bom ','(on_board ','(pin_names','(pin_numbers'])]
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

def pwrsym(lib_id, ref, x, y, rot=0):
    val = lib_id.split(':')[-1]
    return (f'  (symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} {rot}) (unit 1)\n'
            f'    (in_bom yes) (on_board yes) (uuid "{uid()}")\n'
            f'    (property "Reference" "{ref}" (at {x:.3f} {y+3:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Value" "{val}" (at {x:.3f} {y-2:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27))))\n'
            f'    (pin "1" (uuid "{uid()}")))')

def comp(lib_id, ref, value, x, y, rot=0, pins=None, rx=2.5, ry=-1.27, mirror=''):
    mirror_s = f' (mirror {mirror})' if mirror else ''
    pin_lines = ''.join(f'\n    (pin "{p}" (uuid "{uid()}"))' for p in (pins or []))
    return (f'  (symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} {rot}){mirror_s} (unit 1)\n'
            f'    (in_bom yes) (on_board yes) (uuid "{uid()}")\n'
            f'    (property "Reference" "{ref}" (at {x+rx:.3f} {y+ry:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27))))\n'
            f'    (property "Value" "{value}" (at {x+rx:.3f} {y+ry+2.54:.3f} 0)\n'
            f'      (effects (font (size 1.27 1.27)))){pin_lines})')

def netlabel(name, x, y, rot=0):
    just = 'left' if rot == 0 else 'right'
    return (f'  (label "{name}" (at {x:.3f} {y:.3f} {rot}) (fields_autoplaced yes)\n'
            f'    (effects (font (size 1.27 1.27)) (justify {just}))\n'
            f'    (uuid "{uid()}"))')

def wire(x1, y1, x2, y2):
    return (f'  (wire (pts (xy {x1:.3f} {y1:.3f}) (xy {x2:.3f} {y2:.3f}))\n'
            f'    (stroke (width 0) (type default)) (uuid "{uid()}"))')

def noconn(x, y):
    return f'  (no_connect (at {x:.3f} {y:.3f}) (uuid "{uid()}"))'

def textbox(s, x, y):
    return (f'  (text "{s}" (at {x:.3f} {y:.3f} 0)\n'
            f'    (effects (font (size 1.5 1.5) (bold yes)) (justify left))\n'
            f'    (uuid "{uid()}"))')

def box(x1, y1, x2, y2):
    return (f'  (rectangle (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f})\n'
            f'    (stroke (width 0.254) (type dash)) (fill (type none)) (uuid "{uid()}"))')

# ── lib_symbols ───────────────────────────────────────────────────────────────

def build_lib_symbols():
    specs = [
        ('Device',              'R',                   'Device:R'),
        ('Device',              'C',                   'Device:C'),
        ('Device',              'D',                   'Device:D'),
        ('Connector_Generic',   'Conn_01x02',          'Connector_Generic:Conn_01x02'),
        ('Connector_Generic',   'Conn_01x03',          'Connector_Generic:Conn_01x03'),
        ('Connector_Generic',   'Conn_01x04',          'Connector_Generic:Conn_01x04'),
        ('Connector_Generic',   'Conn_02x20_Odd_Even', 'Connector_Generic:Conn_02x20_Odd_Even'),
        # AMS1117-3.3 extends AP1117-15 → resolve parent
        ('Regulator_Linear',    'AP1117-15',           'Regulator_Linear:AMS1117-3.3'),
        # BC547 extends Q_NPN_CBE → resolve parent
        ('Transistor_BJT',      'Q_NPN_CBE',           'Transistor_BJT:BC547'),
        ('Logic_LevelTranslator','TXS0108EPW',         'Logic_LevelTranslator:TXS0108EPW'),
        ('RF_Module',           'ESP32-WROOM-32',      'RF_Module:ESP32-WROOM-32'),
        ('RF_Module',           'ESP32-C3-WROOM-02',   'RF_Module:ESP32-C3-WROOM-02'),
        ('Relay',               'DIPxx-1Cxx-51x',      'Relay:DIPxx-1Cxx-51x'),
        ('power',               'GND',                 'power:GND'),
        ('power',               '+3V3',                'power:+3V3'),
        ('power',               '+5V',                 'power:+5V'),
        ('power',               '+12V',                'power:+12V'),
        ('power',               'PWR_FLAG',            'power:PWR_FLAG'),
    ]
    syms = []
    for lib, sym, sch in specs:
        s = resolve(LIBS[lib], sym, sch)
        if sym == 'AP1117-15':
            s = re.sub(r'"AP1117-15"', '"AMS1117-3.3"', s, count=1)
        if sym == 'Q_NPN_CBE':
            s = re.sub(r'"Q_NPN_CBE"', '"BC547"', s, count=1)
        syms.append(s)
    return '  (lib_symbols\n' + '\n'.join(syms) + '\n  )'

# ── Section generators ────────────────────────────────────────────────────────

P_R  = ['1','2'];  P_C = ['1','2'];  P_D = ['1','2']
P_02 = ['1','2'];  P_03 = ['1','2','3'];  P_04 = ['1','2','3','4']
P_20 = [str(i) for i in range(1,41)]
P_ESP32 = [str(i) for i in range(1,40)]
P_C3    = [str(i) for i in range(1,20)]
P_TXS   = [str(i) for i in range(1,21)]
P_RELAY = ['1','2','6','7','8','14']
P_BC547 = ['1','2','3'];  P_LDO = ['1','2','3']

def section_power():
    E = []
    E.append(box(10, 8, 95, 72));  E.append(textbox('POWER MANAGEMENT', 12, 10))

    # J1 - 12V input connector
    # Conn_01x02 at rot=0: pin1 at (cx−5.08, cy), pin2 at (cx−5.08, cy−2.54)
    E.append(comp('Connector_Generic:Conn_01x02','J1','12V_INPUT',
                  22, 32, pins=P_02, rx=1, ry=-3.5))
    E.append(pwrsym('power:+12V','#PWR01', 16.92, 32))          # pin1
    E.append(pwrsym('power:GND', '#PWR02', 16.92, 29.46, rot=270))  # pin2

    # U1 - AMS1117-3.3  (parent AP1117-15 pins: GND@(0,−7.62)→(60,24.38), VO@(7.62,0)→(67.62,32), VI@(−7.62,0)→(52.38,32))
    E.append(comp('Regulator_Linear:AMS1117-3.3','U1','AMS1117-3.3',
                  60, 32, pins=P_LDO, rx=1.5, ry=-3.5))
    E.append(pwrsym('power:+12V','#PWR03', 52.38, 32))           # VI
    E.append(pwrsym('power:+3V3','#PWR04', 67.62, 32))           # VO
    E.append(pwrsym('power:GND', '#PWR05', 60, 39.62, rot=270))  # GND (0,−7.62 → below center)

    # Decoupling caps - Device:C vertical: pin1 at (cx, cy+3.81), pin2 at (cx, cy−3.81)
    for ref, val, cx, rail in [('C1','100uF/16V',38,'power:+12V'),
                                ('C2','10uF/16V', 69,'power:+3V3'),
                                ('C3','100nF',    44,'power:+12V'),
                                ('C4','100nF',    75,'power:+3V3')]:
        cy = 54
        E.append(comp('Device:C', ref, val, cx, cy, pins=P_C, rx=1.5, ry=-6))
        pn = f'#PWR{10+len([x for x in E if "PWR" in x])}'
        E.append(pwrsym(rail,        f'#PWR{len(E)+20}', cx, cy+3.81))
        E.append(pwrsym('power:GND', f'#PWR{len(E)+21}', cx, cy-3.81, rot=270))

    # PWR_FLAG for ERC
    E.append(comp('power:PWR_FLAG','#FLG1','PWR_FLAG', 20, 64, pins=['1'], rx=1, ry=-3))
    E.append(pwrsym('power:GND','#PWR50', 20, 64, rot=270))
    return '\n'.join(E)

def section_jetson():
    E = []
    E.append(box(10, 78, 70, 220));  E.append(textbox('JETSON ORIN NANO  40-PIN', 12, 80))

    # Conn_02x20_Odd_Even at (35, 145)
    # Left col (odd pins, x=cx−5.08=29.92), Right col (even pins, x=cx+7.62=42.62)
    # Y offsets from top: rows 1–20, spacing 2.54mm, first row at +22.86, last at −25.4
    E.append(comp('Connector_Generic:Conn_02x20_Odd_Even','J2','JETSON_40PIN',
                  35, 145, pins=P_20, rx=3, ry=-28))

    CX, CY = 35, 145
    LX, RX = CX-5.08, CX+7.62   # 29.92, 42.62
    y_offs = [22.86,20.32,17.78,15.24,12.7,10.16,7.62,5.08,2.54,0,
              -2.54,-5.08,-7.62,-10.16,-12.7,-15.24,-17.78,-20.32,-22.86,-25.4]

    # Jetson 40-pin mapping
    power_map = {
        1:'power:+3V3', 2:'power:+5V', 4:'power:+5V',
        6:'power:GND',  9:'power:GND', 14:'power:GND',
        17:'power:+3V3',20:'power:GND',25:'power:GND',
        30:'power:GND', 34:'power:GND',39:'power:GND',
    }
    sig_map = {
        3:('I2C_SDA',180), 5:('I2C_SCL',180),
        8:('UART_TX', 0),  10:('UART_RX', 0),
        37:('HEARTBEAT',180),
    }

    pwr_n = 55
    for i, yo in enumerate(y_offs):
        odd, even = 2*i+1, 2*i+2
        ay = CY - yo
        for pin, px in [(odd, LX), (even, RX)]:
            rot_lbl = 180 if px == LX else 0
            if pin in power_map:
                prot = 90 if 'GND' in power_map[pin] else 270
                E.append(pwrsym(power_map[pin], f'#PWR{pwr_n}', px, ay, rot=prot))
                pwr_n += 1
            elif pin in sig_map:
                name, r = sig_map[pin]
                E.append(netlabel(name, px, ay, rot=r))
            else:
                E.append(noconn(px, ay))
    return '\n'.join(E)

def section_esp32():
    E = []
    E.append(box(78, 78, 205, 245));  E.append(textbox('ESP32-WROOM-32  (MOTOR CONTROLLER)', 80, 80))

    # ESP32-WROOM-32 at (140, 162)
    # Left pins at x=cx−15.24=124.76, Right pins at x=cx+15.24=155.24
    # Pin y-positions (from library, relative to symbol center):
    # Left col, top→bottom: 33.02,30.48,27.94,25.4,22.86,20.32,17.78,15.24,12.7,10.16,7.62,5.08,2.54,0,−2.54
    # Right col: 33.02,30.48,27.94,25.4,22.86,20.32,17.78,15.24,12.7,10.16,7.62,5.08,2.54,0,−2.54,−5.08,−7.62,−10.16,−12.7,−15.24,−17.78,−20.32,−22.86,−25.4
    CX, CY = 140, 162
    E.append(comp('RF_Module:ESP32-WROOM-32','U2','ESP32-WROOM-32',
                  CX, CY, pins=P_ESP32, rx=-13, ry=-38))
    LX, RX = CX-15.24, CX+15.24

    # Power pins
    E.append(pwrsym('power:GND', '#PWR100', LX, CY-33.02, rot=90))   # pin1 GND
    E.append(pwrsym('power:+3V3','#PWR101', LX, CY-30.48, rot=270))  # pin2 3V3
    E.append(pwrsym('power:GND', '#PWR102', RX, CY-33.02, rot=90))   # pin38 GND (hidden)
    E.append(pwrsym('power:GND', '#PWR103', CX, CY+38,    rot=270))  # bottom GND

    # Motor PWM outputs (IO25-IO27: left col; IO14,IO12,IO13: left col)
    # Left col pin y-offsets: 10.16=IO25, 7.62=IO26, 5.08=IO27, 2.54=IO14, 0=IO12, −2.54=IO13(pin16 on left)
    for i, (name, yo) in enumerate([('PWM1',10.16),('PWM2',7.62),('PWM3',5.08),
                                     ('PWM4',2.54), ('PWM5',0),   ('PWM6',-2.54)]):
        E.append(netlabel(name, LX, CY-yo, rot=180))

    # UART to Jetson (via level shifter bridge)
    # IO17=pin22 right, IO16=pin21 right (approx y offsets +17.78, +20.32)
    E.append(netlabel('UART_TX', RX, CY-20.32, rot=0))  # ESP32 TXD → Jetson RX
    E.append(netlabel('UART_RX', RX, CY-17.78, rot=0))  # ESP32 RXD ← Jetson TX

    # I2C (IO21=SDA, IO22=SCL)
    E.append(netlabel('I2C_SDA', RX, CY-7.62, rot=0))
    E.append(netlabel('I2C_SCL', RX, CY-5.08, rot=0))

    # EN pull-up resistor
    E.append(comp('Device:R','R_EN','10k', LX-7, CY-27.94, rot=90, pins=P_R, rx=1.5, ry=-5))
    E.append(pwrsym('power:+3V3','#PWR104', LX-7, CY-27.94-3.81))
    E.append(wire(LX-7, CY-27.94+3.81, LX, CY-27.94))  # R_EN → EN pin

    return '\n'.join(E)

def section_level_shifter():
    E = []
    E.append(box(210, 78, 290, 160));  E.append(textbox('LEVEL SHIFTER  3V3 <-> 5V', 212, 80))

    # TXS0108EPW at (250, 115)
    # VCCA pin1 at (cx−2.54, cy−17.78), VCCB pin20 at (cx+2.54, cy−17.78)
    # GND pin11 at (cx, cy+17.78)
    # OE pin10 at (cx−10.16, cy−10.16) - left side
    # A1-A8 left at x=cx−10.16, y: 7.62,5.08,2.54,0,−2.54,−5.08,−7.62,−10.16 (rel)
    # B1-B8 right at x=cx+10.16, y: same offsets
    CX, CY = 250, 115
    E.append(comp('Logic_LevelTranslator:TXS0108EPW','U3','TXS0108EPW',
                  CX, CY, pins=P_TXS, rx=-2, ry=-20))
    LX, RX = CX-10.16, CX+10.16

    E.append(pwrsym('power:+3V3','#PWR110', CX-2.54, CY-17.78, rot=270))  # VCCA
    E.append(pwrsym('power:+5V', '#PWR111', CX+2.54, CY-17.78, rot=270))  # VCCB
    E.append(pwrsym('power:GND', '#PWR112', CX,      CY+17.78, rot=270))  # GND
    E.append(pwrsym('power:+3V3','#PWR113', LX,      CY-10.16, rot=270))  # OE=high

    a_offs = [7.62,5.08,2.54,0,-2.54,-5.08,-7.62,-10.16]
    pwm_nets = ['PWM1','PWM2','PWM3','PWM4','PWM5','PWM6']
    for i, yo in enumerate(a_offs):
        if i < 6:
            E.append(netlabel(pwm_nets[i],       LX, CY-yo, rot=180))  # A side ← ESP32
            E.append(netlabel(pwm_nets[i]+'_5V', RX, CY-yo, rot=0))    # B side → motors
        else:
            E.append(noconn(LX, CY-yo))
            E.append(noconn(RX, CY-yo))

    # Bypass caps
    E.append(comp('Device:C','C5','100nF', 222, 148, pins=P_C, rx=1.5, ry=-6))
    E.append(pwrsym('power:+3V3','#PWR114', 222, 151.81))
    E.append(pwrsym('power:GND', '#PWR115', 222, 144.19, rot=270))

    E.append(comp('Device:C','C6','100nF', 237, 148, pins=P_C, rx=1.5, ry=-6))
    E.append(pwrsym('power:+5V', '#PWR116', 237, 151.81))
    E.append(pwrsym('power:GND', '#PWR117', 237, 144.19, rot=270))

    return '\n'.join(E)

def section_failsafe():
    E = []
    E.append(box(78, 250, 360, 295));  E.append(textbox('FAILSAFE - ESP32-C3 + BC547 + K5 RELAY', 80, 252))

    # ESP32-C3-WROOM-02 at (140, 273)
    # 3V3 pin1 at (cx,cy−22.86), GND pin9 at (cx,cy+22.86)
    # Left pins at x=cx−15.24=124.76, Right pins at x=cx+15.24=155.24
    # EN pin2 at (left, cy−17.78), IO4 pin3 at (left, cy−2.54)
    CX, CY = 135, 273
    E.append(comp('RF_Module:ESP32-C3-WROOM-02','U4','ESP32-C3-WROOM-02',
                  CX, CY, pins=P_C3, rx=-13, ry=-25))
    LX4, RX4 = CX-15.24, CX+15.24

    E.append(pwrsym('power:+3V3','#PWR120', CX, CY-22.86, rot=270))
    E.append(pwrsym('power:GND', '#PWR121', CX, CY+22.86, rot=270))
    E.append(netlabel('HEARTBEAT',  LX4, CY-17.78, rot=180))  # EN/IO as heartbeat
    E.append(netlabel('RELAY_CTRL', LX4, CY-2.54,  rot=180))  # IO4 → relay driver

    # No-connect unused C3 pins
    for yo in [0, 2.54, -5.08, -7.62, -10.16, -12.7, -15.24, -17.78]:
        pass  # skip, just leave floating (no noconn to keep it clean)
    E.append(noconn(RX4, CY-17.78))
    E.append(noconn(RX4, CY-15.24))

    # R1: 10k base resistor at (200, 270), vertical
    # Device:R pin1 at (cx, cy+3.81), pin2 at (cx, cy−3.81)
    R1X, R1Y = 200, 270
    E.append(comp('Device:R','R1','10k', R1X, R1Y, pins=P_R, rx=1.5, ry=-5))
    E.append(netlabel('RELAY_CTRL', R1X, R1Y+3.81, rot=270))  # pin1 (bottom) ← ESP32
    # pin2 (top) at (R1X, R1Y−3.81) → wire to Q1 base

    # Q1: BC547 NPN at (218, 273)
    # Q_NPN_CBE pins: C(1)@(2.54,5.08)rel, B(2)@(−5.08,0)rel, E(3)@(2.54,−5.08)rel
    QX, QY = 218, 273
    E.append(comp('Transistor_BJT:BC547','Q1','BC547', QX, QY, pins=P_BC547, rx=4, ry=-6))
    E.append(wire(R1X, R1Y-3.81, QX-5.08, QY))   # R1 top → Q1 base
    E.append(pwrsym('power:GND','#PWR122', QX+2.54, QY+5.08, rot=270))  # Emitter → GND

    # D1: 1N4007 flyback diode at (236, 263) horizontal
    # D: K(1)@(−3.81,0), A(2)@(3.81,0) → K left, A right
    DX, DY = 236, 263
    E.append(comp('Device:D','D1','1N4007', DX, DY, pins=P_D, rx=-1, ry=-4))
    # Anode (right, DX+3.81) → relay coil+ / collector junction
    # Cathode (left, DX−3.81) → GND (for flyback)
    E.append(pwrsym('power:GND','#PWR123', DX-3.81, DY, rot=90))  # D1 cathode

    # K1: DIPxx-1Cxx-51x relay at (256, 273)
    # Coil+: pin1@(2.54,7.62)rel → (258.54, 265.38) abs
    # Coil−: pin2@(−5.08,−7.62) → (250.92, 280.62) abs
    # NO: pin6@(−5.08,7.62) → (250.92, 265.38)
    # COM: pin7@(5.08,−7.62) → (261.08, 280.62)
    # NC: pin14@(7.62,7.62) → (263.62, 265.38)
    KX, KY = 256, 273
    E.append(comp('Relay:DIPxx-1Cxx-51x','K1','K5_RELAY', KX, KY, pins=P_RELAY, rx=2, ry=-12))

    coil_plus_x, coil_plus_y  = KX+2.54, KY-7.62
    coil_minus_x, coil_minus_y = KX-5.08, KY+7.62

    # Collector → coil+
    E.append(wire(QX+2.54, QY-5.08, coil_plus_x, coil_plus_y))
    # D1 anode → same junction as coil+
    E.append(wire(DX+3.81, DY, coil_plus_x, coil_plus_y))
    # +12V to coil+ (relay coil powered from 12V)
    E.append(pwrsym('power:+12V','#PWR124', coil_plus_x+5, coil_plus_y, rot=90))
    E.append(wire(coil_plus_x, coil_plus_y, coil_plus_x+5, coil_plus_y))
    # Coil− to GND
    E.append(pwrsym('power:GND','#PWR125', coil_minus_x, coil_minus_y, rot=270))

    # Relay contacts
    E.append(netlabel('BRAKE_NO',  KX-5.08, KY-7.62,  rot=180))  # pin6 NO
    E.append(netlabel('BRAKE_COM', KX+5.08, KY+7.62,  rot=0))    # pin7 COM
    E.append(netlabel('BRAKE_NC',  KX+7.62, KY-7.62,  rot=0))    # pin14 NC

    return '\n'.join(E)

def section_motor_connectors():
    E = []
    E.append(box(295, 8, 415, 200));  E.append(textbox('MOTOR PWM CONNECTORS (x6)', 297, 10))

    pwm_5v = ['PWM1_5V','PWM2_5V','PWM3_5V','PWM4_5V','PWM5_5V','PWM6_5V']
    pn = 130
    for i in range(6):
        # Conn_01x03 at (375, 28+i*30) rot=0
        # pin1@(cx−5.08, cy+2.54)=GND, pin2@(cx−5.08,cy)=PWM, pin3@(cx−5.08,cy−2.54)=+5V
        cx, cy = 375, 28+i*30
        E.append(comp('Connector_Generic:Conn_01x03', f'J{i+3}', f'MTR{i+1}_PWM',
                      cx, cy, pins=P_03, rx=1, ry=-4.5))
        px = cx-5.08
        E.append(pwrsym('power:GND',   f'#PWR{pn}',   px, cy+2.54, rot=90))
        E.append(netlabel(pwm_5v[i],                   px, cy,      rot=180))
        E.append(pwrsym('power:+5V',   f'#PWR{pn+1}', px, cy-2.54, rot=270))
        pn += 2
    return '\n'.join(E)

def section_interface_connectors():
    E = []
    E.append(box(295, 205, 415, 295));  E.append(textbox('INTERFACE CONNECTORS', 297, 207))

    pn = 150
    # J9: UART debug
    cx, cy = 375, 222
    E.append(comp('Connector_Generic:Conn_01x03','J9','UART_DEBUG', cx, cy, pins=P_03, rx=1,ry=-4.5))
    px = cx-5.08
    E.append(pwrsym('power:GND','#PWR150', px, cy+2.54, rot=90))
    E.append(netlabel('UART_TX', px, cy,       rot=180))
    E.append(netlabel('UART_RX', px, cy-2.54,  rot=180))

    # J10: I2C sensors
    cx, cy = 375, 250
    E.append(comp('Connector_Generic:Conn_01x04','J10','I2C_SENSORS', cx, cy, pins=P_04, rx=1,ry=-5))
    px = cx-5.08
    E.append(pwrsym('power:GND', '#PWR151', px, cy+3.81, rot=90))
    E.append(pwrsym('power:+3V3','#PWR152', px, cy+1.27, rot=270))
    E.append(netlabel('I2C_SDA', px, cy-1.27, rot=180))
    E.append(netlabel('I2C_SCL', px, cy-3.81, rot=180))

    # J11: Brake/relay output
    cx, cy = 375, 278
    E.append(comp('Connector_Generic:Conn_01x03','J11','BRAKE_OUT', cx, cy, pins=P_03, rx=1,ry=-4.5))
    px = cx-5.08
    E.append(netlabel('BRAKE_NC',  px, cy+2.54, rot=180))
    E.append(netlabel('BRAKE_COM', px, cy,       rot=180))
    E.append(pwrsym('power:GND',  '#PWR153', px, cy-2.54, rot=90))

    return '\n'.join(E)

# ── Main ──────────────────────────────────────────────────────────────────────

def generate():
    print('Building lib_symbols...')
    lib_syms = build_lib_symbols()

    print('Building schematic sections...')
    body = '\n'.join([
        section_power(),
        section_jetson(),
        section_esp32(),
        section_level_shifter(),
        section_failsafe(),
        section_motor_connectors(),
        section_interface_connectors(),
    ])

    sch = (f'(kicad_sch (version 20250114) (generator "safe_rover_v3")\n'
           f'  (uuid "{uid()}")\n'
           f'  (paper "A3")\n'
           f'  (title_block\n'
           f'    (title "SAFE-ROVER Carrier Board")\n'
           f'    (rev "v3.0")\n'
           f'    (company "TEKNOFEST 2026 IKA")\n'
           f'    (comment 1 "Autonomous Ground Vehicle - IKA Category")\n'
           f'    (comment 2 "Jetson Orin Nano + 2xESP32 + TXS0108EPW + K5 Relay")\n'
           f'    (comment 3 "Generated: 2026-05-09")\n'
           f'  )\n\n'
           f'{lib_syms}\n\n'
           f'{body}\n\n'
           f'  (sheet_instances (path "/" (page "1")))\n'
           f')\n')

    print(f'Writing {OUTPUT}...')
    with open(OUTPUT, 'w') as f: f.write(sch)
    print(f'File size: {os.path.getsize(OUTPUT)//1024} KB, lines: {sch.count(chr(10))}')

    print('Verifying with kicad-cli...')
    r = subprocess.run(
        ['kicad-cli','sch','export','svg','--output','/tmp/v3_verify.svg', OUTPUT],
        capture_output=True, text=True)
    if r.returncode == 0:
        print('SUCCESS - schematic loads correctly')
        svg = '/tmp/v3_verify.svg'
        if os.path.exists(svg):
            print(f'SVG size: {os.path.getsize(svg)//1024} KB')
    else:
        print(f'FAILED: {r.stderr.strip() or r.stdout.strip()}')

if __name__ == '__main__':
    generate()
