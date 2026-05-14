#!/usr/bin/env python3
"""
SAFE-ROVER Carrier Board KiCad 7 Schematic Generator
Generates a complete, professional schematic as raw S-expression text.
"""

import uuid
import re
import sys

def uid():
    return str(uuid.uuid4())

def extract_symbol(lib_file, sym_name):
    """Extract a symbol definition from a KiCad symbol library file."""
    with open(lib_file, 'r', encoding='utf-8') as f:
        content = f.read()

    # Find the symbol start
    pattern = r'\t\(symbol "' + re.escape(sym_name) + r'"'
    start_idx = content.find(f'\t(symbol "{sym_name}"')
    if start_idx == -1:
        print(f"WARNING: Symbol '{sym_name}' not found in {lib_file}", file=sys.stderr)
        return None

    # Find matching closing paren by counting parens
    depth = 0
    i = start_idx
    while i < len(content):
        if content[i] == '(':
            depth += 1
        elif content[i] == ')':
            depth -= 1
            if depth == 0:
                return content[start_idx:i+1]
        i += 1
    return None

def make_sym_def(lib_name, sym_name, lib_file):
    """Extract and reformat a symbol for the lib_symbols section."""
    raw = extract_symbol(lib_file, sym_name)
    if raw is None:
        return f'    (symbol "{lib_name}:{sym_name}")'
    # Replace the leading tab with spaces and prefix with lib_name
    raw = raw.strip()
    # Change the symbol name to include library prefix
    raw = raw.replace(f'(symbol "{sym_name}"', f'(symbol "{lib_name}:{sym_name}"', 1)
    # Indent everything with 4 spaces for the lib_symbols section
    lines = raw.split('\n')
    indented = ['    ' + line for line in lines]
    return '\n'.join(indented)

# ─────────────────────────────────────────────────────────────────────────────
# Symbol instances helper
# ─────────────────────────────────────────────────────────────────────────────

def sym_inst(lib_id, x, y, angle, ref, value, footprint="", datasheet="~",
             extra_props=None, mirror_x=False):
    """Generate a symbol instance."""
    mirror_str = ""
    if mirror_x:
        mirror_str = " (mirror x)"

    props = [
        f'    (property "Reference" "{ref}" (at {x+2.032:.3f} {y-1.27:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27))))',
        f'    (property "Value" "{value}" (at {x:.3f} {y+1.27:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27))))',
        f'    (property "Footprint" "{footprint}" (at {x:.3f} {y:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27)) (hide yes)))',
        f'    (property "Datasheet" "{datasheet}" (at {x:.3f} {y:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27)) (hide yes)))',
    ]
    if extra_props:
        props.extend(extra_props)

    props_str = '\n'.join(props)

    return (
        f'  (symbol (lib_id "{lib_id}") (at {x:.3f} {y:.3f} {angle}){mirror_str} (unit 1)\n'
        f'    (in_bom yes) (on_board yes)\n'
        f'    (uuid "{uid()}")\n'
        f'{props_str}\n'
        f'  )'
    )

def wire(x1, y1, x2, y2):
    return (
        f'  (wire (pts (xy {x1:.3f} {y1:.3f}) (xy {x2:.3f} {y2:.3f}))\n'
        f'    (stroke (width 0) (type default))\n'
        f'    (uuid "{uid()}")\n'
        f'  )'
    )

def label(name, x, y, angle=0):
    return (
        f'  (label "{name}" (at {x:.3f} {y:.3f} {angle})\n'
        f'    (effects (font (size 1.27 1.27)))\n'
        f'    (uuid "{uid()}")\n'
        f'  )'
    )

def global_label(name, x, y, shape="input", angle=0):
    return (
        f'  (global_label "{name}" (shape {shape}) (at {x:.3f} {y:.3f} {angle})\n'
        f'    (effects (font (size 1.27 1.27)))\n'
        f'    (uuid "{uid()}")\n'
        f'    (pin (at 0 0 0))\n'
        f'  )'
    )

def no_connect(x, y):
    return f'  (no_connect (at {x:.3f} {y:.3f}) (uuid "{uid()}"))'

