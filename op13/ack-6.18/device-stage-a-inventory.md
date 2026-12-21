# Aşama A — Salt-okunur cihaz envanteri komutları ve kanıt şablonu

Bu dosya `device-test-runbook.md` Aşama A içindir. **Şimdi çalıştırılmadı;
cihaza dokunulmadı.** Buradaki cihaz komutları yalnız okuma yapar; yine de
cihaz testi ve mod değiştirme (bootloader/fastbootd) ayrı açık onay ister.
Bu dosya yazma izni değildir.

**Salt-okunur sınır:** `fastboot flash`, `erase`, `format`, `resize-*`,
`create-*`, `delete-*`, `set_active`, `flashing unlock/lock`, `wipe-super`,
`-w`, `fastboot fetch` (15.4 GB `super.img` yedeği ayrı iş; en az 16 GiB
boş alan gerekir), `insmod`, `rmmod`,
`device-module-check.sh --load`, `adb root`, `adb remount` ve cihazda dosya
yazan komutlar bu aşamada yasaktır. `super.img` yedeği runbook §2.1'de ayrı
onayla alınır.

## 0. Host hazırlığı (cihazsız)

Çalışma kökünde:

```bash
export PATH="$PATH:/c/platform-tools"   # adb/fastboot PATH'te değilse
py -3 -B kernel/op13/ack-6.18/host-precheck.py
```

`host-precheck.py` `PASS` vermeden cihaz adımlarına başlama. Kanıt dosyası
yolunu aşağıdaki şablona yaz. Ham çıktıları saklamak için host'ta bir klasör
aç (cihazda dosya yazmaz):

```bash
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "stage-a-evidence/$STAMP"
```

## 1. Android / ADB salt-okunur envanteri

Telefon Android'de açık ve USB hata ayıklama yetkili olmalı. `adb devices -l`
çıktısında cihaz `device` durumunda değilse (`unauthorized`, `offline`, boş)
dur; yetkiyi değiştirmek için cihaz ayarına müdahale etme.

```bash
adb devices -l
```

Kimlik, build ve kernel:

```bash
adb shell 'uname -a; uname -r'
adb shell 'getprop ro.product.manufacturer; getprop ro.product.model; getprop ro.product.device; getprop ro.product.name'
adb shell 'getprop ro.build.fingerprint; getprop ro.build.version.release; getprop ro.build.version.incremental; getprop ro.build.display.id'
adb shell 'getprop ro.lineage.version; getprop ro.lineage.build.version; getprop ro.lineage.device'
adb shell 'cat /proc/cmdline'
adb shell 'cat /proc/bootconfig 2>/dev/null' | head -n 80
```

Boot/AVB durumu, donanım ve olası proje/varyant özellikleri:

```bash
for p in \
  ro.boot.slot_suffix ro.boot.verifiedbootstate ro.boot.flash.locked \
  ro.boot.vbmeta.device_state ro.boot.veritymode ro.boot.hardware \
  ro.boot.project_name ro.boot.prjname ro.boot.prjversion ro.boot.prj_version \
  ro.boot.hwversion ro.boot.hw_version ro.boot.hw_sku ro.boot.sku \
  ro.boot.product.hardware.sku ro.boot.build_variant \
  ro.hardware ro.board.platform ro.boot.bootloader ro.boot.baseband; do
  printf '%-38s= ' "$p"
  adb shell getprop "$p"
done
adb shell "getprop | grep -Ei 'prj|project|hw.?id|hw.?ver|sku|variant' | grep -Eiv 'serial|imei|meid|mac|bluetooth|wifi'"
```

Cihaz ağacı (model, compatible, proje kimliği, donanım aşaması):

