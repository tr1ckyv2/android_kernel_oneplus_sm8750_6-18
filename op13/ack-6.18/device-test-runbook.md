# OnePlus 13 (dodge) 6.18 cihaz test runbook'u

Bu runbook cihaza dokunmadan hazırlandı; hazırlık sırasında cihaza hiçbir
komut gönderilmedi. Tek uygulama kaynağıdır; arka plan ve analiz için
`op13/ack-6.18/device-test-plan.md` kullanılır. Cihazlı adımların her biri
ayrı açık onay ve tam yedek ister. AVB/imza doğrulaması kapatılmaz; ana
`vbmeta` ve `init_boot` bu testlerde değiştirilmez.

## 1. Aday paketler ve host doğrulaması

| Paket | Kaynak | Host doğrulaması |
|---|---|---|
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/` | aosp-boot run `50657632135`, commit `a8624a1e5` | `.freebuff/verify_test_package.py` → `VERIFY OK` |
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/` | dlkm-fec run `50681262232`, commit `a8624a1e5`; girdiler `inputs.lock.json` (sha256 `4cc7ebfc...`) | CI `--require-fec-parity` → `VERIFY DLKM OK`; yerel doğrulama geçti (yerel `fec` yok, parite byte kontrolü CI'da) |
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/` | stok 6.6 OTA `lineage-24.0-20261215-nightly-dodge-signed.zip`; OTA manifest sha256 `0948d86f...` | 10/10 imaj hash + AVB kapsamı geçti; `verify-rollback-set.py --rom-zip ...` OK; manifest sha256 `4d2e97db57c6a5f62647db5a99ed15bfc3f96e3c59e571ce2a824042a65a8ff1` |

Cihaza yazmadan önce çalışma kökünde tek komutla host ön kontrolünü
çalıştır (`adb`/`fastboot` sürümü, 14 GiB boş alan ve kanıt dosyası dahil):

```bash
py -3 -B kernel/op13/ack-6.18/host-precheck.py
```

Ayrıntılar §5'te. Alt komutları tek tek çalıştırmak gerekirse:

```bash
py -3 -B kernel/op13/ack-6.18/verify-rollback-set.py --rom-zip lineage-24.0-20261215-nightly-dodge-signed.zip
py -3 -B .freebuff/verify_test_package.py
py -3 -B .freebuff/verify_dlkm_package.py
sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/{boot,vendor_boot,dtbo}.img
sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/{system_dlkm,vendor_dlkm,vbmeta_system,vbmeta_vendor}.img
```

`verify-rollback-set.py` paket dosya kümesini, boyut/SHA256 değerlerini,
AVB footer/hashtree kontrollerini, `vbmeta*` RSA imzalarını, chain
anahtarlarını, `init_boot` descriptor'ını ve stok DLKM descriptor eşleşmesini
kontrol eder. `--rom-zip` verilince tam ROM ZIP'inin boyut/SHA256 değerini,
payload manifest hash'ini ve payload metadata hash'ini de doğrular.
`avbtool.py`/`testkey_rsa4096.pem` farklı yerdeyse `--avbtool` ve `--key` ver.
`verify_dlkm_package.py` yerelde `fec` yoksa
parite byte kontrolünü atlar; CI logunda `FEC parity bytes verified` ve
`VERIFY DLKM OK` vardır.

Test paketi (`a8624a1e5`):

| İmaj | Boyut | SHA256 |
|---|---:|---|
| `boot.img` | 100663296 | `7113ac6a3ac18832fa5091a5c5096707fc7287521be62731e982fdef4fd35e26` |
| `vendor_boot.img` | 100663296 | `bc172716baebc9febc349c263d4c548e8704ab52ef9663e70b5dc2b9e07ee12b` |
| `dtbo.img` | 25165824 | `cb31b50eb0f1a654f9d131cb70c1f37ff760551e6c95811fedb4b9410935ad00` |

DLKM paketi (`a8624a1e5`, FEC roots 2):

| İmaj | Boyut | SHA256 |
|---|---:|---|
| `system_dlkm.img` | 16777216 | `6fa456930d67481d7bb12c63105e910aabaecae8b05832d316137ebf1fd2f482` |
| `vendor_dlkm.img` | 60719104 | `d193754d24a942b5f2efb8a64109448b6ab94fcf833bae5596880dbbc924332c` |
| `vbmeta_system.img` | 8192 | `a6389169f18f3106c0c9119ead00291c45ed5096d6a3ea81921aac43ef23f0c3` |
| `vbmeta_vendor.img` | 4096 | `f64bfd13403de60b242b19dcb16d16d06f1b1720641379c83b8888271e0f3c98` |

## 2. Dönüş yedeği seti doğrulaması (cihaza dokunmadan)

Dönüş seti `OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/`
altındadır. Kaynak OTA:
`https://mirrorbits.lineageos.org/full/dodge/20261215/lineage-24.0-20261215-nightly-dodge-signed.zip`
(3,191,272,844 bayt; OTA payload manifest boyutu 217,828 bayt, sha256
`0948d86f775ab4470ce6e414cdae87c968f3f8384df9eb9c99bb53a778e0dd3b`).
Aşağıdaki 10 imajın boyut ve SHA256 değeri stok OTA payload manifestiyle
birebir eşleşti.

| Partition | Dosya | Boyut | SHA256 | AVB doğrulaması |
|---|---|---:|---|---|
| `boot` | `boot.img` | 100663296 | `dd1d588397240bf26aabaac480f7caee859de03d62591d8dd5f9549efe8b6234` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `vendor_boot` | `vendor_boot.img` | 100663296 | `38bd6ca81be3a0e78fc72abad241c62a8243974e9c62161ece21084f85b6b84d` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `dtbo` | `dtbo.img` | 25165824 | `b8cb59e1fe24336efa2eff9c20dfe86daef9da13f1fbc85f609ae793a070fb8d` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `recovery` | `recovery.img` | 104857600 | `41adbabdeeabdd79cd9f0280c175d97cb75a37067ff5fe41ba7a8e1f32a4986a` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `init_boot` | `init_boot.img` | 8388608 | `58ac917b909c1a63bba9456131acf1106ce296a60f1dd915dc481b4e44c76887` | `verify_image` OK; footer `NONE`, image 2,867,200 bayt; ana `vbmeta` hash descriptor'ı (salt + imaj) eşleşti (`1c31bf27...`) |
| `vbmeta` | `vbmeta.img` | 12288 | `590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28` | RSA `SHA256_RSA4096` testkey imzası OK; rollback 0, flags 3; chain: boot 4, dtbo 3, recovery 1, vbmeta_system 2, vbmeta_vendor 5, vendor_boot 6; tüm chain anahtarları testkey SHA1 `2597c218aae470a130f61162feaae70afd97f011` |
| `vbmeta_system` | `vbmeta_system.img` | 8192 | `566c13d7263172943a916ea95494c7d23d1f2566e3864764718998b1ba18c795` | RSA `SHA256_RSA4096` testkey imzası OK; rollback `1796083200`, flags 0; 17 descriptor; `system_dlkm` hashtree/FEC descriptor'ı stok footer ile aynı |
| `vbmeta_vendor` | `vbmeta_vendor.img` | 4096 | `6e9b857c4051461f363293424815983f1b2adc50de4f80eb3e8024e34b615f87` | RSA `SHA256_RSA4096` testkey imzası OK; rollback `1796083200`, flags 0; 10 descriptor; `vendor_dlkm` hashtree/FEC descriptor'ı stok footer ile aynı |
| `system_dlkm` | `system_dlkm.img` | 7561216 | `00836a4e6a96cac9536f5821f4f0c5d6457cb7a63a13cb9fb62aadd0eab48b3b` | `verify_image` OK; footer `NONE`, sha256 hashtree, FEC roots 2 |
| `vendor_dlkm` | `vendor_dlkm.img` | 60719104 | `51c7873f338d0c3bdf42cf582c3609af522ce1ed63076a40fdb572976b5318e0` | `verify_image` OK; footer `NONE`, sha256 hashtree, FEC roots 2 |

AVB doğrulama kapsamı ve durum:

- **Host seti tamam:** 10/10 stok imaj OTA manifest hash'i ile eşleşti;
  `verify-rollback-set.py --rom-zip ...` geçti. `manifest.json` sha256
  `4d2e97db57c6a5f62647db5a99ed15bfc3f96e3c59e571ce2a824042a65a8ff1`.
  Paket cihaza yüklenmedi.
- **Yapılan AVB kontrolleri:** `boot`, `vendor_boot`, `dtbo`, `recovery`
  için `avbtool verify_image --key testkey`; `init_boot` için `verify_image`
  ve ana `vbmeta` hash descriptor eşleşmesi; `vbmeta` için RSA imzası,
  rollback/flags, altı chain descriptor'ının konumu ve testkey SHA1'i;
  `vbmeta_system`/`vbmeta_vendor` için RSA imzası, rollback/flags,
  descriptor sayısı ve stok DLKM hashtree/FEC descriptor eşleşmesi (root,
  image size, salt, FEC roots/offset/size); `system_dlkm`/`vendor_dlkm`
  için footer/hashtree/FEC roots 2.
- **Yapılmayan kontrol:** `vbmeta_system`/`vbmeta_vendor` için büyük
  mantıksal partition imajları (`system`, `product`, `vendor` vb.) bu
  pakette olmadığından `avbtool verify_image` zincir yürüyüşü tam olarak
  çalıştırılamadı. Bu iki vbmeta'nın imzası, descriptor sayısı ve DLKM
  descriptor eşleşmesi doğrulandı; diğer büyük imajların içerik hash'i bu
  setle doğrulanamaz.
- **Eksik: ham `super.img` yedeği.** OTA payload'ı `super`'u tek imaj
  olarak vermez. Aşama D öncesinde cihazdan salt-okunur ham `super` yedeği
  alınmalı; beklenen boyut 13,329,498,112 bayt. Yöntem ve geri yükleme
  aşağıda. Bu yedek alınmadan `device_test_ready=false`; aşama D'ye
  başlanmaz.
- **Tam 6.6 ROM ZIP'i yerel ve doğrulandı:** çalışma kökündeki
  `lineage-24.0-20261215-nightly-dodge-signed.zip` 3,191,272,844 bayt ve
  sha256 `8125d5094d7ac3aff34b01ac3872660d6031239b9f21ee82d322a19a46e037ad`;
  bu değer resmi LineageOS API (`https://download.lineageos.org/api/v2/devices/dodge/builds`)
  ile eşleşir. `payload.bin` manifest sha256 `0948d86f...`, payload metadata
  hash'i doğrulandı; `unzip -t` temiz. Cihazda `super` yedeği dışında zorunlu
  bir dosya eksiği yok; ROM geri yükleme yolu cihazda henüz denenmedi.
- **`userdata`:** Paketler `userdata`'ya dokunmaz; yine de cihaz testi
  öncesinde kişisel veriler ayrıca yedeklenir.

### 2.1 Ham `super` yedeği (ayrı onay, aşama D öncesi zorunlu)

Yedek, cihazda henüz hiçbir yazma yapılmadan önce alınır. PC'de en az 14 GiB
(15,032,385,536 bayt) boş yer olmalı; `super.img` beklenen boyutu
13,329,498,112 bayttır. Önce A yöntemini dene; cihaz desteklemiyorsa B'ye geç.

A) fastbootd `fetch` (cihaz destekliyorsa):