def power_sym(lib_id_val, x, y, ref, angle=0):
    """Power flag symbol (VCC, GND, etc.)"""
    value = lib_id_val.split(':')[1] if ':' in lib_id_val else lib_id_val
    return (
        f'  (symbol (lib_id "{lib_id_val}") (at {x:.3f} {y:.3f} {angle}) (unit 1)\n'
        f'    (in_bom yes) (on_board yes)\n'
        f'    (uuid "{uid()}")\n'
        f'    (property "Reference" "{ref}" (at {x:.3f} {y:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27)) (hide yes)))\n'
        f'    (property "Value" "{value}" (at {x:.3f} {y-2.54:.3f} 0)\n'
        f'      (effects (font (size 1.27 1.27))))\n'
        f'  )'
    )

def gnd(x, y, ref):
    return power_sym("power:GND", x, y, ref)

def vcc3v3(x, y, ref):
    return power_sym("power:+3V3", x, y, ref, angle=0)

def vcc5v(x, y, ref):
    return power_sym("power:+5V", x, y, ref, angle=0)

def vcc12v(x, y, ref):
    return power_sym("power:+12V", x, y, ref, angle=0)

def text_box(text, x, y):
    return (
        f'  (text "{text}" (at {x:.3f} {y:.3f} 0)\n'
        f'    (effects (font (size 1.524 1.524) (bold yes)))\n'
        f'    (uuid "{uid()}")\n'
        f'  )'
    )

def rect(x1, y1, x2, y2):
    return (
        f'  (rectangle (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f})\n'
        f'    (stroke (width 0.1524) (type default))\n'
        f'    (fill (type none))\n'
        f'    (uuid "{uid()}")\n'
        f'  )'
    )

# ─────────────────────────────────────────────────────────────────────────────
# Build lib_symbols section
# ─────────────────────────────────────────────────────────────────────────────

DEVICE_LIB = "/usr/share/kicad/symbols/Device.kicad_sym"
CONN_LIB = "/usr/share/kicad/symbols/Connector_Generic.kicad_sym"
RF_LIB = "/usr/share/kicad/symbols/RF_Module.kicad_sym"
LS_LIB = "/usr/share/kicad/symbols/Logic_LevelTranslator.kicad_sym"
RELAY_LIB = "/usr/share/kicad/symbols/Relay.kicad_sym"
BJT_LIB = "/usr/share/kicad/symbols/Transistor_BJT.kicad_sym"
REG_LIB = "/usr/share/kicad/symbols/Regulator_Linear.kicad_sym"
POWER_LIB = "/usr/share/kicad/symbols/power.kicad_sym"

print("Extracting symbol definitions from KiCad libraries...", file=sys.stderr)

lib_syms = []
sym_map = [
    ("Device", "R", DEVICE_LIB),
    ("Device", "C", DEVICE_LIB),
    ("Device", "C_Polarized", DEVICE_LIB),
    ("Device", "D", DEVICE_LIB),
    ("Connector_Generic", "Conn_01x02", CONN_LIB),
    ("Connector_Generic", "Conn_01x03", CONN_LIB),
    ("Connector_Generic", "Conn_01x04", CONN_LIB),
    ("Connector_Generic", "Conn_01x08", CONN_LIB),
    ("Connector_Generic", "Conn_02x20_Odd_Even", CONN_LIB),
    ("RF_Module", "ESP32-WROOM-32", RF_LIB),
    ("RF_Module", "ESP32-C3-WROOM-02", RF_LIB),
    ("Logic_LevelTranslator", "TXS0108EPW", LS_LIB),
    ("Relay", "DIPxx-1Cxx-51x", RELAY_LIB),
    ("Transistor_BJT", "BC547", BJT_LIB),
    ("Regulator_Linear", "AMS1117-3.3", REG_LIB),
    ("power", "GND", POWER_LIB),
    ("power", "+3V3", POWER_LIB),
    ("power", "+5V", POWER_LIB),
    ("power", "+12V", POWER_LIB),
]

