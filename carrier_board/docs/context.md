# SAFE-ROVER Carrier Board — Çalışma Bağlamı (Context)

> Bu dosya, KiCad şematik üretim oturumunun anlık durumunu kayıt altına alır.
> Yeni bir oturumda devam ederken buradan başla.

**Tarih**: 2026-05-09
**Proje**: TEKNOFEST 2026 IKA — SAFE-ROVER
**Çalışma dizini**: `/home/atom13/Projeler/KiCad_Design/carrier_board/`

---

## 1. Amaç

SAFE-ROVER otonom rover'ı için **carrier board** PCB'sinin KiCad şematik dosyasını üretmek.
Yarış/automotive seviye, çok katmanlı donanımsal failsafe içeren bir tasarım.

**Ana mimari** (BTS7960 H-Bridge):
- 6S Li-ion batarya (XT90, 18-25.2V) → 22V/12V/5V/3.3V güç hatları
- 6× BTS7960 H-Bridge motor sürücü (43A, 12kHz PWM, harici modül)
- 3 katmanlı failsafe: K1 röle (güç) + 74HCT245 OE# (buffer) + BTS7960 DRV_EN (sürücü)
- ESP32-WROOM-32E ana kontrolcü, ESP32-C3-WROOM-02U watchdog
- Jetson Orin Nano (40-pin header) — yüksek seviye işlem
- TXS0108EPW (3.3V↔5V level shifter, I2C/UART için)

**Plan dokümanı**: `docs/proje.md` (v4 plan, 21+ kritik mühendislik revizyonu içeriyor)

---

## 2. Şu Ana Kadar Yapılanlar

### 2.1 Versiyon Geçmişi

| Versiyon | Dosya | Durum | Açıklama |
|---|---|---|---|
| v3 | `gen_sch_v3.py` + `carrier_board_v3_backup.kicad_sch` | [OK] Calisiyor (eski mimari) | 3-pin motor connector, AMS1117, 30A polyfuse — eski PWM dağıtım |
| v4 | `gen_sch_v4.py` (1137 satır, tek sayfa) | [UYARI] Yukleniyor ama daginik | BTS7960 mimarisi tek sayfada, layout iç içe, pinler örtüşüyor |
| v5 | `gen_sch_v5.py` + `sheets/*.kicad_sch` | [OK] Calisiyor (komponent-only) | Hiyerarşik 6 sayfa, sadece bileşen yerleşimi, **wire YOK** |
| v6 | `gen_sch_v6.py` + `sheets/*.kicad_sch` | [UYARI] Yukleniyor, ERC 200 hata | Hiyerarşik 6 sayfa, otomatik pin label'lama denemesi |

### 2.2 Kritik Kod Düzeltmeleri (Yapıldı)

1. **`extract_sym()` string-aware**: Property string içinde `(`, `)` karakterleri varsa paren sayımı bozulmasın
2. **`resolve()` parent_meta extraction**: `(pin_names\n(offset 0)\n(hide yes)\n)` gibi multi-line bloklar tek satır değil, tam blok olarak alınmalı (yoksa +1 unclosed paren)
3. **Grid snap**: Tüm koordinatlar 1.27mm grid'e snap'leniyor (`sg()` helper)
4. **Pin parser (v6)**: Lib symbol'lerden pin pozisyonları string-aware paren tracking ile çıkarılıyor; `extends` durumunda parent body'sine de bakılıyor
5. **Y-flip empirik kuralı**: KiCad lib (Y-up) → sch (Y-down) çevirisinde Y NEGATE ediliyor
   - `world_x = origin_x + lib_x`
   - `world_y = origin_y - lib_y`
