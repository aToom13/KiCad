#!/usr/bin/env python3
"""
SAFE-ROVER Carrier Board — KiCad Schematic Generator
Generates the complete carrier_board.kicad_sch using kicad_interface.py backend.
"""

import json, subprocess, time, sys, os

KICAD_SCRIPT = '/home/atom13/KiCAD-MCP-Server/python/kicad_interface.py'
PYTHON       = '/usr/bin/python3'
PROJECT_DIR  = os.path.dirname(os.path.abspath(__file__))
SCH_PATH     = os.path.join(PROJECT_DIR, 'carrier_board.kicad_sch')

ENV = {
    'PYTHONPATH': '/usr/lib/python3/dist-packages:/home/atom13/.local/lib/python3.12/site-packages',
    'PATH': '/usr/bin:/bin',
    'HOME': '/home/atom13',
}

# ─── KiCad session wrapper ────────────────────────────────────────────────────

class KiCad:
    def __init__(self):
        self.proc = subprocess.Popen(
            [PYTHON, KICAD_SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, env=ENV, bufsize=1
        )
        time.sleep(3)   # wait for Python + pcbnew initialisation

    def _send(self, command, params={}):
        msg = json.dumps({'command': command, 'params': params}) + '\n'
        self.proc.stdin.write(msg)
        self.proc.stdin.flush()
        raw = self.proc.stdout.readline()
        return json.loads(raw)

    def add(self, lib, sym, ref, val, x, y, fp=''):
        r = self._send('add_schematic_component', {
            'schematicPath': SCH_PATH,
            'component': {'type': sym, 'library': lib, 'reference': ref,
                          'value': val, 'footprint': fp, 'x': x, 'y': y}
        })
        ok = r.get('success', False)
        print(f"  {'[OK]' if ok else '[FAIL]'} {ref:12} ({lib}:{sym})" +
              ('' if ok else f" - {r.get('message','')}"))
        return ok

    def label(self, net, ref, pin):
        """Snap a net label onto a component pin by reference + pin number."""
        r = self._send('add_schematic_net_label', {
            'schematicPath': SCH_PATH,
            'netName': net,
            'componentRef': ref,
            'pinNumber': str(pin),
        })
        if not r.get('success', False):
            print(f"    WARNING: label '{net}' on {ref}/{pin}: {r.get('message','')}")
        return r.get('success', False)

    def label_xy(self, net, x, y, orient=0):
        """Place a net label at explicit coordinates."""
        r = self._send('add_schematic_net_label', {
            'schematicPath': SCH_PATH,
            'netName': net,
            'position': {'x': x, 'y': y},
            'orientation': orient,
        })
        if not r.get('success', False):
            print(f"    WARNING: label_xy '{net}' at ({x},{y}): {r.get('message','')}")
        return r.get('success', False)

    def wire(self, x1, y1, x2, y2):
        r = self._send('add_schematic_wire', {
            'schematicPath': SCH_PATH,
            'waypoints': [[x1, y1], [x2, y2]],
        })
        return r.get('success', False)

    def pins(self, ref):
        """Return {pin_number: [x, y]} for a placed component."""
        r = self._send('get_schematic_pin_locations', {
            'schematicPath': SCH_PATH,
            'componentRef': ref,
        })
        return r.get('pin_locations', r.get('pins', {}))

    def close(self):
        self.proc.stdin.close()
        self.proc.wait()


# ─── Main schematic generation ────────────────────────────────────────────────

def main():
    k = KiCad()

    # 1 ── Create project & blank schematic ────────────────────────────────────
    print("\n[1] Create project")
    k._send('create_project', {'path': PROJECT_DIR, 'name': 'carrier_board'})

    print("[2] Create schematic")
    r = k._send('create_schematic', {'name': 'carrier_board', 'path': PROJECT_DIR})
    print(f"    {r.get('file_path', r.get('message',''))}")

    # ── Layout constants (mm) ─────────────────────────────────────────────────
    # Page A3 = 420 × 297 mm  (origin top-left)
    #
    # ZONE A — Power block          x=10..100  y=10..55
    # ZONE B — Jetson 40-pin header x=10..30   y=65..175
    # ZONE C — ESP32 main           x=40..130  y=65..185
    # ZONE D — ESP32-C3 failsafe    x=140..220 y=65..155
    # ZONE E — Level shifter        x=230..310 y=65..120
    # ZONE F — Relay circuit        x=320..400 y=65..150
    # ZONE G — Motor connectors     x=10..200  y=200..280
    # ZONE H — Sensor connectors    x=210..410 y=200..280

    # ── ZONE A: Power ─────────────────────────────────────────────────────────
    print("\n[A] Power section")

    # 12V input connector
    k.add('Connector_Generic','Conn_01x02','J_12V','12V Input',  15, 20,
          'Connector_PinHeader_5.08mm:PinHeader_1x02_P5.08mm_Vertical')
    # 5V input connector
    k.add('Connector_Generic','Conn_01x02','J_5V', '5V Input',   15, 35,
          'Connector_PinHeader_5.08mm:PinHeader_1x02_P5.08mm_Vertical')

    # AMS1117-3.3  (5V → 3.3V, 1A)
    k.add('Regulator_Linear','AMS1117-3.3','U_3V3','AMS1117-3.3', 50, 27,
          'Package_TO_SOT_SMD:SOT-223-3_TabPin2')

    # Decoupling caps on 3.3V rail
    k.add('Device','C_Polarized','C1','10uF',   75, 22,
          'Capacitor_SMD:C_0805_2012Metric')
    k.add('Device','C_Polarized','C2','10uF',   75, 30,
          'Capacitor_SMD:C_0805_2012Metric')
    k.add('Device','C',          'C3','100nF',  85, 22,
          'Capacitor_SMD:C_0402_1005Metric')
    k.add('Device','C',          'C4','100nF',  85, 30,
          'Capacitor_SMD:C_0402_1005Metric')

    # Power LEDs
    k.add('Device','LED','LED_3V3','PWR_LED_3V3', 95, 22,
          'LED_SMD:LED_0805_2012Metric')
    k.add('Device','R',  'R_LED1', '330R',        90, 22,
          'Resistor_SMD:R_0402_1005Metric')
    k.add('Device','LED','LED_5V', 'PWR_LED_5V',  95, 35,
          'LED_SMD:LED_0805_2012Metric')
    k.add('Device','R',  'R_LED2', '330R',        90, 35,
          'Resistor_SMD:R_0402_1005Metric')

    # I2C pull-up resistors
    k.add('Device','R','R_SCL','4.7k',  60, 50,
          'Resistor_SMD:R_0402_1005Metric')
    k.add('Device','R','R_SDA','4.7k',  70, 50,
          'Resistor_SMD:R_0402_1005Metric')

    # ── ZONE B: Jetson Orin Nano 40-pin GPIO Header ───────────────────────────
    print("\n[B] Jetson Orin Nano 40-pin header")
    k.add('Connector_Generic','Conn_02x20_Odd_Even','J_JETSON',
          'Jetson_Orin_Nano_40pin', 20, 120,
          'Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Vertical')

    # ── ZONE C: ESP32 Main (Motor Controller) ─────────────────────────────────
    print("\n[C] ESP32 Main (motor controller)")
    k.add('RF_Module','ESP32-WROOM-32','U_ESP32_MAIN',
          'ESP32-WROOM-32', 80, 125,
          'RF_Module:ESP32-WROOM-32')

    # ── ZONE D: ESP32-C3 Failsafe ─────────────────────────────────────────────
    print("\n[D] ESP32-C3 Failsafe")
    k.add('RF_Module','ESP32-C3-WROOM-02','U_ESP32C3',
          'ESP32-C3-WROOM-02', 175, 115,
          'RF_Module:ESP32-C3-WROOM-02')

    # ── ZONE E: TXS0108EPW Level Shifter (3.3V ↔ 5V) ────────────────────────
    print("\n[E] TXS0108EPW Level Shifter")
    k.add('Logic_LevelTranslator','TXS0108EPW','U_LS1',
          'TXS0108EPW', 250, 90,
          'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm')

    # ── ZONE F: Failsafe Relay K5 Circuit ────────────────────────────────────
    print("\n[F] Failsafe Relay K5 circuit")
    # Relay — use DIP generic SPDT (SRD-12VDC-SL-C equivalent)
    k.add('Relay','DIPxx-1Cxx-51x','K5',
          'SRD-12VDC-SL-C', 345, 85,
          'Relay_THT:Relay_SPDT_SRD-12VDC-SL-C')
    # NPN transistor to drive relay coil
    k.add('Transistor_BJT','BC547','Q1',
          'BC547', 330, 108,
          'Package_TO_SOT_THT:TO-92_Inline')
    # Flyback diode
    k.add('Device','D','D1',
          '1N4007', 360, 80,
          'Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal')
    # Base resistor
    k.add('Device','R','R_K5',
          '1k', 318, 108,
          'Resistor_SMD:R_0402_1005Metric')
    # Relay output connector (to brake power path)
    k.add('Connector_Generic','Conn_01x03','J_RELAY_OUT',
          'Brake_Power', 380, 85,
          'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical')

    # ── ZONE G: Motor PWM Connectors ─────────────────────────────────────────
    print("\n[G] Motor PWM connectors (to BTS7960)")
    motor_y = 215
    for i in range(6):
        mx = 15 + i * 28
        k.add('Connector_Generic','Conn_01x03',f'J_M{i+1}',
              f'Motor_{i+1}_BTS7960', mx, motor_y,
              'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical')

    # ── ZONE H: Sensor & Peripheral Connectors ───────────────────────────────
    print("\n[H] Sensor and peripheral connectors")

    # BNO055 IMU (I2C, 3.3V)
    k.add('Connector_Generic','Conn_01x04','J_IMU',
          'BNO055_I2C', 215, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical')

    # LoRa 915 MHz (SPI, 3.3V)
    k.add('Connector_Generic','Conn_01x08','J_LORA',
          'LoRa_SPI', 245, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x08_P2.54mm_Vertical')

    # HC-SR04 Sonar × 2
    k.add('Connector_Generic','Conn_01x04','J_SONAR1',
          'HC-SR04_1', 280, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical')
    k.add('Connector_Generic','Conn_01x04','J_SONAR2',
          'HC-SR04_2', 295, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical')

    # Servos Pan-Tilt
    k.add('Connector_Generic','Conn_01x03','J_SERVO_PAN',
          'Servo_Pan_5V', 315, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical')
    k.add('Connector_Generic','Conn_01x03','J_SERVO_TILT',
          'Servo_Tilt_5V', 328, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical')

    # Laser 12V
    k.add('Connector_Generic','Conn_01x02','J_LASER',
          'Laser_12V', 348, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical')

    # RPLidar UART
    k.add('Connector_Generic','Conn_01x04','J_LIDAR',
          'RPLidar_UART', 365, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical')

    # UART debug header
    k.add('Connector_Generic','Conn_01x03','J_UART_DBG',
          'UART_Debug', 385, 215,
          'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical')

    # ── Net Labels via pin snapping ───────────────────────────────────────────
    print("\n[NET LABELS] Connecting signals via net labels")

    # ── Power rails ───────────────────────────────────────────────────────────
    # J_12V connector
    k.label('+12V',   'J_12V', 1)   # pin 1 = +12V
    k.label('GND',    'J_12V', 2)   # pin 2 = GND

    # J_5V connector
    k.label('+5V',    'J_5V',  1)
    k.label('GND',    'J_5V',  2)

    # U_3V3 (AMS1117-3.3): pin 1=GND, pin 2=VOUT(3V3), pin 3=VIN(5V)
    k.label('GND',   'U_3V3', 1)
    k.label('+3V3',  'U_3V3', 2)
    k.label('+5V',   'U_3V3', 3)

    # Decoupling caps
    k.label('+3V3', 'C1', 1);  k.label('GND', 'C1', 2)
    k.label('+3V3', 'C2', 1);  k.label('GND', 'C2', 2)
    k.label('+3V3', 'C3', 1);  k.label('GND', 'C3', 2)
    k.label('+3V3', 'C4', 1);  k.label('GND', 'C4', 2)

    # Power LEDs
    k.label('+3V3', 'R_LED1', 1);  k.label('LED_3V3_A', 'R_LED1', 2)
    k.label('LED_3V3_A', 'LED_3V3', 1);  k.label('GND', 'LED_3V3', 2)
    k.label('+5V',  'R_LED2', 1);  k.label('LED_5V_A', 'R_LED2', 2)
    k.label('LED_5V_A',  'LED_5V',  1);  k.label('GND', 'LED_5V',  2)

    # I2C pull-ups
    k.label('+3V3', 'R_SCL', 1);  k.label('I2C_SCL', 'R_SCL', 2)
    k.label('+3V3', 'R_SDA', 1);  k.label('I2C_SDA', 'R_SDA', 2)

    # ── Jetson 40-pin header net labels ───────────────────────────────────────
    # Raspberry Pi compatible pinout:
    #   Pin 1=3V3, 2=5V, 3=I2C_SDA(GPIO2), 5=I2C_SCL(GPIO3)
    #   Pin 6=GND, 8=UART_TX(GPIO14), 10=UART_RX(GPIO15)
    #   Pin 11=GPIO17(heartbeat), 14=GND, 25=GND, 34=GND, 39=GND
    jetson_nets = {
        1: '+3V3',     2: '+5V',
        3: 'I2C_SDA',  4: '+5V',
        5: 'I2C_SCL',  6: 'GND',
        7: 'NC',        8: 'JETSON_UART_TX',
        9: 'GND',      10: 'JETSON_UART_RX',
        11:'HEARTBEAT', 12:'NC',
        13:'NC',        14:'GND',
        15:'NC',        16:'NC',
        17:'+3V3',      18:'NC',
        19:'NC',        20:'GND',
        21:'NC',        22:'NC',
        23:'NC',        24:'NC',
        25:'GND',       26:'NC',
        27:'NC',        28:'NC',
        29:'NC',        30:'GND',
        31:'NC',        32:'NC',
        33:'NC',        34:'GND',
        35:'NC',        36:'NC',
        37:'NC',        38:'NC',
        39:'GND',       40:'NC',
    }
    for pin, net in jetson_nets.items():
        k.label(net, 'J_JETSON', pin)

    # ── ESP32 Main net labels ─────────────────────────────────────────────────
    # ESP32-WROOM-32 pin assignments:
    # Pin 1,15,38,39=GND, Pin 2=VDD(3.3V), Pin 3=EN
    # Motor PWM: IO14=M1, IO12=M2, IO13=M3, IO27=M4, IO26=M5, IO25=M6
    # UART to Jetson: IO16=RX (from Jetson), IO17=TX (to Jetson) via level shifter
    # HC-SR04: IO32=TRIG1, IO33=ECHO1, IO34=TRIG2, IO35=ECHO2
    # Servos: IO21=PAN, IO22=TILT
    # SPI LoRa: IO18=SCK, IO19=MISO, IO23=MOSI, IO5=CS, IO4=RST
    esp32_main_nets = {
        1:  'GND',           2:  '+3V3',
        3:  '+3V3',          # EN pulled high
        6:  'HC_TRIG2',      7:  'HC_ECHO2',
        8:  'PWM_M6',        9:  'PWM_M5',
        10: 'PWM_M4',        11: 'NC',
        12: 'NC',            13: 'PWM_M3',
        14: 'PWM_M2',        15: 'GND',
        16: 'PWM_M1',        23: 'NC',
        24: 'NC',            25: 'NC',
        26: 'ESP_RX_JETSON', # IO4 used as AltRX
        27: 'LORA_RST',      # IO16
        28: 'LORA_SCK',      # IO17
        29: 'LORA_CS',       # IO5
        30: 'LORA_SCK2',     # IO18
        31: 'LORA_MISO',     # IO19
        32: 'NC',
        33: 'SERVO_PAN',     # IO21
        34: 'ESP_UART_RX',   # RXD0/IO3 — debug UART
        35: 'ESP_UART_TX',   # TXD0/IO1
        36: 'SERVO_TILT',    # IO22
        37: 'LORA_MOSI',     # IO23
        38: 'GND',           39: 'GND',
    }
    for pin, net in esp32_main_nets.items():
        k.label(net, 'U_ESP32_MAIN', pin)

    # ── ESP32-C3 Failsafe net labels ──────────────────────────────────────────
    # Pin 3=3V3, Pins 1,2,11,14,36-53=GND, Pin 8=EN
    # IO6=LORA_SCK, IO7=LORA_MOSI, IO5=LORA_MISO, IO4=LORA_CS
    # IO3=HEARTBEAT_IN, IO0=RELAY_K5
    # IO1=ESP_C3_RX, IO2=ESP_C3_TX (UART debug)
    esp32c3_nets = {
        1:  'GND',           2:  'GND',
        3:  '+3V3',          4:  'NC',
        5:  'LORA_MISO_C3',  6:  'NC',
        7:  'NC',            8:  '+3V3',   # EN pulled high
        9:  'LORA_CS_C3',   10:  'NC',
        11: 'GND',           12: 'RELAY_K5_DRIVE',
        13: 'HEARTBEAT_IN',  14: 'GND',
        15: 'LORA_SCK_C3',  16: 'LORA_MOSI_C3',
        17: 'NC',            18: 'NC',
        19: 'NC',            20: 'NC',
        21: 'NC',            22: 'NC',
        23: 'NC',            24: 'NC',
        25: 'NC',            26: 'NC',
        27: 'NC',            28: 'NC',
        29: 'NC',            30: 'C3_UART_RX',
        31: 'C3_UART_TX',
    }
    for pin, net in esp32c3_nets.items():
        k.label(net, 'U_ESP32C3', pin)

    # ── Level Shifter TXS0108EPW ──────────────────────────────────────────────
    # VCCA=3.3V, VCCB=5V, OE=3.3V(always enabled), GND=GND
    # A-side (3.3V): JETSON_UART_TX, JETSON_UART_RX, HEARTBEAT, spare
    # B-side (5V):   UART_TX_5V, UART_RX_5V, HB_5V, spare
    # TXS0108EPW TSSOP-20 pins (per TI datasheet):
    # 1=A1, 2=GND, 3=A2, 4=A3, 5=VCCA, 6=A4, 7=A5, 8=A6, 9=A7, 10=A8
    # 11=OE, 12=B8, 13=B7, 14=B6, 15=B5, 16=VCCB, 17=B4, 18=B3, 19=B2, 20=B1
    ls_nets = {
        1: 'JETSON_UART_TX',  # A1 — 3.3V side
        2: 'GND',
        3: 'JETSON_UART_RX',  # A2
        4: 'HEARTBEAT',       # A3
        5: '+3V3',            # VCCA
        6: 'NC',              # A4 spare
        7: 'NC',              # A5 spare
        8: 'NC',              # A6 spare
        9: 'NC',              # A7 spare
        10:'NC',              # A8 spare
        11:'+3V3',            # OE — always enabled
        12:'NC',              # B8
        13:'NC',              # B7
        14:'NC',              # B6
        15:'NC',              # B5
        16:'+5V',             # VCCB
        17:'NC',              # B4
        18:'HEARTBEAT_5V',    # B3 — 5V HEARTBEAT to HC-SR04 trigger level
        19:'ESP_RX_5V',       # B2 — 5V UART RX to ESP32 (if needed)
        20:'ESP_TX_5V',       # B1 — 5V UART TX from ESP32
    }
    for pin, net in ls_nets.items():
        k.label(net, 'U_LS1', pin)

    # ── Relay K5 Circuit ──────────────────────────────────────────────────────
    # BC547 NPN: C=relay coil+, B=via R_K5 from ESP32C3, E=GND
    # BC547 pins in KiCad (Q_NPN_CBE): 1=C, 2=B, 3=E
    k.label('K5_COIL_HI',    'Q1', 1)   # Collector
    k.label('RELAY_K5_DRIVE','Q1', 2)   # Base
    k.label('GND',            'Q1', 3)   # Emitter

    # R_K5: 1kΩ base resistor
    k.label('RELAY_K5_DRIVE', 'R_K5', 1)
    k.label('K5_BASE',         'R_K5', 2)

    # D1 flyback: anode=K5_COIL_HI, cathode=+12V
    k.label('K5_COIL_HI',  'D1', 1)   # anode
    k.label('+12V',         'D1', 2)   # cathode

    # K5 relay DIPxx-1Cxx-51x pins: 5=COIL-, 6=COIL+, 1=NO, 2=COM, 3=NC
    k.label('GND',         'K5', 5)    # Coil -
    k.label('K5_COIL_HI', 'K5', 6)    # Coil +
    k.label('BRAKE_EN',   'K5', 1)    # NO — becomes live when relay activates (failsafe OFF)
    k.label('+12V',        'K5', 2)    # COM — 12V supply to brake
    k.label('BRAKE_EN_NC','K5', 3)    # NC — 12V to brake when relay NOT activated = default braked

    # Relay output connector: 1=NC(BRAKE), 2=COM(12V), 3=GND
    k.label('BRAKE_EN_NC', 'J_RELAY_OUT', 1)  # Brake power (NC = braked by default)
    k.label('+12V',         'J_RELAY_OUT', 2)  # 12V reference
    k.label('GND',          'J_RELAY_OUT', 3)

    # ── Motor PWM connector net labels ────────────────────────────────────────
    motor_pwm_nets = ['PWM_M1','PWM_M2','PWM_M3','PWM_M4','PWM_M5','PWM_M6']
    for i in range(6):
        ref = f'J_M{i+1}'
        k.label(motor_pwm_nets[i], ref, 1)  # pin 1 = PWM signal
        k.label('+5V',             ref, 2)  # pin 2 = 5V for BTS7960 VCC (if needed)
        k.label('GND',             ref, 3)  # pin 3 = GND

    # ── Sensor connector net labels ───────────────────────────────────────────
    # J_IMU: 1=SCL, 2=SDA, 3=3V3, 4=GND
    k.label('I2C_SCL', 'J_IMU', 1)
    k.label('I2C_SDA', 'J_IMU', 2)
    k.label('+3V3',    'J_IMU', 3)
    k.label('GND',     'J_IMU', 4)

    # J_LORA: 1=SCK, 2=MOSI, 3=MISO, 4=CS, 5=RST, 6=IRQ, 7=3V3, 8=GND
    lora_nets = ['LORA_SCK_C3','LORA_MOSI_C3','LORA_MISO_C3',
                 'LORA_CS_C3','LORA_RST_C3','LORA_IRQ_C3','+3V3','GND']
    for i, net in enumerate(lora_nets):
        k.label(net, 'J_LORA', i+1)

    # J_SONAR1: 1=TRIG, 2=ECHO, 3=5V, 4=GND
    k.label('HC_TRIG1', 'J_SONAR1', 1)
    k.label('HC_ECHO1', 'J_SONAR1', 2)
    k.label('+5V',      'J_SONAR1', 3)
    k.label('GND',      'J_SONAR1', 4)

    # J_SONAR2: 1=TRIG, 2=ECHO, 3=5V, 4=GND
    k.label('HC_TRIG2', 'J_SONAR2', 1)
    k.label('HC_ECHO2', 'J_SONAR2', 2)
    k.label('+5V',      'J_SONAR2', 3)
    k.label('GND',      'J_SONAR2', 4)

    # J_SERVO_PAN: 1=PWM, 2=5V, 3=GND
    k.label('SERVO_PAN',  'J_SERVO_PAN',  1)
    k.label('+5V',        'J_SERVO_PAN',  2)
    k.label('GND',        'J_SERVO_PAN',  3)

    # J_SERVO_TILT: 1=PWM, 2=5V, 3=GND
    k.label('SERVO_TILT', 'J_SERVO_TILT', 1)
    k.label('+5V',        'J_SERVO_TILT', 2)
    k.label('GND',        'J_SERVO_TILT', 3)

    # J_LASER: 1=12V, 2=GND
    k.label('+12V', 'J_LASER', 1)
    k.label('GND',  'J_LASER', 2)

    # J_LIDAR: 1=TX(lidar), 2=RX(lidar), 3=5V, 4=GND
    k.label('LIDAR_TX', 'J_LIDAR', 1)
    k.label('LIDAR_RX', 'J_LIDAR', 2)
    k.label('+5V',      'J_LIDAR', 3)
    k.label('GND',      'J_LIDAR', 4)

    # J_UART_DBG: 1=TX, 2=RX, 3=GND
    k.label('ESP_UART_TX', 'J_UART_DBG', 1)
    k.label('ESP_UART_RX', 'J_UART_DBG', 2)
    k.label('GND',         'J_UART_DBG', 3)

    # ── Done ─────────────────────────────────────────────────────────────────
    print("\n[DONE] Schematic generation complete.")
    print(f"  File: {SCH_PATH}")
    print("  Open in KiCad to review layout and annotate components.")

    k.close()


if __name__ == '__main__':
    main()
