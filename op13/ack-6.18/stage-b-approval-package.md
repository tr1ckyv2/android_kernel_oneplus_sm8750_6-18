# Aşama B — Cihaz yazma öncesi onay, komut, kanıt ve geri dönüş paketi

**Durum:** 2026-12-21T00:21Z'de açık onayla uygulandı: `super` yedeği
doğrulandı ve yalnız `boot`, `vendor_boot`, `dtbo` yazıldı; cihaz yeniden
başlatıldı. Kanıtlar `stage-b-evidence/20261221T001741Z/` altında; açılış
kanıtı bekleniyor. Cihaz testi ve her mod geçişi yine ayrı açık onay ister.
Bu dosya tek başına yazma izni değildir.

**Amaç:** 6.18 ilk açılışı için yalnız `boot`, `vendor_boot` ve `dtbo`
partition'larını yazmak, açılışı kanıtlamak ve sorunda stok 6.6 imajlarına
dönmek.

**Kapsam dışı:** `init_boot`, ana `vbmeta`, `vbmeta_system`,
`vbmeta_vendor`, `recovery`, `system_dlkm`, `vendor_dlkm`, `system`, `vendor`,
`product`, `system_ext`, `odm`, `super` ve `userdata` yazılmaz. Aşama C
modül yüklemesi ve Aşama D DLKM/resize işlemleri bu pakette yoktur.

İlgili kaynaklar: `device-test-runbook.md` §2.1, §3.0, §3.1, §3.5, §3.6,
§4, §5; `device-test-plan.md` "Güvenli test sırası".

## 1. Değişmeyecek baseline

Bu cihazda AVB stok baseline kabul edildi (2026-12-20):

- Ana `vbmeta_a`: ilk 12288 bayt SHA256
  `590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28`;
  `flags=3` (stok LineageOS). Ana `vbmeta` yazılmaz.
- `vbmeta_system_a`: ilk 8192 bayt SHA256
  `566c13d7263172943a916ea95494c7d23d1f2566e3864764718998b1ba18c795`.
- `vbmeta_vendor_a`: ilk 4096 bayt SHA256
  `6e9b857c4051461f363293424815983f1b2adc50de4f80eb3e8024e34b615f87`.
- Test imajları (`boot`, `vendor_boot`, `dtbo`) `flags=0`, aynı testkey
  (`SHA1 2597c218aae470a130f61162feaae70afd97f011`) ve geçerli AVB
  footer/imza taşır. Ana `vbmeta` ve `init_boot` bu aşamada yazılmaz.
- Bootloader `unlocked: yes`, `verifiedbootstate=orange`; `vbmeta.digest` ve
  `veritymode` boş. Stok baseline `dmesg` satırları kabul edilir:
  `[libfs_avb] Invalid hash size:`, `Failed to verify vbmeta digest`,
  `VerificationDisabled`, `AVB HASHTREE disabled`. Bunların dışındaki yeni
  AVB/dm-verity hatası veya mount hatası başarısızlıktır.

Fiziksel baseline (Stage A): `super` `15354134528` bayt, `boot` /
`vendor_boot` `100663296` bayt, `dtbo` `25165824` bayt, `vbmeta*` kapasitesi
`65536` bayt. Slot `a`; slot değiştirilmez.

## 2. Yazma öncesi zorunlu kapılar

Aşağıdakilerin tamamı sağlanmadan Adım 4'teki yazma komutları çalıştırılmaz.
Bu kontrol listesi yazma öncesi kapıların şablonudur; 2026-12-21 uygulamasında
kapılar geçti (bkz. üst durum ve kanıt klasörü).

- [ ] **Açık onay:** Bölüm 3'teki onay formu dolduruldu ve imzalandı.
- [ ] **Host ön kontrolü:** `host-precheck.py` `SONUÇ: PASS` verdi; kanıt
      dosyası yolu: `................................`
- [ ] **Host boş alanı:** Yedek diski en az 16 GiB boş; `super.img` için
      `15354134528` bayt yer ayrıldı.