```bash
fastboot reboot fastboot
fastboot getvar is-userspace              # beklenen: yes
fastboot getvar partition-size:super      # 13329498112 (hex olabilir; çöz)
fastboot getvar max-fetch-size            # komut yoksa veya fetch desteklenmiyorsa B'ye geç
fastboot fetch super super.img
```

`Device does not support fetch command` hatası normal olabilir; bu durumda
B'yi kullan.

B) 6.6 Android'de root ADB veya Lineage recovery root kabuğu:

```bash
adb devices
# Android'de root:
adb shell 'su -c "blockdev --getsize64 /dev/block/by-name/super"'   # 13329498112
adb shell 'su -c "sha256sum /dev/block/by-name/super"'              # cihaz hash'ini kaydet
adb exec-out "su -c 'cat /dev/block/by-name/super'" > super.img
# Recovery root kabuğunda su gerekmez:
# adb exec-out 'cat /dev/block/by-name/super' > super.img
```

Yedek doğrulaması (cihaz dışına kopyalamadan önce):

```bash
stat -c %s super.img                  # 13329498112 (macOS: stat -f %z)
sha256sum super.img                   # kaydet; cihaz tarafı hash ile karşılaştır
mkdir -p /guvenli/offdevice && cp super.img /guvenli/offdevice/super-stock-6.6.img
sha256sum /guvenli/offdevice/super-stock-6.6.img
```