6. **Newline escape**: Multi-line text string'lerinde `\n` literal olarak escape edilmeli (`_esc()` helper). Yoksa KiCad parse edemiyor.
7. **Sembol isim düzeltmeleri**: Stock kütüphanedeki gerçek isimler:
   - `ESP32-WROOM-32E` (mevcut), `ESP32-WROOM-32` YOK
   - `ESP32-C3-WROOM-02U`, `ESP32-C3-WROOM-02` YOK
   - `DIPxx-1Cxx-51x` (sondaki x kritik)
   - `Si7415DN` YOK → `Q_PMOS_GSD` (jenerik) value field "Si7415DN" ile
   - `+22V` power sembolü YOK → `+24V` proxy + `+22V_RAIL` net label
   - `CD74HC4067M` (M suffix), `CD74HC4067` YOK

### 2.3 Yedekler

```
backups/v5_components_only/
├── gen_sch_v5.py
├── carrier_board.kicad_sch
└── sheets/
    ├── failsafe.kicad_sch
    ├── interface.kicad_sch
    ├── mcu.kicad_sch
    ├── motors.kicad_sch
    ├── power.kicad_sch
    └── sense.kicad_sch
```

`carrier_board_v3_backup.kicad_sch` — orijinal v3 yedeği (kart kökünde).

---

## 3. Şu Andaki Durum (v6)

### 3.1 Hiyerarşik Yapı

```
carrier_board.kicad_sch (top, A3)
├── Power      → sheets/power.kicad_sch     (A2, battery + 3-stage buck)
├── Failsafe   → sheets/failsafe.kicad_sch  (A2, ESP32-C3 + AO3400 + relay + inv)
├── MCU        → sheets/mcu.kicad_sch       (A2, ESP32-WROOM + Jetson + level shifter)
├── Motors     → sheets/motors.kicad_sch    (A2, 74HCT245 + 6 motor conn + pull-down + TVS)
├── Sense      → sheets/sense.kicad_sch     (A2, 12 RC LP filter + CD74HC4067 mux)
└── Interface  → sheets/interface.kicad_sch (A2, UART + I2C + brake out + LEDs)
```

Top sheet: 3×2 grid'de 6 sheet sembolü.

### 3.2 v6 Bağlantı Modeli