- [ ] **Ham `super` yedeği:** Bu cihazda **hiçbir yazma yapılmadan önce**
      alındı. Boyut `15354134528` bayt; cihaz içi SHA256 ile yerel SHA256
      aynı; cihaz dışı kopya yolu: `................................`
      Yedek yoksa veya hash uyuşmuyorsa Adım 4'e geçme.
- [ ] **Dönüş seti ve ROM:** `verify-rollback-set.py --rom-zip` `OK`;
      stok `boot`, `vendor_boot`, `dtbo` hash'leri Bölüm 4'teki tabloyla
      aynı; 6.6 ROM ZIP SHA256 doğrulandı.
- [ ] **Test paketi:** `boot.img`, `vendor_boot.img`, `dtbo.img` boyut/SHA256
      ve AVB doğrulaması host'ta geçti; `flags=0`.
- [ ] **AVB baseline:** `vbmeta_a`, `vbmeta_system_a`, `vbmeta_vendor_a`
      hash'leri ve `flags=3` değişmedi (salt-okunur kontrol).
- [ ] **Cihaz durumu:** `is-userspace: no`, `unlocked: yes`,
      `current-slot: a`, `slot-count: 2`; cihaz modeli `PJZ110`
      (veya resmi listede), çalışan 6.6 kernel
      `6.6.164-4k-g2d6daf0b0524`.
- [ ] **Pil/USB:** Pil yeterli (Stage A: %81), güvenilir USB veri kablosu,
      ekran açık; kişisel veri yedeklendi.
- [ ] **Kapsam:** Yalnız `boot`, `vendor_boot`, `dtbo` yazılacak; diğer
      partition'lara dokunulmayacak.

## 3. Açık onay formu

Bu form doldurulup açıkça onaylanmadan hiçbir yazma komutu çalıştırılmaz.
Geri dönüş için stok `boot`/`vendor_boot`/`dtbo` yazımı aynı onayla
yetkilendirilebilir; kullanıcı verisini silen tam ROM geri yükleme (runbook
§3.7) **ayrı onay** ister.

```text
AŞAMA B YAZMA ONAYI
Tarih/saat (UTC): ....................
Onaylayan (ad): ....................
Cihaz seri (fastboot devices): ....................

[ ] Aşama B kapsamındaki test yazımına açık onay veriyorum:
    yalnız boot + vendor_boot + dtbo (test paketi a8624a1e5).
[ ] super.img yedeğinin salt-okunur alınmasına ayrı onay veriyorum
    (yazma değildir; Android root veya recovery root kabuğu).
[ ] Sorun halinde stok 6.6 boot + vendor_boot + dtbo geri yazımına
    izin veriyorum (veri silinmez).
[ ] Tam 6.6 ROM geri yüklemesi (userdata silinir) için ayrı onay
    gerektiğini biliyorum; bu formda tam ROM onayı YOKTUR.

İmza / onay metni: ....................

ONAY YOKSA VEYA KUTULAR İŞARETLENMEDİYSE HİÇBİR KOMUT ÇALIŞTIRMA.
```

## 4. Referans boyut ve hash'ler

Host'ta doğrulanacak imajlar:

| Paket | İmaj | Boyut (bayt) | SHA256 |
|---|---|---:|---|
| test (`a8624a1e5`) | `boot.img` | 100663296 | `7113ac6a3ac18832fa5091a5c5096707fc7287521be62731e982fdef4fd35e26` |
| test (`a8624a1e5`) | `vendor_boot.img` | 100663296 | `bc172716baebc9febc349c263d4c548e8704ab52ef9663e70b5dc2b9e07ee12b` |
| test (`a8624a1e5`) | `dtbo.img` | 25165824 | `cb31b50eb0f1a654f9d131cb70c1f37ff760551e6c95811fedb4b9410935ad00` |
| rollback (stok 6.6) | `boot.img` | 100663296 | `dd1d588397240bf26aabaac480f7caee859de03d62591d8dd5f9549efe8b6234` |
| rollback (stok 6.6) | `vendor_boot.img` | 100663296 | `38bd6ca81be3a0e78fc72abad241c62a8243974e9c62161ece21084f85b6b84d` |
| rollback (stok 6.6) | `dtbo.img` | 25165824 | `b8cb59e1fe24336efa2eff9c20dfe86daef9da13f1fbc85f609ae793a070fb8d` |