Boyut veya hash uyuşmazsa yedeği silip tekrar al; iki yöntem de çalışmazsa
dur, aşama D'ye başlama. `super.img`'yi depoya ekleme; cihaz dışında salt
okunur sakla ve hash'ini kanıt listesine yaz.

### 2.2 Tam 6.6 ROM yedeği (yerel, doğrulandı)

ZIP çalışma kökünde: `lineage-24.0-20261215-nightly-dodge-signed.zip`.
Yerel doğrulama:

```bash
stat -c %s lineage-24.0-20261215-nightly-dodge-signed.zip   # 3191272844
sha256sum lineage-24.0-20261215-nightly-dodge-signed.zip     # 8125d509...037ad
py -3 -B kernel/op13/ack-6.18/verify-rollback-set.py --rom-zip lineage-24.0-20261215-nightly-dodge-signed.zip
unzip -t lineage-24.0-20261215-nightly-dodge-signed.zip      # No errors detected
```

Beklenen: boyut 3,191,272,844; sha256 `8125d509...037ad` (resmi LineageOS
API ile aynı); payload manifest sha256 `0948d86f...`; payload metadata hash
OK; `unzip -t` temiz. Arşiv tamamdır. Tam ROM geri yükleme akışı 3.7'dedir;
bu yol cihazda henüz denenmedi ve açık risk olarak kayıtlıdır
(`restore_path_tested_on_device=false`).

## 3. `system_dlkm` resize planı

Yeni `system_dlkm.img` 16,777,216 bayttır; stok partition 7,561,216 bayttır.
Fark 9,216,000 bayttır (8.79 MiB). `vendor_dlkm.img` 60,719,104 bayttır ve
stok partition boyutuna tam sığar; `vendor_dlkm` resize edilmez.
`vbmeta_system` 8192 ve `vbmeta_vendor` 4096 bayt stok boyutlarıyla aynıdır.

Stok dinamik partition geometrisi (BoardConfig + OTA payload manifesti):

| Değer | Bayt |
|---|---:|
| `super` partition boyutu | 13,329,498,112 |
| Ayrılmış üst boşluk (4 MiB) | 4,194,304 |
| Dinamik group üst sınırı | 13,325,303,808 |
| Stok `odm` | 2,500,194,304 |
| Stok `product` | 2,563,067,904 |
| Stok `system` | 1,090,596,864 |
| Stok `system_dlkm` | 7,561,216 |
| Stok `system_ext` | 635,969,536 |
| Stok `vendor` | 359,313,408 |
| Stok `vendor_dlkm` | 60,719,104 |
| Stok toplam | 7,217,422,336 |
| Stok boş alan | 6,107,881,472 |
| Resize sonrası `system_dlkm` | 16,777,216 |
| Resize sonrası kalan boş alan | 6,098,665,472 |