```bash
adb exec-out 'cat /proc/device-tree/model' > "stage-a-evidence/$STAMP/device-tree-model.bin"
tr '\000' '\n' < "stage-a-evidence/$STAMP/device-tree-model.bin"; echo
adb exec-out 'cat /proc/device-tree/compatible' | tr '\000' '\n'
for f in oplus,project-id oplus,hw-id qcom,board-id qcom,msm-id; do
  out="stage-a-evidence/$STAMP/dt-$f.bin"
  echo "== $f"
  # Önce cihazda varlığını kontrol et; hata metnini DT verisi sanma.
  if [ "$(adb shell "test -r /proc/device-tree/$f && printf YES" 2>/dev/null | tr -d '\r')" != "YES" ]; then
    rm -f "$out"
    echo "(yok/okunamadı)"
    continue
  fi
  adb exec-out "cat /proc/device-tree/$f" > "$out" 2>/dev/null
  if [ -s "$out" ] && ! LC_ALL=C grep -aq '^cat:' "$out"; then
    od -An -tx1 "$out"
  else
    rm -f "$out"
    echo "(okunamadı)"
  fi
done
```

Beklenen baytlar (`od -tx1`, DT büyük-endian):

- `oplus,project-id`: `23821` → `00 00 5d 0d`; `23893/23894/23895` →
  `00 00 5d 55` / `00 00 5d 56` / `00 00 5d 57`.
- `model`: T0 overlay'i `...,dodge T0`; standart overlay `...,dodge`.
- `oplus,hw-id`: T0 overlay'i `EVB1 EVB2 EVB3 T0` = 32-bit hücreler
  `8 9 10 16` (`00 00 00 08 ... 00 00 00 10`); standart overlay
  `T1 EVT1 EVT2 DVT1 DVT2 PVT1` = `17 24 25 32 33 40`
  (`00 00 00 11 ... 00 00 00 28`). Üretim cihazı genelde `PVT1` (40)
  içerir; T0 göstergesi `T0` (16) veya modeldeki `dodge T0` olur.

Varyantı bu çıktı ve `ro.boot.prj*`/`hw*` değerleriyle eşleştir. Değer bu
kümelerin dışında kalırsa veya `model`/`oplus,hw-id` okunamazsa T0/standart
`belirsiz` işaretlenir ve yazma yapılmaz.

Pil, depolama ve modül durumu:

```bash
adb shell 'dumpsys battery' | grep -E 'level:|status:|powered:|health:'
adb shell 'df -h /data'
adb shell 'wc -l /proc/modules'
adb exec-out 'cat /proc/modules' > "stage-a-evidence/$STAMP/proc-modules.txt"
sha256sum "stage-a-evidence/$STAMP/proc-modules.txt"
adb shell 'grep -E "^(msm_drm|oplus_bsp_tp_notify|oplus_bsp_fpga_notify|oplus_trackpoint_report|oplus_ftm_mode|boot_mode|buildvariant|cdt_integrity|oplusboot|oplus_charger_present|oplus_bsp_boot_projectinfo|oplus_bsp_fpga_monitor) " /proc/modules || true'   # 12 modül: service-modules.py EXPECTED
```

Root ve komut yeterliliği (Stage C için gerekli; root yoksa zorlama, kaydet):

```bash
adb shell 'su -c "id"' 2>&1
adb shell 'su -c "command -v sha256sum; command -v modinfo; command -v strings; command -v insmod; command -v rmmod; command -v lpdump; command -v dmesg; command -v blockdev"' 2>&1
```

Root varsa salt-okunur blok/partition ve `lpdump` envanteri:

```bash
adb shell 'su -c "ls -l /dev/block/by-name"' 2>&1
adb shell 'su -c "cat /proc/partitions"' 2>&1
adb shell 'su -c "blockdev --getsize64 /dev/block/by-name/super"' 2>&1
adb exec-out 'su -c lpdump' > "stage-a-evidence/$STAMP/lpdump.txt" 2> "stage-a-evidence/$STAMP/lpdump.err" || true
wc -l "stage-a-evidence/$STAMP/lpdump.txt"
adb shell 'su -c "dmesg" | grep -Ei "avb|dm-verity|verity|module verification|fail|error" | tail -n 80' 2>&1 || true
```