Beklenen kernel sürümleri:

- Stage B açılışı: `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`
- Stok 6.6 dönüş: `6.6.164-4k-g2d6daf0b0524`

## 5. Tam komut sırası

Aşağıdaki komutlar proje kökünden Git Bash'te çalıştırılır. `py -3 -B`
kullan; `__pycache__` oluşturma. `BACKUP_DIR` için kendi diskini yaz; en az
16 GiB boş olmalı. Blokları aynı shell oturumunda sırayla çalıştır ki `E` ve
`BACKUP_DIR` değişkenleri korunsun. **Adım 1–3 yazma değildir; Adım 4
yazmadır ve yalnız onaydan sonra çalışır.**

### Adım 0 — Host kanıtı ve doğrulama (cihazsız)

```bash
set -o pipefail
export PATH="$PATH:/c/platform-tools"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
E="stage-b-evidence/$STAMP"
mkdir -p "$E"

# Yedek yolu örneği; kendi boş diskini kullan (en az 16 GiB):
export BACKUP_DIR="D:/phone-backup"
mkdir -p "$BACKUP_DIR"

py -3 -B kernel/op13/ack-6.18/host-precheck.py \
  --backup-dir "$BACKUP_DIR" \
  --evidence "$E/00-host-precheck.txt" \
  || { echo "STOP: host-precheck FAIL"; exit 1; }
grep -q '^SONUÇ: PASS' "$E/00-host-precheck.txt" \
  || { echo "STOP: host-precheck PASS değil"; exit 1; }

sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/{boot,vendor_boot,dtbo}.img \
  > "$E/01-host-test-hashes.txt" || { echo "STOP: test hash hatası"; exit 1; }
sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/{boot,vendor_boot,dtbo,init_boot,vbmeta,vbmeta_system,vbmeta_vendor,recovery,system_dlkm,vendor_dlkm}.img \
  > "$E/02-host-rollback-hashes.txt" || { echo "STOP: rollback hash hatası"; exit 1; }
py -3 -B kernel/op13/ack-6.18/verify-rollback-set.py \
  --rom-zip lineage-24.0-20261215-nightly-dodge-signed.zip \
  | tee "$E/03-rollback-verify.txt" \
  || { echo "STOP: rollback/ROM doğrulaması FAIL"; exit 1; }
# Beklenen: ROLLBACK SET VERIFY OK; manifest sha256 65afeef5...42c4.
```

### Adım 1 — Ham `super` yedeği (salt-okunur; ayrı onay; yazma değil)

Yedek zaten alınmış ve doğrulanmışsa bu adımı atla ve kanıt yolu/hash'ini
kaydet. Değilse cihaz normal Android root kabuğunda veya Lineage recovery
root kabuğunda çalıştır:

```bash
set -o pipefail
# Cihaz erişimi:
adb devices -l

# Normal Android (root kabuğu) — super boyutu ve cihaz hash'i:
adb shell 'su -c "blockdev --getsize64 /dev/block/by-name/super"' \
  | tee "$E/10-super-size-device.txt"                  # 15354134528
adb shell 'su -c "sha256sum /dev/block/by-name/super"' \
  | tee "$E/11-super-sha256-device.txt"

# Yedek (yaklaşık 15.4 GB; yeterli süre tanı):
adb exec-out "su -c 'cat /dev/block/by-name/super'" \
  > "$BACKUP_DIR/super-stock-6.6.img"

# Recovery root kabuğunda su gerekmez; aynı işlemler:
# adb shell 'blockdev --getsize64 /dev/block/by-name/super'
# adb shell 'sha256sum /dev/block/by-name/super'
# adb exec-out 'cat /dev/block/by-name/super' > "$BACKUP_DIR/super-stock-6.6.img"

# Yedek doğrulaması (cihaz dışına kopyalamadan önce):
stat -c %s "$BACKUP_DIR/super-stock-6.6.img" \
  | tee "$E/12-super-size-local.txt"                  # 15354134528
sha256sum "$BACKUP_DIR/super-stock-6.6.img" \
  | tee "$E/13-super-sha256-local.txt"

dev_sha=$(grep -oE '^[0-9a-f]{64}' "$E/11-super-sha256-device.txt" | head -n1)
local_sha=$(grep -oE '^[0-9a-f]{64}' "$E/13-super-sha256-local.txt" | head -n1)
[ -n "$dev_sha" ] && [ "$dev_sha" = "$local_sha" ] \
  || { echo "STOP: super SHA256 farklı veya okunamadı"; exit 1; }
[ "$(stat -c %s "$BACKUP_DIR/super-stock-6.6.img")" = "15354134528" ] \
  || { echo "STOP: super.img boyutu yanlış"; exit 1; }
```