Sonuç: statik hesaba göre resize rahatça sığar (`fits=true`, kalan ~5.68 GiB).
Bu hesap stok BoardConfig ve OTA manifestine dayanır; cihazdaki gerçek `super`
metadata'sı farklıysa durup yeniden hesapla. Cihaz üzerinde yazma öncesi
fastbootd'de mevcut partition boyutlarını oku.

### 3.1 Aşama D öncesi zorunlu kapılar

1. Host ön kontrolü (§5 tek komut): test, DLKM ve dönüş paketleri hash + AVB
   kontrollerinden geçmiş, 6.6 ROM ZIP'i doğrulanmış, 14 GiB boş alan ve
   `adb`/`fastboot` araçları hazır olmalı; `system_dlkm` yeni imaj 16,777,216
   bayt doğrulanmalı.
2. Aşama B (ilk 6.18 açılışı, yalnız boot/vendor_boot/dtbo) ve aşama C
   (modül check-only) başarıyla tamamlanmış olmalı. `init_boot`, ana `vbmeta`,
   `vbmeta_system`, `vbmeta_vendor`, DLKM ve `super` bu aşamalarda stok kalır.
3. Cihazdan salt-okunur `super` yedeği alınmış, SHA256'sı kaydedilmiş ve
   cihaz dışına kopyalanmış olmalı. Tam 6.6 ROM kökte ve SHA256'sı
   doğrulanmış olmalı; geri yükleme adımları yazılı olmalı. Bu kapı
   kapanmadan D'ye girilmez.
4. Ayrı açık onay, yeterli batarya ve güvenilir USB bağlantısı olmalı.
   Bilinmeyen imza veya boyut uyuşmazlığında flaşlama durur.

### 3.2 fastbootd ön kontrolü ve slot adı tespiti (salt-okunur)

```bash
fastboot reboot fastboot
fastboot getvar is-userspace            # beklenen: yes
fastboot getvar current-slot            # SLOT: a veya b; kaydet
fastboot getvar slot-count
fastboot getvar super-partition-name
fastboot getvar partition-size:super    # 13329498112 (hex olabilir; çöz)

fastboot getvar has-slot:system_dlkm
fastboot getvar is-logical:system_dlkm
fastboot getvar partition-size:system_dlkm
fastboot getvar is-logical:system_dlkm_<SLOT>      # örn. system_dlkm_a
fastboot getvar partition-size:system_dlkm_<SLOT>

fastboot getvar has-slot:vendor_dlkm
fastboot getvar is-logical:vendor_dlkm
fastboot getvar partition-size:vendor_dlkm
fastboot getvar is-logical:vendor_dlkm_<SLOT>
fastboot getvar partition-size:vendor_dlkm_<SLOT>

fastboot getvar has-slot:vbmeta_system
fastboot getvar is-logical:vbmeta_system
fastboot getvar partition-size:vbmeta_system
fastboot getvar has-slot:vbmeta_vendor
fastboot getvar is-logical:vbmeta_vendor
fastboot getvar partition-size:vbmeta_vendor
# Cihazda erişilebilirse salt-okunur `lpdump` çıktısını da kaydet.
```

- `SLOT` değerini `current-slot` çıktısından al. Bazı fastbootd sürümleri
  mantıksal partition'ları slot ekli adla (`system_dlkm_a`) saklar ve
  `resize-logical-partition` için bu adı ister; AOSP uyumluluk testi
  `slot-count > 0` iken eki ekler. Bazıları eklsiz adı kabul eder.
- `is-logical` yanıtı `yes` olan ve beklenen stok boyutu veren adı seç:
  eklsiz ad `yes` ise `SYS=system_dlkm`, `VEN=vendor_dlkm`; yalnız slot ekli
  ad `yes` ise `SYS=system_dlkm_$SLOT`, `VEN=vendor_dlkm_$SLOT`. İkisi de
  `yes` ise slot ekli adı kullan. Seçilen adları ve tüm çıktıları kaydet.
- `partition-size` değerleri `system_dlkm` için `7561216`, `vendor_dlkm`
  için `60719104` ve `super` için `13329498112` değilse DUR; resize yapma.
  Değerler hex gelirse ondalık karşılığıyla karşılaştır.
- `vbmeta_system`/`vbmeta_vendor` mantıksal çıkarsa aynı kuralı uygula
  (`VBSYS`, `VBVEN` adlarını doğrula); fiziksel A/B ise fastboot varsayılan
  olarak aktif slotu hedefler, `--slot`/`set_active` kullanma.

### 3.3 Aşama D: resize ve DLKM flaş sırası (yalnız açık onayla)

Bu komutlar hazırlıkta çalıştırılmadı. Değişkenleri doldur:
`DLKM=OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package`,
`SYS`/`VEN` = ön kontrolde seçilen doğrulanmış adlar.