`lpdump.txt` içinden grup adı (`oneplus_dynamic_partitions` veya slot ekli
`oneplus_dynamic_partitions_<slot>`), her mantıksal partition'ın boyutu ve
serbest alanı oku; `lpdump` yoksa/root yoksa `YOK` işaretle. `su -c lpdump`
hata verirse zorlama; `lpdump.err` dosyasını sakla.

## 2. Bootloader fastboot envanteri (mod geçişi ayrı onaylıdır)

Aşağıdaki komutlar **hiçbir partition'a yazmaz**; yalnız `getvar` okur.
Bootloader'a geçiş cihazı yeniden başlatır ve ayrı açık onay ister.

```bash
adb -d reboot bootloader
# veya cihaz kapalıyken: Volume Up + Volume Down + Power
fastboot devices
```

```bash
for v in product current-slot slot-count is-userspace unlocked secure \
  max-download-size super-partition-name \
  has-slot:boot has-slot:init_boot has-slot:vendor_boot has-slot:dtbo \
  has-slot:recovery has-slot:vbmeta has-slot:vbmeta_system \
  has-slot:vbmeta_vendor has-slot:userdata has-slot:super \
  partition-size:super partition-size:boot partition-size:init_boot \
  partition-size:vendor_boot partition-size:dtbo partition-size:recovery \
  partition-size:vbmeta partition-size:vbmeta_system partition-size:vbmeta_vendor \
  partition-size:userdata; do
  echo "== $v"
  fastboot getvar "$v" 2>&1
done
```

Beklenen temel değerler: `is-userspace: no`, `unlocked: yes`,
`current-slot: a` veya `b`, `partition-size:super: 15354134528` (hex
`0x3932D8000`; ondalığa çevir). Değer uyuşmazsa dur; `fastboot flashing
unlock` veya `set_active` çalıştırma.

## 3. fastbootd mantıksal partition envanteri (mod geçişi ayrı onaylıdır)

```bash
fastboot reboot fastboot
fastboot getvar is-userspace        # beklenen: yes
fastboot getvar current-slot        # SLOT: a veya b; kaydet
fastboot getvar slot-count
fastboot getvar super-partition-name
```

Slot değerini otomatik al (`SLOT` boş veya a/b dışıysa dur):

```bash
SLOT=$(fastboot getvar current-slot 2>&1 | tr -d '\r' | sed -n 's/^current-slot: *//p')
echo "SLOT=$SLOT (a veya b olmalı)"
```

Mantıksal partition adlarını ve boyutlarını, eklsiz ve slot ekli adlar için
birlikte oku:

```bash
for p in odm product system system_dlkm system_ext vendor vendor_dlkm; do
  echo "== $p"
  fastboot getvar "has-slot:$p" 2>&1
  fastboot getvar "is-logical:$p" 2>&1
  fastboot getvar "partition-size:$p" 2>&1
  echo "== ${p}_${SLOT}"
  fastboot getvar "is-logical:${p}_${SLOT}" 2>&1
  fastboot getvar "partition-size:${p}_${SLOT}" 2>&1
done
```

`vbmeta_system` / `vbmeta_vendor` türünü de kaydet (slot ekli adları dahil):

```bash
for p in vbmeta_system vbmeta_vendor; do
  echo "== $p"
  fastboot getvar "has-slot:$p" 2>&1
  fastboot getvar "is-logical:$p" 2>&1
  fastboot getvar "partition-size:$p" 2>&1
  echo "== ${p}_${SLOT}"
  fastboot getvar "is-logical:${p}_${SLOT}" 2>&1
  fastboot getvar "partition-size:${p}_${SLOT}" 2>&1
done
```