İki SHA256 aynı ve boyut `15354134528` olmalı. Uyuşmazsa dosyayı sil,
tekrar al; olmazsa **Adım 4'e geçme**. Yedeği cihaz dışında salt-okunur
sakla; repoya ekleme.

### Adım 2 — AVB baseline salt-okunur kontrolü

Cihaz normal Android root kabuğunda veya recovery root kabuğunda erişilebilir
olmalı. Değerler Stage A baseline'ıyla aynı olmalı; farklıysa DUR.

```bash
set -o pipefail
# Normal Android root kabuğu (recovery root ise su -c "..." yerine
# komutu doğrudan kullan):
adb exec-out 'su -c "dd if=/dev/block/by-name/vbmeta_a bs=12288 count=1"' \
  2>/dev/null | sha256sum | tee "$E/20-vbmeta-a.txt"
# Beklenen: 590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28
adb exec-out 'su -c "dd if=/dev/block/by-name/vbmeta_system_a bs=8192 count=1"' \
  2>/dev/null | sha256sum | tee "$E/21-vbmeta-system-a.txt"
# Beklenen: 566c13d7263172943a916ea95494c7d23d1f2566e3864764718998b1ba18c795
adb exec-out 'su -c "dd if=/dev/block/by-name/vbmeta_vendor_a bs=4096 count=1"' \
  2>/dev/null | sha256sum | tee "$E/22-vbmeta-vendor-a.txt"
# Beklenen: 6e9b857c4051461f363293424815983f1b2adc50de4f80eb3e8024e34b615f87

[ "$(grep -oE '^[0-9a-f]{64}' "$E/20-vbmeta-a.txt" | head -n1)" = "590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28" ] \
  || { echo "STOP: vbmeta_a baseline farklı/okunamadı"; exit 1; }
[ "$(grep -oE '^[0-9a-f]{64}' "$E/21-vbmeta-system-a.txt" | head -n1)" = "566c13d7263172943a916ea95494c7d23d1f2566e3864764718998b1ba18c795" ] \
  || { echo "STOP: vbmeta_system_a baseline farklı/okunamadı"; exit 1; }
[ "$(grep -oE '^[0-9a-f]{64}' "$E/22-vbmeta-vendor-a.txt" | head -n1)" = "6e9b857c4051461f363293424815983f1b2adc50de4f80eb3e8024e34b615f87" ] \
  || { echo "STOP: vbmeta_vendor_a baseline farklı/okunamadı"; exit 1; }
```

Okuma izni hiç yoksa bu bloğu atla; `$E/23-avb-note.txt` dosyasına nedenini
yaz ve Stage A kanıtına dayan. Okunabilen bir hash farklıysa veya blok
başarısız olursa DUR.

### Adım 3 — Bootloader salt-okunur ön kontrolü

Cihazı bootloader'a al (gerekirse mod geçişi; yazma değil). Aşağıdaki blok
mevcut moda göre bunu yapar; cihaz ADB veya fastboot'ta görünmüyorsa dur ve
`Volume Up + Volume Down + Power` ile bootloader'a elle gir.

