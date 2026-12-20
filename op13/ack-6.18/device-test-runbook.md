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
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/` | stok 6.6 OTA `lineage-24.0-20261215-nightly-dodge-signed.zip`; manifest sha256 `0948d86f...` | 10/10 imaj OTA manifest hash'i + AVB doğrulaması; manifest sha256 `6ccb976e3dda63600fd343afaeb17177bdd54713a4ebc6165494fab815d4d2a3` |

Cihaza yazmadan önce host'ta tekrar çalıştır:

```bash
sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/{boot,vendor_boot,dtbo}.img
sha256sum OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/{system_dlkm,vendor_dlkm,vbmeta_system,vbmeta_vendor}.img
py -3 -B -c "import hashlib,json,pathlib; p=pathlib.Path('OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package'); m=json.loads((p/'manifest.json').read_text()); assert all((p/v['file']).stat().st_size==v['size'] and hashlib.sha256((p/v['file']).read_bytes()).hexdigest()==v['sha256'] for v in m['images'].values()); print('ROLLBACK SET OK')"
py -3 -B .freebuff/verify_test_package.py
py -3 -B .freebuff/verify_dlkm_package.py
```

Son komut yerelde `fec` yoksa parite byte kontrolünü atlar; CI logunda
`FEC parity bytes verified` ve `VERIFY DLKM OK` vardır. `avbtool verify_image`
ile paket imzalarını ayrıca doğrula.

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
birebir eşleştirildi; AVB kontrolleri host'ta geçti.

| Partition | Dosya | Boyut | SHA256 | AVB doğrulaması |
|---|---|---:|---|---|
| `boot` | `boot.img` | 100663296 | `dd1d588397240bf26aabaac480f7caee859de03d62591d8dd5f9549efe8b6234` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `vendor_boot` | `vendor_boot.img` | 100663296 | `38bd6ca81be3a0e78fc72abad241c62a8243974e9c62161ece21084f85b6b84d` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `dtbo` | `dtbo.img` | 25165824 | `b8cb59e1fe24336efa2eff9c20dfe86daef9da13f1fbc85f609ae793a070fb8d` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `recovery` | `recovery.img` | 104857600 | `41adbabdeeabdd79cd9f0280c175d97cb75a37067ff5fe41ba7a8e1f32a4986a` | `verify_image --key testkey` OK; `SHA256_RSA4096`, rollback `1796083200`, flags 0 |
| `init_boot` | `init_boot.img` | 8388608 | `58ac917b909c1a63bba9456131acf1106ce296a60f1dd915dc481b4e44c76887` | `verify_image` OK; footer `NONE`, image 2,867,200 bayt; ana `vbmeta` hash descriptor'ı (salt + imaj) eşleşti |
| `vbmeta` | `vbmeta.img` | 12288 | `590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28` | RSA `SHA256_RSA4096` testkey imzası OK; rollback 0, flags 3; chain: boot 4, dtbo 3, recovery 1, vbmeta_system 2, vbmeta_vendor 5, vendor_boot 6; tüm chain anahtarları testkey SHA1 `2597c218aae470a130f61162feaae70afd97f011` |
| `vbmeta_system` | `vbmeta_system.img` | 8192 | `566c13d7263172943a916ea95494c7d23d1f2566e3864764718998b1ba18c795` | RSA `SHA256_RSA4096` testkey imzası OK; rollback `1796083200`, flags 0; 17 descriptor |
| `vbmeta_vendor` | `vbmeta_vendor.img` | 4096 | `6e9b857c4051461f363293424815983f1b2adc50de4f80eb3e8024e34b615f87` | RSA `SHA256_RSA4096` testkey imzası OK; rollback `1796083200`, flags 0; 10 descriptor |
| `system_dlkm` | `system_dlkm.img` | 7561216 | `00836a4e6a96cac9536f5821f4f0c5d6457cb7a63a13cb9fb62aadd0eab48b3b` | `verify_image` OK; footer `NONE`, sha256 hashtree, FEC roots 2 |
| `vendor_dlkm` | `vendor_dlkm.img` | 60719104 | `51c7873f338d0c3bdf42cf582c3609af522ce1ed63076a40fdb572976b5318e0` | `verify_image` OK; footer `NONE`, sha256 hashtree, FEC roots 2 |

Doğrulama durumu ve açık kalanlar:

- **Host seti tamam:** 10/10 stok imaj hash ve AVB kontrolünden geçti;
  `manifest.json` sha256
  `6ccb976e3dda63600fd343afaeb17177bdd54713a4ebc6165494fab815d4d2a3`.
  Bu set cihaza yüklenmedi.
- **Eksik: ham `super.img` yedeği.** OTA payload'ı `super`'u tek imaj olarak
  vermez (mantıksal partition'lar ayrı gelir). Aşama D öncesinde cihazdan
  salt-okunur ham `super` yedeği alınmalı; beklenen boyut 13,329,498,112
  bayt. Yedeğin SHA256 değerini kaydet ve cihaz dışına kopyala. Bu yedek
  alınmadan `device_test_ready=false`; aşama D'ye başlanmaz.
- **Tam 6.6 ROM ZIP'i:** URL HEAD `200`, boyut 3,191,272,844 bayt; tam ZIP
  yerel olarak indirilmediği için SHA256 doğrulanmadı ve geri yükleme yolu
  cihazda denenmedi. İndirilirse SHA256 kaydet; yedekleme/geri yükleme
  yöntemini (Lineage recovery/fastbootd) önceden yazılı hale getir.
- **`userdata`:** Paketler `userdata`'ya dokunmaz; yine de cihaz testi
  öncesinde kişisel veriler ayrıca yedeklenir.
- `vbmeta_system`/`vbmeta_vendor` descriptor'larındaki büyük mantıksal
  imajlar (`system`, `product`, `vendor` vb.) bu sette yoktur; bunların
  doğrulaması OTA manifest hash'i ve `vbmeta` imza/descriptor kontrolüyle
  sınırlıdır. Tam ROM'dan geri dönüş bu imajları da kapsar.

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

### Aşama D öncesi zorunlu kapılar

1. Host doğrulaması: test, DLKM ve dönüş paketleri hash + AVB kontrollerinden
   geçmiş olmalı; `system_dlkm` yeni imaj 16,777,216 bayt doğrulanmalı.
2. Aşama B (ilk 6.18 açılışı, yalnız boot/vendor_boot/dtbo) ve aşama C
   (modül check-only) başarıyla tamamlanmış olmalı. `init_boot`, ana `vbmeta`,
   `vbmeta_system`, `vbmeta_vendor`, DLKM ve `super` bu aşamalarda stok kalır.
3. Cihazdan salt-okunur `super` yedeği alınmış, SHA256'sı kaydedilmiş ve
   cihaz dışına kopyalanmış olmalı. Tam 6.6 ROM geri yükleme yolu yazılı
   olmalı.
4. Ayrı açık onay, yeterli batarya ve güvenilir USB bağlantısı olmalı.
   Bilinmeyen imza veya boyut uyuşmazlığında flaşlama durur.

### Aşama D: resize ve DLKM flaş sırası (yalnız açık onayla)

Bu komutlar bu hazırlıkta çalıştırılmadı. Değişkenleri kendi mutlak yollarınla
doldur: `DLKM=OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package`.

```bash
# Bootloader fastboot'tan fastbootd'ye geç ve mevcut durumu oku
fastboot reboot fastboot
fastboot getvar is-userspace                 # beklenen: yes
fastboot getvar current-slot                 # kaydet; slot değiştirme
fastboot getvar is-logical:system_dlkm       # beklenen: yes
fastboot getvar is-logical:vendor_dlkm       # beklenen: yes
fastboot getvar partition-size:system_dlkm   # beklenen: 7561216 (stok)
fastboot getvar partition-size:vendor_dlkm   # beklenen: 60719104
# Varsa lpdump/logical partition metadata çıktısını kaydet; serbest alanı doğrula