```bash
# fastbootd'de, tüm kapılar kapalı ve yedekler doğrulanmışken:
fastboot resize-logical-partition "$SYS" 16777216
fastboot getvar "partition-size:$SYS"       # beklenen: 16777216

# Hemen ardından dört imajı sırayla yaz; arada reboot etme:
fastboot flash "$SYS" "$DLKM/system_dlkm.img"
fastboot flash "$VEN" "$DLKM/vendor_dlkm.img"
fastboot flash vbmeta_system "$DLKM/vbmeta_system.img"
fastboot flash vbmeta_vendor "$DLKM/vbmeta_vendor.img"

# Flaş sonrası durumu kaydet:
fastboot getvar "partition-size:$SYS"
fastboot getvar "partition-size:$VEN"
fastboot getvar current-slot
```

- `vbmeta_system`/`vbmeta_vendor` mantıksal çıktıysa ön kontrolde seçilen
  doğrulanmış adları kullan. Bu aşamada `boot`, `vendor_boot`, `dtbo`,
  `recovery`, `init_boot` ve ana `vbmeta` flaşlanmaz.
- `resize-logical-partition` desteklenmiyorsa veya hata verirse başka araçla
  zorlama; çıktıyı kaydet ve geri dönüş planına geç. Komutlardan biri hata
  verirse reboot etme.
- Flaşlar tamamlandıktan sonra normal reboot et. Başarı kapısı: cihaz açılır,
  `uname -r` tam `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty` olur, `dmesg`'de
  AVB/dm-verity hatası yoktur, `/system_dlkm` ve `/vendor_dlkm` mount edilir,
  `/proc/modules` içinde beklenen system modülleri yüklenir. Başarısızlıkta
  dur, `pstore`/`dmesg` kaydını al ve aşağıdaki geri dönüşü uygula.

### 3.4 Aşama D geri dönüşü (fastbootd erişilebilirse)

Mantıksal partition'ları stok boyut ve içeriğe döndür; arada reboot etme.
`SYS`/`VEN` ön kontrolde seçilen adlarla aynı olmalı:

```bash
fastboot getvar current-slot
fastboot resize-logical-partition "$SYS" 7561216
fastboot getvar "partition-size:$SYS"     # beklenen: 7561216
# Küçültme başarısızsa buradan sonrasını ÇALIŞTIRMA; super geri yüklemeye geç.
fastboot flash "$SYS" OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/system_dlkm.img
fastboot flash "$VEN" OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vendor_dlkm.img
fastboot flash vbmeta_system OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta_system.img
fastboot flash vbmeta_vendor OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta_vendor.img
fastboot getvar "partition-size:$SYS"     # 7561216
fastboot getvar "partition-size:$VEN"     # 60719104
fastboot getvar current-slot             # başlangıçtaki SLOT ile aynı
```

- Küçültme başarısızsa stok imajı 16 MiB partition'a körlemesine yazma;
  hemen `super` yedeği geri yüklemesine geç.
- Flaş sırasında hata/kesinti olursa reboot etme; fastbootd'ye dönüp
  boyutları oku, ardından ya kalan doğrulanmış komutları tamamla ya da bu
  geri dönüşü baştan uygula. Hangisinin yapıldığını kaydet; kararsızsan
  `super` yedeğine geç.
- `super` geri yüklemesi veya fastbootd erişimi yoksa fiziksel bootloader
  adımlarına geç. Slot değiştirme veya `--slot` zorlaması yapma.

### 3.5 Fiziksel partition geri dönüşü (aşama B'de değiştirildiyse, bootloader fastboot)

```bash
fastboot getvar current-slot
fastboot flash boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/boot.img
fastboot flash vendor_boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vendor_boot.img
fastboot flash dtbo OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/dtbo.img
# Yalnız değiştirilmişse; paketler bu ikisini değiştirmez:
fastboot flash init_boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/init_boot.img
fastboot flash vbmeta OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta.img
```

`recovery.img` yalnız değiştirilmişse aynı şekilde geri yazılır.

### 3.6 Geri dönüş karar akışı

Her arıza için aşağıdaki tabloyu izle. İlk başarılı ve doğrulanmış adımda
dur. Aynı başarısız komutu tekrar deneme; her adımın çıktısını kaydet. Cihaz
testi ayrı açık onay ister.

| Durum | Sonraki adım |
|---|---|
| Yalnız Aşama B/C değişti (`boot`, `vendor_boot`, `dtbo`; `super`, DLKM, `vbmeta_system`, `vbmeta_vendor` stok) | 3.5 stok imajları yaz → reboot. Stok 6.6 açılırsa dur (`userdata` korunur). Açılmazsa 3.6.1; ham `super` yedeği yoksa 3.7. |
| Aşama D yapıldı ve fastbootd açılıyor | 3.4 mantıksal geri dönüş (önce `resize-logical-partition "$SYS" 7561216`) → reboot. Stok 6.6 açılırsa dur. Açılmazsa 3.6.1; ham yedek yoksa 3.7. |
| 3.4'te küçültme veya flaş hata verdi ya da fastbootd yok | Stok imajları 16 MiB partition'a yazma. Doğrulanmış ham `super` yedeği varsa 3.6.1; yoksa 3.7. |
| 3.6.1 sonrası cihaz açılmıyor veya blok hash uyuşmuyor | 3.7 resmi tam ROM geri yükleme. |
| Ham `super` yedeği yok veya 3.6.1 başarısız | 3.7 resmi tam ROM geri yükleme. Bu yol `userdata`'yı siler; kişisel yedek ve açık onay şart. |
| Bootloader fastboot veya recovery hiç açılmıyor | Dur; cihazı zorlama, farklı araç deneme. EDL/servis gerekir (kapsam dışı). |