```bash
set -o pipefail
# Mevcut moda göre bootloader'a geç:
if fastboot devices 2>/dev/null | grep -q fastboot; then
  userspace_now=$(fastboot getvar is-userspace 2>&1 | tr -d '\r' | sed -n 's/^is-userspace: *//p')
  if [ "$userspace_now" = "yes" ]; then
    fastboot reboot bootloader
  fi
elif adb devices 2>/dev/null | awk 'NR>1 && $2=="recovery" {found=1} END {exit !found}'; then
  adb reboot bootloader
elif adb devices 2>/dev/null | awk 'NR>1 && $2=="device" {found=1} END {exit !found}'; then
  adb -d reboot bootloader
else
  echo "STOP: cihaz ADB veya fastboot'ta görünmüyor; bootloader'a elle gir"
  exit 1
fi

for i in $(seq 1 20); do
  fastboot devices 2>/dev/null | grep -q fastboot && break
  sleep 2
done
fastboot devices | tee "$E/30-fastboot-devices.txt"

{
  echo "== $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  fastboot getvar is-userspace 2>&1
  fastboot getvar current-slot 2>&1
  fastboot getvar slot-count 2>&1
  fastboot getvar unlocked 2>&1
  fastboot getvar secure 2>&1
  fastboot getvar partition-size:boot 2>&1
  fastboot getvar partition-size:vendor_boot 2>&1
  fastboot getvar partition-size:dtbo 2>&1
  fastboot getvar partition-size:super 2>&1
} | tee "$E/30-fastboot-before.txt"

# Fail-closed ön kontrol: yanlış mod veya slotta DUR:
userspace=$(fastboot getvar is-userspace 2>&1 | tr -d '\r' | sed -n 's/^is-userspace: *//p')
slot=$(fastboot getvar current-slot 2>&1 | tr -d '\r' | sed -n 's/^current-slot: *//p')
unlocked=$(fastboot getvar unlocked 2>&1 | tr -d '\r' | sed -n 's/^unlocked: *//p')
[ "$userspace" = "no" ] || { echo "STOP: is-userspace=$userspace"; exit 1; }
[ "$slot" = "a" ] || { echo "STOP: current-slot=$slot"; exit 1; }
[ "$unlocked" = "yes" ] || { echo "STOP: unlocked=$unlocked"; exit 1; }
```

Devam etmeden önce bu çıktıda doğrula:

- `is-userspace: no` (yes ise yanlış moddasın; `fastboot reboot bootloader`)
- `current-slot: a`; farklı veya boşsa **DUR**; `set_active` / `--slot`
  kullanma.
- `slot-count: 2`, `unlocked: yes`, `secure: yes`
- `partition-size:boot: 100663296`
- `partition-size:vendor_boot: 100663296`
- `partition-size:dtbo: 25165824`
- `partition-size:super: 15354134528` (hex gösterilebilir; ondalığa çevir)
- `fastboot devices` seri numarası onay formundaki seri ile aynı.

### Adım 4 — Aşama B yazımı (yalnız açık onaydan sonra)

Bu blok **yalnız** `boot`, `vendor_boot` ve `dtbo` yazar. Başka partition'a
dokunma. Bir komut hata verirse sonraki test yazımına geçme; Bölüm 7'deki
stok geri dönüşe geç. `tee` kullanıldığı için komut çıktısında `FAILED` veya
hata metni olup olmadığını ayrıca kontrol et; çıkış koduna tek başına güvenme.