# Boyut uyuşuyorsa ve yedekler tamamsa:
fastboot resize-logical-partition system_dlkm 16777216
fastboot getvar partition-size:system_dlkm   # beklenen: 16777216

# Hemen ardından dört imajı sırayla yaz; arada reboot etme:
fastboot flash system_dlkm "$DLKM/system_dlkm.img"
fastboot flash vendor_dlkm "$DLKM/vendor_dlkm.img"
fastboot flash vbmeta_system "$DLKM/vbmeta_system.img"
fastboot flash vbmeta_vendor "$DLKM/vbmeta_vendor.img"

# Flaş sonrası durumu kaydet:
fastboot getvar partition-size:system_dlkm
fastboot getvar partition-size:vendor_dlkm
fastboot getvar current-slot
```

- Bu aşamada `boot`, `vendor_boot`, `dtbo`, `recovery`, `init_boot` ve ana
  `vbmeta` flaşlanmaz. Komutlardan biri hata verirse dur; reboot etme.
- `resize-logical-partition` desteklenmiyorsa veya hata verirse başka araçla
  zorlama; çıktıyı kaydet ve yedekten geri dönüş planına geç.
- Flaşlar tamamlandıktan sonra normal reboot et. Başarı kapısı: cihaz açılır,
  `uname -r` tam `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty` olur, `dmesg`'de
  AVB/dm-verity hatası yoktur, `/system_dlkm` ve `/vendor_dlkm` mount edilir,
  `/proc/modules` içinde beklenen system modülleri yüklenir. Başarısızlıkta
  dur, `pstore`/`dmesg` kaydını al ve aşağıdaki geri dönüşü uygula.

### Aşama D geri dönüşü (fastbootd erişilebilirse)

Önce mantıksal partition'ları stok boyut ve içeriğe döndür; reboot etme:

```bash
fastboot getvar current-slot
fastboot resize-logical-partition system_dlkm 7561216
fastboot getvar partition-size:system_dlkm   # beklenen: 7561216
fastboot flash system_dlkm OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/system_dlkm.img
fastboot flash vendor_dlkm OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vendor_dlkm.img
fastboot flash vbmeta_system OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta_system.img
fastboot flash vbmeta_vendor OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta_vendor.img
fastboot getvar partition-size:system_dlkm
fastboot getvar partition-size:vendor_dlkm
```

- Önce küçültme başarısızsa stok imajı 16 MiB partition'a körlemesine yazma;
  dur ve `super` yedeği / tam 6.6 ROM geri dönüşüne geç.
- Stok `system_dlkm` 7,561,216 ve `vendor_dlkm` 60,719,104 bayt olmalı.

### Fiziksel partition geri dönüşü (aşama B'de değiştirildiyse, bootloader fastboot)

```bash
fastboot getvar current-slot
fastboot flash boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/boot.img
fastboot flash vendor_boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vendor_boot.img
fastboot flash dtbo OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/dtbo.img
# Yalnız değiştirilmişse; paketler bu ikisini değiştirmez:
fastboot flash init_boot OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/init_boot.img
fastboot flash vbmeta OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/vbmeta.img
```

`recovery.img` yalnız değiştirilmişse aynı şekilde geri yazılır. Slot
değiştirme veya `--slot` zorlaması yapma; aktif slotu kaydet.

### `super` veya tam ROM geri dönüşü (son çare)

- Mantıksal metadata bozulduysa veya fastbootd'ye girilemiyorsa, cihazdan
  alınmış doğrulanmış ham `super` yedeğini geri yükle; komut/yöntem cihaz
  durumuna göre önceden yazılmalı ve yedek SHA256'sı doğrulanmalıdır.
- Alternatif: bilinen iyi 6.6 LineageOS ROM'u (`lineage-24.0-20261215`)
  resmi recovery/OTA yöntemiyle yeniden yükle. Bu yol cihazda henüz test
  edilmedi; yazma öncesi doğrulanmalıdır.

## 4. Kısa test sırası ve kanıtlar

| Aşama | Ne yapılır | Kapı |
|---|---|---|
| A | Host doğrulaması, yedek seti, salt-okunur cihaz envanteri (slot, `uname -r`, build, model/`compatible`, varyant 23821/23893 T0/standart) | Hash/AVB tam; `super` yedeği tamam; cihaz yazılmadı |
| B | İlk 6.18 açılışı: yalnız `boot`, `vendor_boot`, `dtbo` | ADB açılır; `uname -r` doğru; kritik `dmesg` hatası yok; gerekiyorsa 6.6'ya dön |
| C | `vendor-modules` + `msm_drm.ko` check-only | 12 modül/vermagic/CRC/ön koşul sonucu kaydedilir; `--load` ayrı onay |
| D | Ya da `system_dlkm` resize + DLKM/vbmeta flaş | AVB kabul, mount, `/proc/modules`, FEC testi; hata halinde geri dönüş |

Her aşamada kaydet: komut çıktıları, `getvar`/slot, paket imaj SHA256,
`uname -r`, `/proc/modules`, `dmesg`, `pstore`/ramoops, `avbtool` çıktıları.
Aynı başarısız imajı tekrar tekrar deneme; hata kanıtını alıp dur. Bu runbook
hazırlanırken cihaza hiçbir komut gönderilmedi ve hiçbir partition yazılmadı.