Temiz kurulum isteniyorsa 3.7 doğrudan seçilebilir; ancak ham yedek varsa önce
3.6.1 tercih edilir (veri korunur).

#### 3.6.1 Ham `super` yedeğini geri yükleme (veri korur)

Bu bölümdeki cihaz komutları **cihazda denenmedi**. Yalnız 2.1'deki
doğrulanmış yedekle ve harici kopyadaki hash tekrar doğrulandıktan sonra,
ayrı açık onayla yapılır.

1. Bootloader fastboot (fastbootd değil):

```bash
fastboot reboot bootloader
fastboot getvar is-userspace            # beklenen: no
fastboot getvar partition-size:super    # 13329498112 (hex olabilir)
fastboot flash super /guvenli/offdevice/super-stock-6.6.img
```

`max-download-size`/raw imaj nedeniyle reddedilirse zorlama; bu yöntemi
atlayıp 2'ye geç (veya yetkinse `img2simg` ile sparse hazırla).

2. Bilinen iyi stok 6.6 recovery'de root ADB kabuğu (`super` mount edilmemiş
   olmalı):

```bash
adb devices
adb shell 'blockdev --getsize64 /dev/block/by-name/super'   # 13329498112
adb shell 'dd of=/dev/block/by-name/super bs=4M conv=fsync' < /guvenli/offdevice/super-stock-6.6.img
adb shell 'sha256sum /dev/block/by-name/super'              # yedek hash ile aynı olmalı
```

Hash uyuşmazsa cihazı boot etme; tekrar yaz veya 3.7'ye geç. Bu blok yazma
komutudur, ayrı açık onay ve doğrulanmış yedek ister.

3. Doğrulama: `current-slot` başlangıçtaki `SLOT` ile aynı, `super` blok
   hash'i yedekle aynı, `system_dlkm=7561216`, `vendor_dlkm=60719104`, cihaz
   stok 6.6 ile açılıyor ve `uname -r` `6.6.164-4k-g2d6daf0b0524` olmalı.
   Tüm çıktıları kanıt dosyasına ekle.

### 3.7 Resmi LineageOS 24.0 (6.6) tam ROM geri yükleme

**Durum:** Aşağıdaki cihaz adımları resmi LineageOS dodge 24.0 kurulum
sayfasından uyarlanmıştır (`https://wiki.lineageos.org/devices/dodge/install`,
son kontrol 2026-12-20). **Bu cihazda hiçbiri denenmedi.** `[Resmi wiki]`
resmi adımı, `[Cihazda denenmedi]` bu cihazda kanıtlanmamış adımı gösterir.
Tüm cihaz komutları ayrı açık onay ister.

**Dosya eşleşmesi:** Resmi LineageOS builds API'sindeki 20261215 build
(`https://download.lineageos.org/api/v2/devices/dodge/builds`) altı kurulum
dosyası (`boot.img`, `dtbo.img`, `init_boot.img`, `vbmeta.img`,
`vendor_boot.img`, `recovery.img`) §2'deki tablodaki SHA256 değerleriyle
birebir eşleşir (2026-12-20 kontrol). Dönüş paketindeki aynı adlı dosyalar bu
resmi dosyalardır; hash'leri Adım 0'da doğrula.

Resmi indirme sayfasındaki `super_empty.img` bu kurulum akışında kullanılmaz;
`fastboot wipe-super` veya `erase super` çalıştırma.

**Ön koşullar (uygulamadan önce kontrol et):**

- Model tam olarak `CPH2649`, `CPH2653`, `CPH2655` veya `PJZ110` olmalı
  `[Resmi wiki]`. Farklıysa dur.
- Resmi wiki Android 16 stok firmware şartı koyar; bu akış vendor firmware'i
  değiştirmez `[Resmi wiki]`. Firmware sürümü bilinmiyorsa veya değiştiyse
  dur; resmi `fw_update` sayfası ayrı iştir.
- Bootloader açık olmalı. Kapalıysa `fastboot flashing unlock` tüm veriyi
  siler; bu runbook'ta unlock yapılmaz, dur.
- Factory reset tüm kişisel veriyi, şifrelemeyi ve hesapları siler. Google
  hesaplarını önceden kaldır (FRP), kişisel veriyi yedekle `[Cihazda denenmedi]`.