`SLOT` boş veya `a`/`b` dışıysa dur. `is-logical` yanıtı `yes` olan ve
stok boyutu veren adı seç: eklsiz ad `yes` ise `SYS=system_dlkm`,
`VEN=vendor_dlkm`; yalnız slot ekli ad `yes` ise `SYS=system_dlkm_${SLOT}`,
`VEN=vendor_dlkm_${SLOT}`. İkisi de `yes` ise slot ekli adı kaydet. Eklsiz
ad `FAILED` verirse bunu hata sayma; slot ekli adı kullan. Seçilen adları
şablona yaz. `partition-size` değeri beklenen stok değerinden farklıysa dur;
resize veya flaş yapma.

Envanter sonunda normal sisteme dön (mod geçişi; yazma değildir):

```bash
fastboot reboot
adb wait-for-device
adb shell 'getprop sys.boot_completed'
```

## 4. Beklenen referans değerler

| Alan | Beklenen |
|---|---|
| Model | `CPH2649`, `CPH2653`, `CPH2655`, `PJZ110` (resmi LineageOS listesi) |
| Cihaz / codename | `dodge`; OTA `pre-device=OP5D0DL1,OP5D55L1` |
| Çalışan kernel | `6.6.164-4k-g2d6daf0b0524` |
| Build | LineageOS `24.0-20261215` (Android 16 tabanı) |
| Slot | `a` veya `b`; slot değiştirilmez |
| Bootloader | `unlocked: yes`; kilitliyse dur, unlock yapma |
| `super` | `15354134528` bayt (fiziksel; Stage A ölçümü) |
| `boot`, `vendor_boot` | `100663296` bayt |
| `init_boot` | `8388608` bayt |
| `dtbo` | `25165824` bayt |
| `recovery` | `104857600` bayt |
| `vbmeta` | `65536` bayt kapasite (imaj `12288` bayt) |
| `vbmeta_system` / `vbmeta_vendor` | `65536` / `65536` bayt kapasite (imajlar `8192` / `4096` bayt) |
| `userdata` | `491767689216` bayt (512 GB; Stage A ölçümü) |
| `odm` | `2500194304` bayt |
| `product` | `2563067904` bayt |
| `system` | `1090596864` bayt |
| `system_dlkm` | `7561216` bayt (stok; hedef test imajı `16777216`) |
| `system_ext` | `635969536` bayt |
| `vendor` | `359313408` bayt |
| `vendor_dlkm` | `60719104` bayt |
| Dinamik grup | `oneplus_dynamic_partitions`; stok toplam `7217422336`, stok boş `6107881472`, resize sonrası boş `6098665472` |
| Proje kimliği | `23821` → `00 00 5d 0d`; `23893/23894/23895` → `00 00 5d 55/56/57` |
| T0 / standart | T0: model `...,dodge T0`, `oplus,hw-id` 8/9/10/16; standart: model `...,dodge`, `oplus,hw-id` 17/24/25/32/33/40 |

## 5. Karar kapıları

**Devam (envanter tamam):** host ön kontrolü `PASS`; ADB `device`; model
listede; cihaz `dodge`; `uname -r` beklenen; build 24.0-20261215; slot
kaydedildi; bootloader `unlocked: yes`; fiziksel boyutlar ve stok mantıksal
boyutlar tabloyla eşleşti; `SYS`/`VEN` adları seçildi; proje kimliği
belirlendi; pil yeterli; Stage C için root/komut durumu kaydedildi. Bu kapı
**A-envanter** kapısıdır; runbook §4 Aşama A çıkış kapısı için ayrıca §2.1
ham `super` yedeği tamamlanmalıdır. **Yazma için ayrı açık onay şarttır.**

**Dur ve cihaza yazma:**

- Model listede değil veya cihaz `dodge` değil.
- Kernel `6.6.164-4k-g2d6daf0b0524` değil veya build farklı.
- `unlocked: yes` değil (kilidi açma; veri silinir).
- `super` veya herhangi bir fiziksel/mantıksal partition boyutu beklenenden
  farklı; `system_dlkm` `7561216` değil; `vendor_dlkm` `60719104` değil.