```bash
set -o pipefail
T="OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package"
# Fail-closed mod/slot/kilit denetimi:
userspace=$(fastboot getvar is-userspace 2>&1 | tr -d '\r' | sed -n 's/^is-userspace: *//p')
slot=$(fastboot getvar current-slot 2>&1 | tr -d '\r' | sed -n 's/^current-slot: *//p')
unlocked=$(fastboot getvar unlocked 2>&1 | tr -d '\r' | sed -n 's/^unlocked: *//p')
[ "$userspace" = "no" ] || { echo "STOP: is-userspace=$userspace"; exit 1; }
[ "$slot" = "a" ] || { echo "STOP: current-slot=$slot"; exit 1; }
[ "$unlocked" = "yes" ] || { echo "STOP: unlocked=$unlocked"; exit 1; }

{
  echo "== Stage B flash start $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "is-userspace=$userspace current-slot=$slot unlocked=$unlocked"
  fastboot flash boot "$T/boot.img" 2>&1 || exit 1
  fastboot flash vendor_boot "$T/vendor_boot.img" 2>&1 || exit 1
  fastboot flash dtbo "$T/dtbo.img" 2>&1 || exit 1
  fastboot reboot 2>&1
} | tee "$E/40-flash.txt" \
  || { echo "STOP: Stage B flash FAIL; Bölüm 7"; exit 1; }
```

`fastboot reboot` sonrası cihaz açılırken turuncu uyarı (orange state)
baseline'dır. Ekran siyah kalırsa, boot döngüsüne girerse veya 15 dakika
içinde ADB gelmezse Bölüm 7'ye geç.

### Adım 5 — Açılış kanıtı (salt-okunur)

```bash
# 1-15 dakika bekle; 10 saniyede bir kontrol et, erken reboot etme:
for i in $(seq 1 90); do
  state=$(adb devices | awk 'NR>1 && $2=="device" {print $1}')
  [ -n "$state" ] && break
  sleep 10
done
adb devices -l | tee "$E/50-adb-after.txt"

# Kimlik, slot ve AVB baseline (etiketli):
adb shell 'for p in ro.product.model ro.product.device ro.build.version.incremental ro.build.version.release ro.boot.slot_suffix ro.boot.verifiedbootstate ro.boot.vbmeta.digest ro.boot.veritymode ro.lineage.version; do echo "$p=$(getprop "$p")"; done' \
  | tee "$E/51-props-after.txt"

# Kernel sürümü (beklenen 6.18.39-4k-dodge-dev-g17b650a4e41b-dirty):
adb shell 'uname -r' | tee "$E/52-uname-after.txt"

# /proc/modules (root gerekirse su -c fallback):
adb shell 'cat /proc/modules' > "$E/53-proc-modules-after.txt" 2>&1 \
  || adb shell 'su -c "cat /proc/modules"' > "$E/53-proc-modules-after.txt" 2>&1
adb shell 'ls /sys/module' > "$E/59-sys-module-after.txt" 2>&1 || true

# dmesg (tam ve filtrelenmiş):
adb shell 'dmesg' > "$E/54-dmesg-after.txt" 2>&1 \
  || adb shell 'su -c dmesg' > "$E/54-dmesg-after.txt" 2>&1
grep -nEi 'libfs_avb|verity|dm-verity|avb|panic|Oops|BUG:|Call trace|blocked|DODGE-STAGE|fatal' \
  "$E/54-dmesg-after.txt" > "$E/55-dmesg-filtered.txt" || true

# pstore/ramoops (varsa; yazma yok):
adb shell 'ls -la /sys/fs/pstore' > "$E/56-pstore-list.txt" 2>&1 || true
adb pull /sys/fs/pstore "$E/pstore" > "$E/56-pstore-pull.txt" 2>&1 || true
adb shell 'cat /sys/fs/pstore/console-ramoops* /sys/fs/pstore/dmesg-ramoops* /sys/fs/pstore/pmsg-ramoops* 2>/dev/null' \
  > "$E/57-pstore.txt" 2>&1 || true
grep -n 'DODGE-STAGE' "$E/57-pstore.txt" > "$E/58-dodge-stage.txt" || true
```

### Boot döngüsünde ilk recovery oturumu

Android'i yeniden başlatmadan ilk erişilebilir recovery oturumunda kayıtları
al. Windows CMD'de `platform-tools` dizininde her komutu ayrı satırda çalıştır.
Önce `adb devices -l` ile recovery bağlantısını doğrula. Her denemede yeni
bir klasör ve dosya numarası kullan.