for lib_name, sym_name, lib_file in sym_map:
    print(f"  Extracting {lib_name}:{sym_name}...", file=sys.stderr)
    sym_def = make_sym_def(lib_name, sym_name, lib_file)
    if sym_def:
        lib_syms.append(sym_def)

lib_symbols_section = "  (lib_symbols\n" + "\n".join(lib_syms) + "\n  )"

# ─────────────────────────────────────────────────────────────────────────────
# Build all schematic elements
# ─────────────────────────────────────────────────────────────────────────────

elements = []

pwr_cnt = 1  # counter for #PWR references

def next_pwr():
    global pwr_cnt
    ref = f"#PWR{pwr_cnt:03d}"
    pwr_cnt += 1
    return ref

# ═══════════════════════════════════════════════════════════════════════════════
# SECTION BORDERS & LABELS
# ═══════════════════════════════════════════════════════════════════════════════
elements.append(rect(5, 5, 125, 75))
elements.append(text_box("POWER SECTION", 7, 7))

elements.append(rect(128, 5, 235, 65))
elements.append(text_box("LEVEL SHIFTER (TXS0108EPW)", 130, 7))

elements.append(rect(5, 78, 48, 208))
elements.append(text_box("JETSON 40-PIN", 7, 80))

elements.append(rect(50, 78, 145, 208))
elements.append(text_box("ESP32-WROOM-32 MAIN", 52, 80))

elements.append(rect(148, 78, 238, 183))
elements.append(text_box("ESP32-C3-WROOM-02", 150, 80))

elements.append(rect(242, 78, 325, 165))
elements.append(text_box("RELAY K5 CIRCUIT", 244, 80))

elements.append(rect(5, 210, 200, 280))
elements.append(text_box("MOTOR PWM CONNECTORS", 7, 212))

elements.append(rect(202, 210, 415, 280))
elements.append(text_box("SENSOR CONNECTORS", 204, 212))

# ═══════════════════════════════════════════════════════════════════════════════
# POWER SECTION (x=10-120, y=10-70)
# ═══════════════════════════════════════════════════════════════════════════════

# J_12V at (15, 30)
elements.append(sym_inst("Connector_Generic:Conn_01x02", 15, 30, 0, "J_12V", "12V Input"))
# Pin 1 (y=27.5) -> +12V, Pin 2 (y=30) -> GND
elements.append(vcc12v(15, 22.86, next_pwr()))
elements.append(wire(15, 27.46, 15, 22.86))
elements.append(gnd(15, 33.02, next_pwr()))
elements.append(wire(15, 32.54, 15, 33.02))

# J_5V at (15, 50)
elements.append(sym_inst("Connector_Generic:Conn_01x02", 15, 50, 0, "J_5V", "5V Input"))
elements.append(vcc5v(15, 42.86, next_pwr()))
elements.append(wire(15, 47.46, 15, 42.86))
elements.append(gnd(15, 53.02, next_pwr()))
elements.append(wire(15, 52.54, 15, 53.02))

# U_3V3: AMS1117-3.3 at (50, 35)
# Pins: 1=GND, 2=Output, 3=Input (common AMS1117 pinout)
elements.append(sym_inst("Regulator_Linear:AMS1117-3.3", 50, 35, 0, "U_3V3", "AMS1117-3.3"))
# Input (pin3) from +5V
elements.append(vcc5v(57.5, 27, next_pwr()))
elements.append(wire(57.5, 27, 57.5, 32.5))
# Output (pin2) to +3V3
elements.append(vcc3v3(42.5, 27, next_pwr()))
elements.append(wire(42.5, 27, 42.5, 32.5))
# GND (pin1)
elements.append(gnd(50, 42.5, next_pwr()))
elements.append(wire(50, 42.5, 50, 40))

# C1: 10uF at (75, 25) - on +3V3 output
elements.append(sym_inst("Device:C_Polarized", 75, 25, 0, "C1", "10uF"))
elements.append(vcc3v3(75, 18, next_pwr()))
elements.append(wire(75, 18, 75, 21.2))
elements.append(gnd(75, 32, next_pwr()))
elements.append(wire(75, 32, 75, 28.8))