- `is-logical` ile `SYS`/`VEN` adı belirlenemiyor veya iki ad birden
  çelişiyor.
- Proje kimliği `23821` / `23893` ailesinden biri değil; T0/standart
  kanıtlanamıyorsa `belirsiz` işaretle ve yazma yapma.
- `lpdump` serbest alanı `6098665472` bayttan az (veya `lpdump`/root yok;
  resize öncesi bu okuma zorunlu).
- Stage C için `su`, `sha256sum` ve `modinfo`/`strings` yoksa Stage C
  bloke; Stage B kararı ayrı verilir.
- Beklenmeyen AVB/dm-verity hatası veya komut hatası: dur, çıktıyı kaydet.

Aynı başarısız komutu tekrar deneme. Cihazın root/bootloader ayarlarını
değiştirme; eksik bilgiyi şablonu `YOK` / `HATA` / `BELİRSİZ` işaretleyerek
kaydet.

## 6. Doldurulacak kanıt şablonu

Aşağıdaki bloğu kopyalayıp `stage-a-evidence/<STAMP>/stage-a-evidence.txt`
olarak doldur; ham çıktı dosyalarını aynı klasöre koy.

~~~~text
AŞAMA A — SALT-OKUNUR CİHAZ ENVANTERİ KANITI
================================================
Tarih/saat (UTC): ....................
Uygulayan: ....................
Onay referansı (cihaz erişimi/mod geçişi): ....................
Çalışma kökü: ....................
Host ön kontrol kanıtı: host-precheck-evidence/.................... (SONUÇ: PASS / FAIL)
Kanıt klasörü: stage-a-evidence/<STAMP>/

A1. KİMLİK VE YAZILIM
---------------------
ADB durumu (device/unauthorized/offline): ....................
Üretici: ....................
Model (ro.product.model): ....................        [ ] Resmi listede (CPH2649/CPH2653/CPH2655/PJZ110)
Cihaz adı (ro.product.device/name): ....................
Build fingerprint: ....................
Android sürümü: ....................   Build ID/incremental: ....................
LineageOS sürümü: ....................   Build tarihi: ....................
Çalışan kernel (uname -r): ....................       [ ] 6.6.164-4k-g2d6daf0b0524
Android 16 tabanı: ....................
Slot (ro.boot.slot_suffix): ....................
verifiedbootstate: ....................   flash.locked: ....................
vbmeta.device_state: ....................   veritymode: ....................
Bootloader sürümü: ....................   Baseband: ....................
Pil seviyesi/şarj durumu: ....................        [ ] Yeterli
/data boş alan: ....................

A2. VARYANT VE CİHAZ AĞACI
---------------------------
/proc/device-tree/model: ....................
compatible (satırlar): ....................
oplus,project-id (ham bayt): ....................
oplus,hw-id (ham bayt): ....................
qcom,board-id (ham bayt): ....................
qcom,msm-id (ham bayt): ....................
ro.boot prj/project/hw/sku değerleri: ....................
Proje seçimi: [ ] 23821   [ ] 23893 ailesi (23893/23894/23895)   [ ] Belirsiz
T0/standart seçimi: [ ] T0 (modelde dodge T0 / hw-id 16)   [ ] Standart (modelde dodge / hw-id 40 vb.)   [ ] Belirsiz
Kanıt notu (hangi çıktı hangi seçimi destekliyor): ....................