```bat
adb pull /sys/fs/pstore .\pstore-618-01
adb shell uname -r > recovery-kernel-01.txt
adb shell "getprop ro.boot.bootreason" > bootreason-01.txt
adb shell "grep pstore /proc/mounts && ls -la /sys/fs/pstore" > pstore-status-01.txt 2>&1
adb shell dmesg > recovery-dmesg-01.txt 2>&1
```

Recovery'nin `uname` ve `dmesg` çıktıları o anda çalışan çekirdeğe aittir.
Önceki açılış için `console-ramoops-*` içinde `Linux version 6.18` ve
`DODGE-STAGE` ara. 6.6 recovery eski konsol konumunu kullanır, ancak
yeni `dmesg-ramoops-*` alanını ayrı okuyamaz. Boş pstore, panic olup
olmadığını tek başına göstermez. 6.18 çekirdeği, DTB'ler, DTBO'lar ve ilk
aşama modülleri aynı derlemeden gelmelidir.

Host tarafında modül kontrolü:

```bash
for m in smem llcc_qcom gh_msgq gh_dbl gh_rm_drv qcom_tzmem qcom_scm secure_buffer mem_buf_dev qcom_iommu_util; do
  if grep -q "^$m " "$E/53-proc-modules-after.txt"; then
    echo "OK_PROC $m"
  elif grep -qx "$m" "$E/59-sys-module-after.txt"; then
    echo "BUILTIN_OR_SYSFS $m"
  else
    echo "MISSING $m"
  fi
done | tee "$E/60-prereq-modules.txt"

for m in msm_drm boot_mode buildvariant oplusboot oplus_charger_present oplus_ftm_mode oplus_bsp_boot_projectinfo oplus_bsp_fpga_monitor oplus_bsp_fpga_notify oplus_bsp_tp_notify oplus_trackpoint_report cdt_integrity; do
  grep -q "^$m " "$E/53-proc-modules-after.txt" && echo "UNEXPECTED $m" || true
done | tee "$E/61-unexpected-service-modules.txt"
```

## 6. Başarı ve durdurma kararı

**Başarı (Aşama B tamam):**

- `adb devices -l` cihazı `device` gösterir.
- `uname -r` tam `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty` olur.
- `ro.boot.slot_suffix=_a`; AVB property baseline'ı korunur
  (`verifiedbootstate=orange`, `vbmeta.digest` ve `veritymode` boş); slot
  değişmedi.
- `60-prereq-modules.txt` içinde 10 ön koşulun tamamı `OK_PROC` veya
  `BUILTIN_OR_SYSFS` (hiç `MISSING` yok); `msm_drm` ve OnePlus servis
  modüllerinden hiçbiri yüklenmemiştir (`61-unexpected-service-modules.txt`
  boş; 12 adın tamamı yoklanır).
- `dmesg` içinde yeni kritik hata yok: stok baseline AVB satırları
  (`Invalid hash size`, `Failed to verify vbmeta digest`,
  `VerificationDisabled`, `AVB HASHTREE disabled`) kabul; yeni panic, Oops,
  BUG, Call trace, mount/verity hatası veya yeni AVB hatası yok.
- `pstore`/`DODGE-STAGE` varsa okundu ve kaydedildi; ekran/ADB kararlı.

**Başarısızlık / durdurma:**

- Yukarıdaki maddelerden biri sağlanmazsa: aynı test imajını tekrar deneme,
  modül yükleme, Aşama C/D yapma. Kanıtı kaydet ve Bölüm 7'yi uygula.
- ADB 15 dakikada gelmezse, boot döngüsü/panic/ekran siyah olursa veya
  fastboot flash komutu hata verirse beklemeden Bölüm 7'ye geç.

## 7. Geri dönüş planı

**Aşama B yazımından sonra sorun çıkarsa** yalnız stok 6.6 `boot`,
`vendor_boot`, `dtbo` imajlarını yaz. Bu işlem `userdata`'yı silmez. Yazma
komutları bu onay formundaki stok geri dönüş onayıyla yapılır; onay yoksa
çalıştırma.