**No wires policy**: Wire ÇİZMİYORUZ. Bunun yerine:
- **Power pinleri**: `pwrsym('power:GND' / '+5V' / vb.)` doğrudan pin koordinatına yerleştirilir
- **Sinyal pinleri**: `netlabel('NET_NAME')` doğrudan pin koordinatına yerleştirilir
- Aynı isimli netlabel'lar = aynı net (KiCad otomatik)
- Power sembolleri global (KiCad'de power sembolleri network-wide otomatik birleşir)
- Sayfalar arası bağlantı: Power için global power semboller, control için aynı isimli netlabel'lar (sheet pin/hierarchical_label kullanmıyoruz şu an)

### 3.3 ERC Durumu (v6)

**528 → 200 hata** (pin parser düzeltmesi sonrası)

| Kategori | Adet | Açıklama |
|---|---|---|
| `pin_not_connected` | 81 | ESP32/Jetson/74HC245/MUX kullanılmayan pinleri |
| `isolated_pin_label` | 74 | Tek pine bağlı net label'lar (henüz karşı taraf bağlanmamış) |
| `label_dangling` | 20 | Power sembolü Reference text'i pin'le çakışmıyor (görsel issue?) |
| `power_pin_not_driven` | 9 | Power input pin'i power output göremiyor |
| `no_connect_connected` | 7 | (no_connect) eklenmiş ama bağlantı var |
| `pin_not_driven` | 4 | Input pin sürülmüyor |
| `multiple_net_names` | 2 | İki farklı isim aynı net'e atanmış |
| `lib_symbol_mismatch` | 2 | 74HC245 stok format farkı (uyarı) |
| `ground_pin_not_ground` | 1 | GND pin'e yanlış güç sembolü |

### 3.4 Üretilen Dosya Boyutları

| Dosya | KB |
|---|---|
| carrier_board.kicad_sch (top) | 16 |
| sheets/power.kicad_sch | 178 |
| sheets/failsafe.kicad_sch | 171 |
| sheets/mcu.kicad_sch | 173 |
| sheets/motors.kicad_sch | 184 |
| sheets/sense.kicad_sch | 174 |
| sheets/interface.kicad_sch | 168 |

### 3.5 SVG Önizlemeler

`/tmp/v6_verify.svg/` altında:
- carrier_board.svg (432 KB) — top sheet
- carrier_board-Power.svg (1059 KB) ← en büyük render
- carrier_board-Motors.svg (1711 KB)
- carrier_board-MCU.svg (1298 KB)
- carrier_board-Sense.svg (940 KB)
- carrier_board-Failsafe.svg (945 KB)
- carrier_board-Interface.svg (509 KB)

---

## 4. Bilinen Sorunlar (Çözülmesi Gereken)

### 4.1 KRİTİK: Power Sembolü Pin-Coincidence Tanınmıyor

ERC, GND/+5V/+3V3 power sembollerinin pin'i ile component pin'i AYNI koordinatta olduğu halde "label dangling" + "pin_not_connected" hatası veriyor.

**Örnek**: SW_BOOT_U2 pin 2 ve GND sembolü ikisi de (54.61, 160.02)'de. Ama ERC bağlantıyı görmüyor.

**Olası çözümler**:
- Her power sembolünden component pin'ine kısa (1.27mm) wire ekle
- Veya: pin pozisyonu hesabını yeniden doğrula (KiCad'in beklediği coord neresi?)
- Veya: `kicad-cli sch erc` raporundaki tam pin coord'larını referans al, oraya yerleştir

### 4.2 LED Pin Numaralandırma Hatası

`Device:LED` pin 1 = K (cathode), pin 2 = A (anode).
v6'da `D_PWR_*` LED'lerinde tersine yerleştirdim (pin 2'ye power, pin 1'e cathode atadım).

**Düzeltilmesi gereken**: `sheet_interface()` içindeki LED bölümü.

### 4.3 ESP32-WROOM-32E Pin Map Belirsizliği

39-pin sembol; pin numaralarını GPIO numaralarıyla eşleştirmek için lib sembolünden pin name'leri okumadım. Kodda tahminle yazdım — gerçek datasheet'e göre kontrol edilmeli:
- IO34 = ADC1_CH6 (ISENSE_OUT için)
- IO5/IO4 = I2C SDA/SCL
- IO1/IO3 = TXD0/RXD0 (UART debug)
- vb.

### 4.4 Jetson Orin Nano 40-Pin Header

`Conn_02x20_Odd_Even` jenerik sembol; gerçek Jetson pinout'una göre power/data pinleri kontrol edilmeli (Pin 1=3V3, 2=5V, 4=5V, 6=GND, vb.)

### 4.5 Layout Estetiği

Bileşenler grid'de yerleşik ama yer yer optimum değil:
- Section box'lar bazı bileşenleri kapsamayabilir (yer kaplama hesabı kabaca)
- Sigorta, TVS, kondansatör'leri daha yakın gruplamak görsel iyileştirir
- Power sembolleri çoğu zaman pin'in HEMEN yanında — bu çakışma yaratabilir

---

## 5. Mimari Kararlar (Onaylanmış)

| Karar | Detay |
|---|---|
| Buck topology | 22V→12V: Hazır modül; 12V→5V: TPS62160 discrete; 5V→3.3V: TPS62160 discrete |
| Reverse polarity | Si7415DN P-MOSFET (Q_PMOS_GSD lib) ideal-diode |
| Ana sigorta | 80A ANL (polyfuse yerine cam/blade fuse) |
| TVS | SMAJ28A (24V battery için) |
| Battery konnektör | XT90 (80A continuous) |
| Failsafe relay drive | AO3400A (BC547 yerine logic-level MOSFET) |
| OE# inverter | 74AHC1G14 (SC70-5, single inverter) |
| Buffer | 2× 74HC245 (74HCT245 mantıklı, value field "74HCT245") |
| Current sense | 12-channel via CD74HC4067 (16ch mux), RC LP filter (100Ω+100nF=15.9kHz) |
| Motor connector | 7-pin (5V/GND/RPWM/LPWM/DRV_EN/R_IS/L_IS) |
| Pull-down | 18× 10k (her motor için 3 pin: RPWM, LPWM, DRV_EN) |
| Motor TVS | 12× PESD5V0 (RPWM ve LPWM hatlarına) |
| Watchdog | ESP32-C3 → ESP32-WROOM EN reset (50ms heartbeat, 150ms timeout) |
| Şematik mimarisi | Hiyerarşik 6 sayfa (Power, Failsafe, MCU, Motors, Sense, Interface) |
| Sayfa boyutu | A2 (594×420mm) - rahat çalışma alanı |
| Grid | 1.27mm (KiCad standardı) |
| Power propagation | Global power sembolleri (kullanıcı sayfalar arası otomatik) |
| Signal propagation | Net label'lar (aynı isim = aynı net) |

---

## 6. Net Adlandırma Konvansiyonu

### Power Rails (global power sembolü)
- `+24V` — KiCad'de +22V yok, +24V proxy, label `+22V_RAIL` ile aynı net
- `+12V` — buck modül çıkışı
- `+5V` — TPS62160 #1 çıkışı (FB1 ferrite öncesi: `+5V_BUCK_OUT`, sonrası `+5V_LOGIC`)
- `+3V3` — TPS62160 #2 çıkışı (`+3V3_OUT` label)
- `GND`

### Control Signals (net label, sheet'ler arası)
- `FAILSAFE_LATCH` — ESP32-C3 → AO3400, OE# inverter, BTS7960 DRV_EN
- `OE_BUF` — inverter çıkışı, 74HC245 OE#
- `WD_RESET_U2` — C3'ten ana ESP32 EN'e watchdog reset
- `HEARTBEAT_LED`, `FAULT_LED`
- `UART_C3_RX`, `UART_C3_TX` — C3 ↔ WROOM dahili UART
- `UART_TX_3V3`, `UART_RX_3V3` — harici debug UART
- `I2C_SDA_3V3`, `I2C_SCL_3V3`
- `BRAKE_NC`, `BRAKE_COM`, `BRAKE_NO` — K1 röle kontaklarından J11'e

### Motor PWM (12 sinyal)
- `M{1-6}_RPWM_3V3`, `M{1-6}_LPWM_3V3` — ESP32 → 74HC245 A side
- `M{1-6}_RPWM_5V`, `M{1-6}_LPWM_5V` — 74HC245 B side → motor connector

### Motor Driver Enable (6 sinyal)
- `M{1-6}_DRV_EN` — ESP32 → 74HC245 A side
- `M{1-6}_DRV_EN_5V` — 74HC245 B side → motor connector

### Current Sense (24 sinyal: 12 raw + 12 filtered)
- `M{1-6}_R_IS_RAW`, `M{1-6}_L_IS_RAW` — motor connector → RC filter input
- `M{1-6}_R_IS_F`, `M{1-6}_L_IS_F` — RC filter output → CD74HC4067 input

### Mux
- `MUX_S0`, `MUX_S1`, `MUX_S2`, `MUX_S3` — ESP32 → CD74HC4067 select
- `ISENSE_OUT` — CD74HC4067 Z (common) → ESP32 ADC

---

## 7. Bileşen Referansları

| Ref | Tip | Sayfa | Notlar |
|---|---|---|---|
| J_BAT | XT90 (Conn_01x02) | Power | Batarya girişi |
| Q_REV | Q_PMOS_GSD | Power | Si7415DN, ters polarite |
| R_GATE_REV | R 10k | Power | Gate pull-up to source |
| D_ZEN_REV | D_Zener 12V | Power | 1N4742A, Vgs clamp |
| F_MAIN | Fuse | Power | 80A ANL |
| D_TVS_BAT | D_TVS | Power | SMAJ28A |
| C_BAT_BULK | C_Polarized | Power | 470µF/35V |
| J_BUCK22_12 | Conn_01x04 | Power | 22V→12V buck modül header |
| U_BUCK5 | TPS62160DGK | Power | 12V→5V switching |
| L_BUCK5 | L 2.2µH | Power | |
| C_BUCK5_IN/OUT | C 10/22µF | Power | |
| R_FB5_1/2 | R 180k/100k | Power | Feedback divider |
| FB1 | FerriteBead 600Ω | Power | 5V logic island'a |
| C_FB_OUT_a/b | C 10µF/100nF | Power | Logic 5V decoupling |
| U_LDO | TPS62160DGK | Power | 5V→3.3V switching |
| L_LDO | L 2.2µH | Power | |
| R_FB3_1/2 | R 220k/100k | Power | 3.3V feedback |
| **U2** | **ESP32-WROOM-32E** | MCU | Ana motor controller |
| **U4** | **ESP32-C3-WROOM-02U** | Failsafe | Watchdog MCU |
| U3 | TXS0108EPW | MCU | Level shifter (3.3V↔5V) |
| J1 | Conn_02x20_Odd_Even | MCU | Jetson Orin Nano 40-pin header |
| Q1 | AO3400A | Failsafe | Röle drive MOSFET |
| R_GATE_PD | R 100k | Failsafe | Q1 gate pull-down |
| R_FE_PD | R 10k | Failsafe | FAILSAFE_LATCH pull-down |
| K1 | DIPxx-1Cxx-51x | Failsafe | Failsafe relay (5V coil) |
| D1 | D 1N4007 | Failsafe | Flyback |
| U_INV | 74AHC1G14 | Failsafe | OE# inverter |
| U_BUF1 | 74HC245 | Motors | M1-M4 PWM buffer |
| U_BUF2 | 74HC245 | Motors | M5-M6 PWM + DRV_EN buffer |
| J3-J8 | Conn_01x07 | Motors | 6× motor connector (7-pin) |
| R_PD_M{1-6}_{R,L,E} | R 10k | Motors | 18× pull-down |
| D_TVS_M{1-6}_{R,L} | D_TVS | Motors | 12× motor TVS (PESD5V0) |
| R_FILT_M{1-6}_{R,L} | R 100Ω | Sense | 12× series filter |
| C_FILT_M{1-6}_{R,L} | C 100nF | Sense | 12× LP cap |
| U_MUX | CD74HC4067M | Sense | 16-ch analog mux |
| C_MUX | C 100nF | Sense | Decoupling |
| J9 | Conn_01x03 | Interface | UART debug |
| J10 | Conn_01x04 | Interface | I2C sensors |
| J11 | Conn_01x03 | Interface | Brake out |
| R_SDA, R_SCL | R 4.7k | Interface | I2C pull-ups |
| D_PWR_22V/12V/5V/3V3 | LED | Interface | 4× rail göstergesi |
| D_HEARTBEAT, D_FAULT | LED | Failsafe | Watchdog status |
| J_PROG_U2, J_PROG_U4 | Conn_01x06 | MCU/Failsafe | Programlama header'ları |
| SW_RESET_U{2,4}, SW_BOOT_U{2,4} | SW_Push | MCU/Failsafe | Reset/boot butonları |

---

## 8. Yapılacaklar (TODO)

### 8.1 Acil (v6 ERC=0 yapmak için)

1. **Power sembolü pin coincidence düzelt**: Her power sembolünden kısa wire (1.27mm) çek pin'e. Veya alternatif yaklaşım dene.
2. **LED pin numaralandırma düzelt**: `sheet_interface()` LED bölümünde pin 1=K (GND yönünde), pin 2=A (rail power yönünde) olacak.
3. **`pin_not_connected` 81 hata**: Kullanılmayan ESP32/Jetson/MUX/74HC245 pinlerine `(no_connect)` ekle (bilinçli olarak bağlanmayanlar için).
4. **`isolated_pin_label` 74 hata**: Yarım kalan netler — diğer ucu da bağla veya net'i kaldır.
5. **`multiple_net_names` 2 hata**: Coğrafi olarak çakışan label'ları düzelt.
6. **`ground_pin_not_ground` 1 hata**: GND yerine farklı sembol konmuş bir pin var, düzelt.

### 8.2 Orta Vadeli (Tasarım kalitesi)

7. **ESP32 GPIO pin map doğrula**: Plan'daki tabloyla lib pin numaralarını eşleştir.
8. **Jetson 40-pin header pinout doğrula**: Stock Jetson pinout'a göre power/data pinleri.
9. **Layout iyileştirmesi**:
   - Section kutuları bileşenleri tam kapsasın
   - Decoupling cap'leri IC'lere daha yakın
   - Sigorta + bulk cap aynı yatay hatta hizalı
   - Power sembolleri pin'lerle çakışmayacak şekilde offset
10. **Title block güncelle**: Final rev numarası, tarih, designer.
11. **Ek notlar**: Her sayfada PCB layout gereksinimleri (star ground, motor current isolation).

### 8.3 Uzun Vadeli (PCB fazına geçmeden)

12. **ERC clean** olana kadar iteratif düzelt
13. **Footprint atamaları**: Her bileşene PCB footprint ata (Package_TO_SOT_SMD, Connector_Molex, vb.)
14. **Net classes**: Power, Signal, High-Current ayrı net class'larına atanmalı (PCB layout için)
15. **Annotation**: Otomatik referans atama (R1, R2, ... yerine R_PD_M1_R gibi anlamlı isimler korunsun)
16. **BOM export**: Final bileşen listesi için
17. **PCB layout**: 4-layer board, star grounding, motor power separation

---

## 9. Önemli Komutlar

```bash
# v6 üret + doğrula + ERC
cd /home/atom13/Projeler/KiCad_Design/carrier_board
python3 gen_sch_v6.py

# Manuel ERC
kicad-cli sch erc --output /tmp/erc.txt carrier_board.kicad_sch
grep -oE '^\[[a-z_]+\]' /tmp/erc.txt | sort | uniq -c | sort -rn

# Manuel SVG export
kicad-cli sch export svg --output /tmp/svg/ carrier_board.kicad_sch

# v5 yedeği geri yükle
cp -r backups/v5_components_only/* .
cp backups/v5_components_only/sheets/* sheets/

# Lib symbol pin pozisyonu kontrol
python3 -c "
import sys; sys.path.insert(0, '.')
from gen_sch_v6 import parse_pin_positions
print(parse_pin_positions('Device:LED'))
"
```

---

## 10. Ortam Bilgileri

- **OS**: Linux 6.14.0-37-generic (Ubuntu/Mint)
- **KiCad**: v10 (S-expression format version 20260306)
- **Generator string**: "eeschema"
- **KiCad lib path**: `/usr/share/kicad/symbols/`
- **Python**: 3 (subprocess, re, uuid, math, os)
- **Plan dosyası**: `docs/proje.md`
- **MCP**: KiCAD-MCP-Server `~/KiCAD-MCP-Server` (varsa)

---

## 11. Sonraki Oturum İçin Hızlı Başlangıç

1. Bu dosyayı oku (`context.md`)
2. `gen_sch_v6.py` durumunu kontrol et (load OK mu?)
3. ERC raporunu çıkar: `python3 gen_sch_v6.py` → `/tmp/v6_erc.txt`
4. **İLK ÖNCELIK**: Bölüm 8.1'deki 6 kalemi sırayla hallet
5. ERC'yi 0'a indirdikten sonra Bölüm 8.2'ye geç
6. KiCad GUI'de aç ve görsel doğrulama yap: `kicad carrier_board.kicad_sch`

**Kritik uyarı**: Power sembolü pin-coincidence sorunu çözülmeden ERC=0 mümkün değil. Bu sorunun çözümü ya kısa wire eklemek ya da KiCad'in GERÇEK pin pozisyon hesabını anlamak (lib_y → world_y çevriminde tek bir empirik kuralın yetmiyor olabileceği durumlar var).

---

*Bu dosya manuel olarak güncellenmelidir — script tarafından otomatik üretilmiyor.*
