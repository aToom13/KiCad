SAFE-ROVER Projesi — Donanım ve Sistem Mimarisi Bağlam Dosyası

1. Proje Özeti ve Amacı

Bu doküman, TEKNOFEST 2026 İnsansız Kara Aracı (İKA) yarışması için tasarlanan "SAFE-ROVER" isimli otonom aracın güncel donanım mimarisini, tasarım felsefesini ve alınan mühendislik kararlarını (trade-off'ları) içerir. Bu projeye kod, şematik (KiCad) veya sistem tasarımı uygulanırken kesinlikle bu mimari bağlama ve kısıtlara sadık kalınmalıdır.

Temel Tasarım Felsefesi (Core Philosophy):

İzolasyon: 22.2V yüksek akım çeken (120A peak) motor hatları ile hassas 3.3V/5V mantık (logic) hatları hem elektriksel (optokuplör/röle) hem de fiziksel olarak birbirinden izole edilmiştir.

Donanımsal Güvenilirlik: Otonomi yazılımı (ROS2) çökse bile aracın fiziksel olarak güvenli bir duruma (Failsafe) geçmesi için tamamen donanımsal ve bağımsız bir alt sistem kurgulanmıştır.

Dağıtık Mimari (Distributed Control): Kablo karmaşasını ve elektromanyetik paraziti (EMI) önlemek için ana beyin ile motor sürücüleri arasında alt seviye denetleyiciler (ESP32) kullanılmıştır.

2. Sistem Modülleri (5 Katmanlı Mimari)

Sistem soldan sağa (Güç -> Mantık -> Eylem) akacak şekilde 5 ana modüle ayrılmıştır.

MODÜL 1: Güç Yönetimi (Power Management)

Batarya Mimarisi: 4 adet 6S (22.2V) 6000mAh RC/Drone Li-Po bataryanın paralel bağlanmasıyla elde edilen 24Ah modüler paket. (Neden: Maliyet optimizasyonu, hücre arızasında yedeklilik ve şaside ağırlık merkezi (CG) dağıtımı için tercih edildi. Pahalı 100A drone pilleri veya zorlu 21700 punta paketlemesi reddedildi).

BMS: Daly 100A BMS. Pillerin paralel harness ile birleştiği noktada dengeleme (balance) ve genel koruma yapar.

Güvenlik Akışı: Batarya -> 80A/100A ANL/MIDI Sigorta -> Mantar Başlı NC E-Stop Butonu -> Yüksek Akım DC Kontaktör. (Kontaktör, yüksek akımı kesen ana kas gücüdür, E-stop butonundan geçen ince bobin sinyali ile tetiklenir).

MODÜL 2: Kontrol, Otonomi ve Algılama (Logic & Carrier Board)

Ana Beyin: NVIDIA Jetson Orin Nano. ROS2, SLAM, YOLOv8 tabanlı nesne tespiti, Path Planning ve genel karar alma süreçlerini yürütür.

Güç Dağıtımı: Kontaktörden sonra gelen hattan beslenen 12V ve 5V Buck Converter'lar ile mantık devresi beslenir.

Alt Seviye Kontrolcü: ESP32 Dev Module. Jetson'dan UART üzerinden yüksek seviye hareket komutlarını alır, motor sürücülerine (PWM) çevirir. Taret sistemini ve farları yönetir. (Neden: Jetson'ın GPIO pinlerini korumak ve gerçek zamanlı (RTOS) PWM donanımından faydalanmak).

Failsafe Kontrolcüsü (Kritik): ESP32-C3. Sistemdeki tek görevi güvenliği izlemektir. Jetson'dan gelen "Heartbeat" (Yaşam Sinyali) kesilirse veya LoRa'dan acil durdurma komutu gelirse Failsafe Rölesi'ni (K5) donanımsal olarak tetikler.

Sensör Seti: RPLidar A1M8 (Haritalama), Intel RealSense D435i (Derinlik), BNO055 IMU (Oryantasyon), HC-SR04 (Kısa mesafe çarpışma önleyici).

MODÜL 3: Tahrik Sistemi (Mobility & Actuators)

Güç Dağıtımı: Kontaktörden gelen 22.2V ana güç, Yüksek Akım Barası (Busbar) üzerinden sürücülere dağıtılır.

Motor Sürücüler: 6x BTS7960 (43A H-Bridge).

Motorlar: 6x DC Redüktörlü Yürüyüş Motoru (Diferansiyel sürüş).

Fren Sistemi: 6x Normalde Kapalı (NC) Elektromanyetik Fren. Aracın en kritik failsafe bileşenidir. Varsayılan hali "Kilitli"dir. Açmak için 12V güç gerekir.

MODÜL 4: Görev Yükü (Payload / Kule)

Bileşenler: 2 Eksenli Pan-Tilt Servo mekanizması, 12V Lazer İşaretleyici (Hedefleme) ve yüksek FPS nişan kamerası.

Tasarım Notu: Jetson'ın 3.3V mantık seviyesinden dolayı, 5V/6V PWM isteyen servolar doğrudan Jetson'a bağlanmaz. ESP32 üzerinden veya Logic Level Shifter ile sürülür.

MODÜL 5: Haberleşme (Communication)

Bileşenler: LoRa 915 MHz Modülü (SPI).

İkili Görev: Yer istasyonuna telemetri verisi (konum, pil, hız) gönderir. Aynı zamanda uzaktan Acil Durdurma (Remote E-Stop) sinyallerini ESP32-C3 failsafe modülüne iletir.

3. Donanımsal Failsafe Mantığı (5 Katmanlı Güvenlik)

Otonomide veya sürücülerde hata olduğunda aracın %45 eğimde güvenli bir şekilde asılı kalması (kilitlenmesi) zorunludur. İşleyiş sırası:

Tetikleyici 1 (Mekanik): Kasa üzerindeki E-Stop Butonuna basılır.

Tetikleyici 2 (Yazılımsal/İletişimsel): Jetson çöker, Heartbeat durur veya LoRa'dan E-Stop komutu gelir -> ESP32-C3 durumu algılar ve Failsafe Rölesini (K5) tetikler.

Güç Kesintisi: Kontaktör veya Röle açılarak BTS7960'ların EN (Enable) pinlerini LOW (0V) seviyesine çeker. Motorların elektriği kesilir.

Mekanik Kilitlenme: Aynı anda, NC Elektromanyetik Frenlerin bobin enerjisi kesilir. Yay kuvveti devreye girer ve 6 motor şaftını saniyenin onda biri sürede mekanik olarak kilitler.

4. Yaklaşan Görevler ve Bilinmesi Gereken Tasarım Kısıtları

Tasarım ve geliştirme süreçlerinde aşağıdaki hususlara dikkat edilmelidir:

KiCad Tasarımı: Bir sonraki aşama "Carrier Board" (Jetson, ESP32, ESP32-C3 ve Regülatörlerin bulunacağı PCB) tasarımıdır. Şematik çizerken I2C, SPI ve UART hatlarının doğru pull-up dirençleriyle ve level-shifter'larla (3.3V <-> 5V) tasarlandığından emin ol.

Ağırlık Merkezi: Bataryaların 4 ayrı modül olması, şasinin ağırlık merkezini ayarlamak için yapılmıştır. Yeni donanım eklerken fiziksel yerleşimini göz önünde bulundur.

BMS Güvenliği: Motor stall olduğunda anlık 100-120A çekilecektir. Akım sınırlandırma işlemlerinin BTS7960 IS (Current Sense) pini üzerinden ESP32 yazılımıyla yapılması planlanmaktadır. Donanıma BMS kesintisi yaratacak ek yük bindirme.