# C2: 10uF at (85, 25)
elements.append(sym_inst("Device:C_Polarized", 85, 25, 0, "C2", "10uF"))
elements.append(vcc3v3(85, 18, next_pwr()))
elements.append(wire(85, 18, 85, 21.2))
elements.append(gnd(85, 32, next_pwr()))
elements.append(wire(85, 32, 85, 28.8))

# C3: 100nF at (75, 40)
elements.append(sym_inst("Device:C", 75, 40, 0, "C3", "100nF"))
elements.append(vcc3v3(75, 33, next_pwr()))
elements.append(wire(75, 33, 75, 36.2))
elements.append(gnd(75, 47.5, next_pwr()))
elements.append(wire(75, 47.5, 75, 43.8))

# C4: 100nF at (85, 40)
elements.append(sym_inst("Device:C", 85, 40, 0, "C4", "100nF"))
elements.append(vcc3v3(85, 33, next_pwr()))
elements.append(wire(85, 33, 85, 36.2))
elements.append(gnd(85, 47.5, next_pwr()))
elements.append(wire(85, 47.5, 85, 43.8))

# R_SCL: 4.7k pull-up at (75, 58) - vertical resistor
elements.append(sym_inst("Device:R", 75, 58, 0, "R_SCL", "4.7k"))
elements.append(vcc3v3(75, 51, next_pwr()))
elements.append(wire(75, 51, 75, 54.2))
# I2C_SCL label at bottom
elements.append(label("I2C_SCL", 75, 65.4, 0))
elements.append(wire(75, 65.4, 75, 61.8))

# R_SDA: 4.7k pull-up at (85, 58)
elements.append(sym_inst("Device:R", 85, 58, 0, "R_SDA", "4.7k"))
elements.append(vcc3v3(85, 51, next_pwr()))
elements.append(wire(85, 51, 85, 54.2))
elements.append(label("I2C_SDA", 85, 65.4, 0))
elements.append(wire(85, 65.4, 85, 61.8))

# ═══════════════════════════════════════════════════════════════════════════════
# LEVEL SHIFTER TXS0108EPW (x=130-230, y=10-60)
# ═══════════════════════════════════════════════════════════════════════════════

# TXS0108EPW at (175, 35)
elements.append(sym_inst("Logic_LevelTranslator:TXS0108EPW", 175, 35, 0, "U_LS1", "TXS0108EPW"))
# VCCA (3.3V side) and VCCB (5V side) power
elements.append(vcc3v3(162, 18, next_pwr()))
elements.append(wire(162, 18, 162, 25))
elements.append(vcc5v(188, 18, next_pwr()))
elements.append(wire(188, 18, 188, 25))
elements.append(gnd(175, 50, next_pwr()))
elements.append(wire(175, 50, 175, 48))

# Signal labels on A side (3.3V, Jetson side)
for i, sig in enumerate(["I2C_SCL", "I2C_SDA", "JETSON_UART_TX", "JETSON_UART_RX",
                           "HEARTBEAT", "LS_A6", "LS_A7", "LS_A8"]):
    lx = 152
    ly = 27 + i * 2.54
    elements.append(label(sig, lx, ly, 180))
    elements.append(wire(lx, ly, lx+5, ly))

# Signal labels on B side (5V / ESP side)
for i, sig in enumerate(["I2C_SCL_5V", "I2C_SDA_5V", "ESP32_UART_TX", "ESP32_UART_RX",
                           "HEARTBEAT_OUT", "LS_B6", "LS_B7", "LS_B8"]):
    lx = 198
    ly = 27 + i * 2.54
    elements.append(label(sig, lx, ly, 0))
    elements.append(wire(lx-5, ly, lx, ly))

# ═══════════════════════════════════════════════════════════════════════════════
# JETSON 40-PIN (x=5-48, y=80-200)
# ═══════════════════════════════════════════════════════════════════════════════

# Conn_02x20_Odd_Even at (20, 140) - 40-pin dual-row
elements.append(sym_inst("Connector_Generic:Conn_02x20_Odd_Even", 20, 140, 0, "J_JETSON", "Jetson_40pin"))
elements.append(vcc3v3(9, 101.6, next_pwr()))
elements.append(wire(9, 101.6, 9, 103))