A3. ROOT VE KOMUT YETERLİLİĞİ (STAGE C İÇİN)
---------------------------------------------
su -c id çıktısı: ....................                [ ] Root var   [ ] Root yok
sha256sum: [ ] var [ ] yok        modinfo: [ ] var [ ] yok        strings: [ ] var [ ] yok
insmod: [ ] var [ ] yok           rmmod: [ ] var [ ] yok
lpdump: [ ] var [ ] yok           dmesg: [ ] var [ ] yok          blockdev: [ ] var [ ] yok
/proc/modules satır sayısı: ....................
/proc/modules dosyası + SHA256: ....................
Servis/msm_drm modüllerinden yüklü olanlar (varsa): ....................
lpdump dosyası: ....................                  [ ] Okundu [ ] Yok/Hata
dmesg AVB/dm-verity/modül hata özeti: ....................
Daha önce stage C yüklemesi yapılmış mı? [ ] Hayır [ ] Evet: ....................

A4. BOOTLOADER FASTBOOT (SALT-OKUNUR getvar)
--------------------------------------------
fastboot devices: ....................
product: ....................            is-userspace: ....................
current-slot: ....................       slot-count: ....................
unlocked: ....................           secure: ....................
max-download-size: ....................
super-partition-name: ....................
partition-size:super: .................... (beklenen 15354134528)

A5. PARTİSYON TABLOSU
---------------------
Her satır: gözlenen ad / is-logical / gözlenen boyut / beklenen boyut / eşleşme
super: .................... / - / .................... / 15354134528 / [ ]
boot: .................... / .................... / .................... / 100663296 / [ ]
init_boot: .................... / .................... / .................... / 8388608 / [ ]
vendor_boot: .................... / .................... / .................... / 100663296 / [ ]
dtbo: .................... / .................... / .................... / 25165824 / [ ]
recovery: .................... / .................... / .................... / 104857600 / [ ]
vbmeta: .................... / .................... / .................... / 65536 / [ ] (kapasite; imaj 12288)
vbmeta_system: .................... / .................... / .................... / 65536 / [ ] (kapasite; imaj 8192)
vbmeta_vendor: .................... / .................... / .................... / 65536 / [ ] (kapasite; imaj 4096)
userdata: .................... / .................... / .................... / 491767689216 / [ ]
odm: .................... / .................... / .................... / 2500194304 / [ ]
product: .................... / .................... / .................... / 2563067904 / [ ]
system: .................... / .................... / .................... / 1090596864 / [ ]
system_dlkm: .................... / .................... / .................... / 7561216 / [ ]
system_ext: .................... / .................... / .................... / 635969536 / [ ]
vendor: .................... / .................... / .................... / 359313408 / [ ]
vendor_dlkm: .................... / .................... / .................... / 60719104 / [ ]

A6. SEÇİLEN MANTIKSAL ADLAR (fastbootd)
----------------------------------------
SLOT: ....................
SYS (system_dlkm veya system_dlkm_<SLOT>): ....................   [ ] is-logical yes
VEN (vendor_dlkm veya vendor_dlkm_<SLOT>): ....................   [ ] is-logical yes
Grup adı: .................... (beklenen oneplus_dynamic_partitions veya oneplus_dynamic_partitions_<slot>)
lpdump toplam/serbest: .................... / .................... (beklenen stok boş 6107881472)
Resize sonrası kalan boş (hesaplanan; envanterde ölçülmez): .................... (beklenen 6098665472)
is-userspace (fastbootd): .................... (beklenen yes)
Normal sisteme dönüş: [ ] fastboot reboot sonrası boot_completed=1

A7. KARAR
---------
[ ] HAZIR — A-envanter tamam, salt-okunur kapılar geçti; yazma izni DEĞİL
[ ] BLOKE — neden: ....................
[ ] BELİRSİZ — neden: ....................
Aşama A tam kapısı (runbook §2.1 super yedeği dahil): [ ] Tamam [ ] Bekliyor
Uygulayan imza/tarih: ....................
Gözden geçiren/onay: ....................

Ham çıktı dosyaları:
[ ] host-precheck-*.txt  [ ] device-tree-model.bin  [ ] proc-modules.txt
[ ] lpdump.txt  [ ] lpdump.err  [ ] diğer: ....................
~~~~