- `system_dlkm` 16 MiB'e büyütüldüyse tam ROM sideload'unun stok boyuta
  (7,561,216) döndürmesi beklenir; bu özel geçiş **cihazda denenmedi**.
  Sideload uzay/metadata hatası verirse 3.6.1 ham `super` yedeğine geç;
  manuel `resize` denemesi yapma `[Cihazda denenmedi]`.

**Adım 0 — Host doğrulaması (cihazsız):**

```bash
R=OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package
ROM=lineage-24.0-20261215-nightly-dodge-signed.zip
py -3 -B kernel/op13/ack-6.18/verify-rollback-set.py --rom-zip "$ROM"
sha256sum "$R"/{boot,dtbo,init_boot,vbmeta,vendor_boot,recovery}.img
```

§2'deki hash'ler ve ZIP hash'i `8125d509...037ad` doğrulanmadan devam etme.

**Yazma öncesi sert kapı (go/no-go):** 3.7 `userdata`'yı siler. Devam etmek
için kişisel yedek ve açık onay şart. Veri kaybını kabul etmiyorsan Adım 1'e
geçme; 3.4 veya 3.6.1 kullan. Onay yoksa hiçbir partition yazılmaz.

**Adım 1 — Bootloader fastboot** `[Cihazda denenmedi]`:

Resmi wiki adımı: cihazı bootloader'a al (`adb -d reboot bootloader` veya
cihaz kapalıyken `Volume Up` + `Volume Down` + `Power`), sonra `fastboot
devices` ile bağlantıyı doğrula. Aşağıdaki `getvar` kontrolleri bu runbook'a
aittir.

```bash
adb -d reboot bootloader
fastboot devices
fastboot getvar is-userspace          # beklenen: no
fastboot getvar current-slot          # kaydet
fastboot getvar unlocked              # beklenen: yes; no ise DUR
```