# Key signal labels on Jetson connector
# Left column (odd pins 1-39) and right column (even pins 2-40)
# Simplified: add labels for key signals
jetson_sigs = {
    3: "I2C_SDA",      # Pin 3: SDA
    5: "I2C_SCL",      # Pin 5: SCL
    8: "JETSON_UART_TX",  # Pin 8: TXD
    10: "JETSON_UART_RX", # Pin 10: RXD
    11: "HEARTBEAT",   # Pin 11: GPIO17
}

# Odd pins on left (x=9), Even pins on right (x=31)
# Pin 1 starts at y=103.3, spacing 2.54
# Odd pins: 1,3,5,...39 at y = 103.3 + (n-1)/2*2.54 for pin n (odd)
# Even pins: 2,4,6,...40 at y = 103.3 + (n-2)/2*2.54 for pin n (even)
for pin_n, sig in jetson_sigs.items():
    if pin_n % 2 == 1:  # odd pin, left side
        px = 9
        py = 103.3 + ((pin_n - 1) // 2) * 2.54
        elements.append(label(sig, px - 5, py, 180))
        elements.append(wire(px - 5, py, px, py))
    else:  # even pin, right side
        px = 31
        py = 103.3 + ((pin_n - 2) // 2) * 2.54
        elements.append(label(sig, px + 5, py, 0))
        elements.append(wire(px, py, px + 5, py))

# GND on pin 6
elements.append(gnd(9, 118.3, next_pwr()))
elements.append(wire(9, 116.3, 9, 118.3))

# +3V3 on pin 1
elements.append(vcc3v3(9, 100.8, next_pwr()))
elements.append(wire(9, 100.8, 9, 103.3))

# +5V on pin 2
elements.append(vcc5v(31, 100.8, next_pwr()))
elements.append(wire(31, 100.8, 31, 103.3))

# ═══════════════════════════════════════════════════════════════════════════════
# ESP32-WROOM-32 MAIN (x=50-140, y=80-200)
# ═══════════════════════════════════════════════════════════════════════════════

# ESP32-WROOM-32 at (90, 135)
elements.append(sym_inst("RF_Module:ESP32-WROOM-32", 90, 135, 0, "U_ESP32_MAIN", "ESP32-WROOM-32"))

# VCC and GND
elements.append(vcc3v3(75, 88, next_pwr()))
elements.append(wire(75, 88, 75, 92))
elements.append(gnd(90, 183, next_pwr()))
elements.append(wire(90, 183, 90, 181))

# Signal labels for ESP32 main GPIOs
# Left side pins (input side)
esp32_main_left = [
    ("ESP32_UART_RX", 75, 107.9),
    ("ESP32_UART_TX", 75, 110.5),
    ("I2C_SCL_5V", 75, 118.7),
    ("I2C_SDA_5V", 75, 121.3),
]
for sig, lx, ly in esp32_main_left:
    elements.append(label(sig, lx - 8, ly, 180))
    elements.append(wire(lx - 8, ly, lx, ly))

# Right side pins (GPIO outputs)
esp32_main_right = [
    ("PWM_M1", 105, 97.6),
    ("PWM_M2", 105, 100.2),
    ("PWM_M3", 105, 102.8),
    ("PWM_M4", 105, 105.4),
    ("PWM_M5", 105, 108.0),
    ("PWM_M6", 105, 110.6),
    ("SERVO_PAN", 105, 113.2),
    ("SERVO_TILT", 105, 115.8),
]
for sig, lx, ly in esp32_main_right:
    elements.append(label(sig, lx + 5, ly, 0))
    elements.append(wire(lx, ly, lx + 5, ly))

# ═══════════════════════════════════════════════════════════════════════════════
# ESP32-C3-WROOM-02 (x=150-230, y=80-180)
# ═══════════════════════════════════════════════════════════════════════════════

# ESP32-C3 at (185, 125)
elements.append(sym_inst("RF_Module:ESP32-C3-WROOM-02", 185, 125, 0, "U_ESP32C3", "ESP32-C3-WROOM-02"))

# VCC and GND
elements.append(vcc3v3(170, 88, next_pwr()))
elements.append(wire(170, 88, 170, 92))
elements.append(gnd(185, 170, next_pwr()))
elements.append(wire(185, 170, 185, 168))

# Signal labels for ESP32-C3
esp32c3_sigs = [
    ("LORA_SCK", 200, 100),
    ("LORA_MOSI", 200, 102.5),
    ("LORA_MISO", 200, 105),
    ("LORA_CS", 200, 107.5),
    ("HC_TRIG1", 200, 110),
    ("HC_ECHO1", 200, 112.5),
    ("HC_TRIG2", 200, 115),
    ("HC_ECHO2", 200, 117.5),
    ("RELAY_K5_DRV", 200, 120),
    ("HEARTBEAT_IN", 170, 100),
]
for sig, lx, ly in esp32c3_sigs[:-1]:
    elements.append(label(sig, lx + 5, ly, 0))
    elements.append(wire(lx, ly, lx + 5, ly))

# HEARTBEAT_IN on left side
elements.append(label("HEARTBEAT_OUT", 160, 100, 180))
elements.append(wire(160, 100, 170, 100))

# ═══════════════════════════════════════════════════════════════════════════════
# RELAY K5 CIRCUIT (x=245-320, y=80-160)
# ═══════════════════════════════════════════════════════════════════════════════

# K5: Relay at (270, 100)
elements.append(sym_inst("Relay:DIPxx-1Cxx-51x", 270, 100, 0, "K5", "SRD-12VDC-SL-C"))
elements.append(vcc12v(270, 84, next_pwr()))
elements.append(wire(270, 84, 270, 87))
elements.append(gnd(270, 115, next_pwr()))
elements.append(wire(270, 113, 270, 115))

# D1: Flyback diode at (285, 90)
elements.append(sym_inst("Device:D", 285, 90, 0, "D1", "1N4007"))
elements.append(vcc12v(285, 84, next_pwr()))
elements.append(wire(285, 84, 285, 87))
elements.append(gnd(285, 95, next_pwr()))
elements.append(wire(285, 93, 285, 95))

# Q1: BC547 transistor at (260, 130)
elements.append(sym_inst("Transistor_BJT:BC547", 260, 130, 0, "Q1", "BC547"))
elements.append(gnd(260, 140, next_pwr()))
elements.append(wire(260, 136, 260, 140))
# Collector to relay coil
elements.append(wire(260, 124, 270, 124))
elements.append(wire(270, 113, 270, 124))

# R_K5: Base resistor at (248, 125)
elements.append(sym_inst("Device:R", 248, 125, 90, "R_K5", "1k"))
# Left end -> RELAY_K5_DRV label
elements.append(label("RELAY_K5_DRV", 238, 125, 180))
elements.append(wire(238, 125, 244.2, 125))
# Right end -> Q1 base
elements.append(wire(251.8, 125, 255, 125))

# J_RELAY_OUT: Connector at (300, 100)
elements.append(sym_inst("Connector_Generic:Conn_01x03", 300, 100, 0, "J_RELAY_OUT", "BRAKE_K5"))
# Connect NO/NC/COM of relay
elements.append(label("RELAY_NO", 310, 96, 0))
elements.append(wire(305, 96, 310, 96))
elements.append(label("RELAY_COM", 310, 98.5, 0))
elements.append(wire(305, 98.5, 310, 98.5))
elements.append(label("RELAY_NC", 310, 101, 0))
elements.append(wire(305, 101, 310, 101))

# ═══════════════════════════════════════════════════════════════════════════════
# MOTOR PWM CONNECTORS (x=10-195, y=215-270)
# ═══════════════════════════════════════════════════════════════════════════════

motor_sigs = ["PWM_M1", "PWM_M2", "PWM_M3", "PWM_M4", "PWM_M5", "PWM_M6"]
for i in range(6):
    mx = 15 + i * 30
    my = 240
    ref = f"J_M{i+1}"
    elements.append(sym_inst("Connector_Generic:Conn_01x03", mx, my, 0, ref, "Motor_N_PWM"))
    # Pin 1: PWM signal
    elements.append(label(motor_sigs[i], mx - 10, my - 3.81, 180))
    elements.append(wire(mx - 10, my - 3.81, mx - 5, my - 3.81))
    # Pin 2: GND
    elements.append(gnd(mx, my + 3, next_pwr()))
    elements.append(wire(mx, my + 1.27, mx, my + 3))
    # Pin 3: +12V for motor
    elements.append(vcc12v(mx + 5, my - 3.81, next_pwr()))
    elements.append(wire(mx + 3.81, my - 3.81, mx + 5, my - 3.81))

# ═══════════════════════════════════════════════════════════════════════════════
# SENSOR CONNECTORS (x=200-410, y=215-270)
# ═══════════════════════════════════════════════════════════════════════════════

# J_IMU: BNO055_I2C at (205, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x04", 205, 240, 0, "J_IMU", "BNO055_I2C"))
for idx, sig in enumerate(["VCC", "GND", "I2C_SCL", "I2C_SDA"]):
    py = 240 - 3.81 + idx * 2.54
    if sig == "VCC":
        elements.append(vcc3v3(205 - 10, py, next_pwr()))
        elements.append(wire(205 - 10, py, 205 - 5, py))
    elif sig == "GND":
        elements.append(gnd(205 - 10, py, next_pwr()))
        elements.append(wire(205 - 10, py, 205 - 5, py))
    else:
        elements.append(label(sig, 205 - 15, py, 180))
        elements.append(wire(205 - 15, py, 205 - 5, py))

# J_LORA: LoRa_SPI at (235, 240) - 8-pin
elements.append(sym_inst("Connector_Generic:Conn_01x08", 235, 240, 0, "J_LORA", "LoRa_SPI"))
lora_sigs = ["VCC", "GND", "LORA_SCK", "LORA_MOSI", "LORA_MISO", "LORA_CS", "LORA_RST", "LORA_DIO0"]
for idx, sig in enumerate(lora_sigs):
    py = 240 - 8.89 + idx * 2.54
    if sig == "VCC":
        elements.append(vcc3v3(235 - 10, py, next_pwr()))
        elements.append(wire(235 - 10, py, 235 - 5, py))
    elif sig == "GND":
        elements.append(gnd(235 - 10, py, next_pwr()))
        elements.append(wire(235 - 10, py, 235 - 5, py))
    else:
        elements.append(label(sig, 235 - 15, py, 180))
        elements.append(wire(235 - 15, py, 235 - 5, py))

# J_SONAR1: HC-SR04_1 at (280, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x04", 280, 240, 0, "J_SONAR1", "HC-SR04_1"))
for idx, sig in enumerate(["VCC", "GND", "HC_TRIG1", "HC_ECHO1"]):
    py = 240 - 3.81 + idx * 2.54
    if sig == "VCC":
        elements.append(vcc5v(280 - 10, py, next_pwr()))
        elements.append(wire(280 - 10, py, 280 - 5, py))
    elif sig == "GND":
        elements.append(gnd(280 - 10, py, next_pwr()))
        elements.append(wire(280 - 10, py, 280 - 5, py))
    else:
        elements.append(label(sig, 280 - 15, py, 180))
        elements.append(wire(280 - 15, py, 280 - 5, py))

# J_SONAR2: HC-SR04_2 at (305, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x04", 305, 240, 0, "J_SONAR2", "HC-SR04_2"))
for idx, sig in enumerate(["VCC", "GND", "HC_TRIG2", "HC_ECHO2"]):
    py = 240 - 3.81 + idx * 2.54
    if sig == "VCC":
        elements.append(vcc5v(305 - 10, py, next_pwr()))
        elements.append(wire(305 - 10, py, 305 - 5, py))
    elif sig == "GND":
        elements.append(gnd(305 - 10, py, next_pwr()))
        elements.append(wire(305 - 10, py, 305 - 5, py))
    else:
        elements.append(label(sig, 305 - 15, py, 180))
        elements.append(wire(305 - 15, py, 305 - 5, py))

# J_SERVO_PAN: Servo_Pan at (330, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x03", 330, 240, 0, "J_SERVO_PAN", "Servo_Pan"))
elements.append(vcc5v(330 - 10, 237.7, next_pwr()))
elements.append(wire(330 - 10, 237.7, 330 - 5, 237.7))
elements.append(gnd(330 - 10, 240.0, next_pwr()))
elements.append(wire(330 - 10, 240.0, 330 - 5, 240.0))
elements.append(label("SERVO_PAN", 330 - 15, 242.5, 180))
elements.append(wire(330 - 15, 242.5, 330 - 5, 242.5))

# J_SERVO_TILT: Servo_Tilt at (355, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x03", 355, 240, 0, "J_SERVO_TILT", "Servo_Tilt"))
elements.append(vcc5v(355 - 10, 237.7, next_pwr()))
elements.append(wire(355 - 10, 237.7, 355 - 5, 237.7))
elements.append(gnd(355 - 10, 240.0, next_pwr()))
elements.append(wire(355 - 10, 240.0, 355 - 5, 240.0))
elements.append(label("SERVO_TILT", 355 - 15, 242.5, 180))
elements.append(wire(355 - 15, 242.5, 355 - 5, 242.5))

# J_LASER: Laser_12V at (380, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x02", 380, 240, 0, "J_LASER", "Laser_12V"))
elements.append(vcc12v(380 - 10, 237.7, next_pwr()))
elements.append(wire(380 - 10, 237.7, 380 - 5, 237.7))
elements.append(gnd(380 - 10, 240.0, next_pwr()))
elements.append(wire(380 - 10, 240.0, 380 - 5, 240.0))

# J_LIDAR: RPLidar_UART at (398, 240)
elements.append(sym_inst("Connector_Generic:Conn_01x04", 398, 240, 0, "J_LIDAR", "RPLidar_UART"))
for idx, sig in enumerate(["VCC", "GND", "LIDAR_TX", "LIDAR_RX"]):
    py = 240 - 3.81 + idx * 2.54
    if sig == "VCC":
        elements.append(vcc5v(398 - 10, py, next_pwr()))
        elements.append(wire(398 - 10, py, 398 - 5, py))
    elif sig == "GND":
        elements.append(gnd(398 - 10, py, next_pwr()))
        elements.append(wire(398 - 10, py, 398 - 5, py))
    else:
        elements.append(label(sig, 398 - 15, py, 180))
        elements.append(wire(398 - 15, py, 398 - 5, py))

# ─────────────────────────────────────────────────────────────────────────────
# Assemble the schematic file
# ─────────────────────────────────────────────────────────────────────────────

elements_str = "\n".join(elements)

sheet_uuid = uid()
sch_uuid = uid()

schematic = f"""(kicad_sch (version 20230121) (generator "safe_rover_gen_v2")
  (uuid "{sch_uuid}")
  (paper "A3" landscape)

  (title_block
    (title "SAFE-ROVER Carrier Board")
    (rev "v2.0")
    (company "TEKNOFEST 2026 IKA")
    (comment 1 "Autonomous Ground Vehicle")
    (comment 2 "ESP32 WROOM-32 + ESP32-C3 + Jetson")
    (comment 3 "Generated: 2026-05-08")
  )

{lib_symbols_section}

{elements_str}

  (sheet_instances
    (path "/" (page "1"))
  )
)
"""

output_path = "/home/atom13/Projeler/KiCad_Design/carrier_board/carrier_board.kicad_sch"
with open(output_path, 'w', encoding='utf-8') as f:
    f.write(schematic)

size_kb = len(schematic.encode('utf-8')) / 1024
print(f"SUCCESS: Written {output_path}", file=sys.stderr)
print(f"File size: {size_kb:.1f} KB", file=sys.stderr)
print(f"Power symbol instances: {pwr_cnt - 1}", file=sys.stderr)
print(f"Total elements: {len(elements)}", file=sys.stderr)