```bash
set -o pipefail
R="OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package"
fastboot devices
userspace=$(fastboot getvar is-userspace 2>&1 | tr -d '\r' | sed -n 's/^is-userspace: *//p')
slot=$(fastboot getvar current-slot 2>&1 | tr -d '\r' | sed -n 's/^current-slot: *//p')
unlocked=$(fastboot getvar unlocked 2>&1 | tr -d '\r' | sed -n 's/^unlocked: *//p')
[ "$userspace" = "no" ] || { echo "STOP: is-userspace=$userspace"; exit 1; }
[ "$slot" = "a" ] || { echo "STOP: current-slot=$slot"; exit 1; }
[ "$unlocked" = "yes" ] || { echo "STOP: unlocked=$unlocked"; exit 1; }
{
  echo "== Rollback start $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "is-userspace=$userspace current-slot=$slot unlocked=$unlocked"
  fastboot flash boot "$R/boot.img" 2>&1 || exit 1
  fastboot flash vendor_boot "$R/vendor_boot.img" 2>&1 || exit 1
  fastboot flash dtbo "$R/dtbo.img" 2>&1 || exit 1
  fastboot reboot 2>&1
} | tee "$E/70-rollback-flash.txt" \
  || { echo "STOP: rollback flash FAIL"; exit 1; }
```

Cihaz bootloader'da değilse uygun şekilde bootloader'a gir; giremiyorsan
zorlama, farklı araç deneme, dur ve kanıtı kaydet (EDL/servis kapsam dışı).

Geri dönüş doğrulaması (salt-okunur):

```bash
for i in $(seq 1 60); do
  state=$(adb devices | awk 'NR>1 && $2=="device" {print $1}')
  [ -n "$state" ] && break
  sleep 10
done
adb devices -l | tee "$E/71-rollback-adb.txt"
adb shell 'uname -r' | tee "$E/72-rollback-uname.txt"   # 6.6.164-4k-g2d6daf0b0524
adb shell 'getprop ro.boot.slot_suffix' | tee "$E/73-rollback-slot.txt" # _a
adb shell 'getprop ro.build.version.incremental' | tee "$E/74-rollback-build.txt"
adb shell 'cat /proc/modules' > "$E/75-rollback-proc-modules.txt" 2>&1 \
  || adb shell 'su -c "cat /proc/modules"' > "$E/75-rollback-proc-modules.txt" 2>&1
```

Stok 6.6 açılırsa dur; başka test yapma. Açılmazsa runbook §3.6 karar
akışını izle:

1. Doğrulanmış ham `super` yedeği varsa runbook §3.6.1 (veri korur; ayrı
   açık onay ister).
2. Yedek yoksa veya §3.6.1 başarısızsa runbook §3.7 resmi tam ROM geri
   yükleme; bu yol `userdata`'yı siler ve **ayrı açık onay** ister.
3. Bootloader fastboot veya recovery hiç açılmıyorsa dur; cihazı zorlama.

## 8. Kanıt teslim listesi

`stage-b-evidence/<STAMP>/` altında şunlar bulunmalı:

- `00-host-precheck.txt` (`SONUÇ: PASS`), `01-host-test-hashes.txt`,
  `02-host-rollback-hashes.txt`, `03-rollback-verify.txt`
- Ham `super` yedeği yolu, boyut dosyaları ve cihaz/yerel SHA256 dosyaları
  (`10`–`13`)
- AVB baseline hash'leri (`20`–`22`)
- Bootloader öncesi `fastboot getvar` çıktısı (`30-fastboot-devices.txt`,
  `30-fastboot-before.txt`)
- Flash çıktısı (`40-flash.txt`)
- Açılış kanıtları: `50`–`59` ve modül kontrolü `60`–`61`
- Sorun varsa geri dönüş kanıtları `70`–`75` ve runbook karar akışı kaydı

Tüm komut çıktılarını ve onay formunun fotoğrafını/metnini tek kanıt
klasöründe tut. Bu paketin hazırlanması sırasında cihaza hiçbir komut
gönderilmedi.