`getvar unlocked` değişkeni yoksa bootloader ekranındaki kilit durumunu
kontrol et; açık değilse dur. Cihaz fastbootd'deyse önce `fastboot reboot
bootloader` çalıştır ve yeniden `getvar is-userspace` ile `no` değerini
doğrula.

**Adım 2 — Ek partitionları yaz** `[Resmi wiki]` `[Cihazda denenmedi]`:

```bash
fastboot flash boot "$R/boot.img"
fastboot flash dtbo "$R/dtbo.img"
fastboot flash init_boot "$R/init_boot.img"
fastboot flash vbmeta "$R/vbmeta.img"
fastboot flash vendor_boot "$R/vendor_boot.img"
fastboot reboot bootloader
```

`--slot` veya `set_active` kullanma; fastboot varsayılan olarak aktif slotu
hedefler. Bir komut hata verirse devam etme; çıktıyı kaydet ve dur.

**Adım 3 — Lineage Recovery** `[Resmi wiki]` `[Cihazda denenmedi]`:

```bash
fastboot flash recovery "$R/recovery.img"
```

Sonra bootloader menüsünde `Volume` tuşlarıyla `Recovery` seçeneğini seç ve
`Power` ile onayla. LineageOS logosu görünmezse yanlış recovery'dedir; dur ve
recovery'yi yeniden yaz. Resmi akış bootloader menüsünden `Recovery` seçimini
kullanır; `fastboot reboot recovery` bu runbook'ta kullanılmaz.

**Adım 4 — Format data** `[Resmi wiki]` `[Cihazda denenmedi]`:

Recovery'de `Factory Reset` → `Format data / factory reset` → onayla. Bu adım
yazma öncesi sert kapıda onaylanan veri kaybını uygular: şifrelemeyi kaldırır
ve tüm iç veriyi siler. Onay yoksa buraya gelinmemeli.

**Adım 5 — ZIP'i sideload et** `[Resmi wiki]` `[Cihazda denenmedi]`:

Recovery ana menüsünde `Apply update` → `Apply from ADB` seç. Host'ta:

```bash
adb -d sideload "$ROM"
```

- Normal çıktı `Total xfer: 1.00x` olur. Resmi wiki notu: işlem başarılı olsa
  bile %47'de `adb: failed to read command: Success`, `... No error` veya
  `... Undefined error: 0` görülebilir; cihaz ekranındaki tamamlanma mesajını
  kontrol et.
- İmza doğrulaması başarısızsa dur; doğrulamayı atlama; ZIP hash'ini 2.2'ye
  göre tekrar kontrol et.
- Add-on yoksa “Reboot to recovery required to install add-ons” sorusuna `No`
  seç.
- Sideload hata verirse reboot etme; 3.6.1 ham `super` yedeğine geç; yoksa dur
  ve çıktıyı kaydet.

**Adım 6 — İlk açılış** `[Resmi wiki]` `[Cihazda denenmedi]`:

Recovery'de sol üstteki geri okunu seç, sonra `Reboot system now` seç. İlk
açılış 15 dakikaya kadar sürebilir; sabırla bekle, döngüdeyse yeniden başlatma.

**Adım 7 — Doğrulama** `[Cihazda denenmedi]`:

```bash
adb devices
adb shell getprop ro.product.model   # resmi model listesi: CPH2649/CPH2653/CPH2655/PJZ110
adb shell uname -r                  # 6.6.164-4k-g2d6daf0b0524
adb shell getprop ro.build.version.incremental
# Ayarlar > Cihaz hakkında: LineageOS 24.0-20261215 (build tarihi 2026-12-15)
# İsteğe bağlı: adb shell getprop ro.lineage.version (boş dönebilir; ana kanıt Ayarlar ekranıdır)
```

- Cihaz açılmıyorsa dur; 3.6.1 ham `super` yedeğini dene; yoksa servis.
- Tam ROM sideload'u A/B slotunu değiştirebilir `[Cihazda denenmedi]`. Bu
durumda slotu zorla geri değiştirme; yeni aktif slotta stok 6.6 açıldığını
doğrula. Mantıksal/fiziksel geri dönüşte (3.4/3.5/3.6.1) `current-slot`
başlangıçtaki `SLOT` ile aynı kalmalı.
- İlk fırsatta fastbootd'de `partition-size` değerlerini oku:
  `system_dlkm=7561216`, `vendor_dlkm=60719104`; farklıysa dur.
- Başarılıysa tüm çıktıları kanıt dosyasına ekle.

## 4. Kısa test sırası ve kanıtlar

| Aşama | Ne yapılır | Kapı |
|---|---|---|
| A | Host doğrulaması, yedek seti, salt-okunur cihaz envanteri (slot, `uname -r`, build, model/`compatible`, varyant 23821/23893 T0/standart) | Hash/AVB tam; `super` yedeği tamam; cihaz yazılmadı |
| B | İlk 6.18 açılışı: yalnız `boot`, `vendor_boot`, `dtbo` | ADB açılır; `uname -r` doğru; kritik `dmesg` hatası yok; gerekiyorsa 6.6'ya dön |
| C | `vendor-modules` + `msm_drm.ko` check-only | 12 modül/vermagic/CRC/ön koşul sonucu kaydedilir; `--load` ayrı onay |
| D | `system_dlkm` resize + DLKM/vbmeta flaş | AVB kabul, mount, `/proc/modules`, FEC testi; hata halinde geri dönüş |

Her aşamada kaydet: komut çıktıları, `getvar`/slot/slot adı seçimi, paket imaj
SHA256, `super.img` boyut/SHA256 ve harici kopya yolu, tam ROM yerel SHA256 +
payload manifest doğrulaması, `uname -r`, `/proc/modules`, `dmesg`,
`pstore`/ramoops, `avbtool` çıktıları.
Aynı başarısız imajı tekrar tekrar deneme; hata kanıtını alıp dur. Bu runbook
hazırlanırken cihaza hiçbir komut gönderilmedi ve hiçbir partition yazılmadı.

## 5. Host ön kontrolü (tek komut, cihazsız)

Bu komut cihaza bağlanmadan paketleri, 6.6 ROM ZIP'ini, disk alanını ve
`adb`/`fastboot` araçlarını denetler; sonucu kanıt dosyasına yazar. `adb
devices` veya `fastboot devices` çalıştırmaz; cihaz envanteri ayrı onaylı
Aşama A'dır.

```bash
py -3 -B kernel/op13/ack-6.18/host-precheck.py
```

Kontroller:

- Test paketi: 3 imajın boyut/SHA256 değeri + `.freebuff/verify_test_package.py`.
- DLKM paketi: 4 imajın boyut/SHA256 değeri + `.freebuff/verify_dlkm_package.py`.
- Dönüş paketi: manifest sha256 `4d2e97db...ff1`, 10 imaj/README dosya seti +
  `verify-rollback-set.py --rom-zip`.
- 6.6 ROM ZIP'i: 3,191,272,844 bayt, sha256 `8125d509...037ad`, payload
  manifest ve metadata hash doğrulaması.
- Boş alan: varsayılan olarak çalışma kökünün diski; en az 14 GiB
  (15,032,385,536 bayt). Yedek başka diske alınacaksa `--backup-dir` ver.
- Araçlar: `adb` ve `fastboot` PATH'te bulunmalı ve `--version` başarılı
  olmalı. PATH dışında bir kopya (Android SDK veya ortak `platform-tools`
  klasöründe) bulunursa FAIL verir ve dizini PATH'e eklemeyi söyler; çünkü
  runbook komutları `adb`/`fastboot` adını kullanır. Git Bash'te örneğin:
  `export PATH="$PATH:/c/platform-tools"`.
- Kanıt: varsayılan
  `host-precheck-evidence/host-precheck-<UTC-zaman>.txt`. İstenirse:

```bash
py -3 -B kernel/op13/ack-6.18/host-precheck.py \
  --backup-dir D:/phone-backup \
  --evidence host-precheck-evidence/cihaz-oncesi.txt
```

Çıkış kodu: tüm kontroller geçerse `0` (uyarı olabilir), herhangi bir kontrol
FAIL olursa `1`; kanıt dosyası hata durumunda da yazılır. `/c/platform-tools`
Git Bash oturumunda PATH'te değilse önce `export PATH="$PATH:/c/platform-tools"`
çalıştır; kalıcı Windows PATH ayarı da yapılabilir. `--adb` ve `--fastboot`
yalnızca tam yol istendiğinde kullanılır; araç yine PATH'te olmalıdır.
