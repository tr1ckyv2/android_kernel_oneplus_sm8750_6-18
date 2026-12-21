# OnePlus 13 (dodge) 6.18 cihaz test runbook'u

Bu runbook cihaza dokunmadan hazırlandı; hazırlık sırasında cihaza hiçbir
komut gönderilmedi. Tek uygulama kaynağıdır; arka plan ve analiz için
`op13/ack-6.18/device-test-plan.md` kullanılır. Cihazlı adımların her biri
ayrı açık onay ve tam yedek ister. AVB stok baseline kabul edilir (resmî
LineageOS vbmeta `flags=3` + bootloader `vbmeta.digest`/`veritymode`
sağlamaz; §3.0). Test sırasında AVB/verification ek olarak kapatılmaz; ana
`vbmeta` ve `init_boot` bu testlerde değiştirilmez.

## 1. Aday paketler ve host doğrulaması

| Paket | Kaynak | Host doğrulaması |
|---|---|---|
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/` | aosp-boot run `50657632135`, commit `a8624a1e5` | `.freebuff/verify_test_package.py` → `VERIFY OK` |
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/` | dlkm-fec run `50681262232`, commit `a8624a1e5`; girdiler `inputs.lock.json` (sha256 `4cc7ebfc...`) | CI `--require-fec-parity` → `VERIFY DLKM OK`; yerel doğrulama geçti (yerel `fec` yok, parite byte kontrolü CI'da) |
| `OnePlus13-dodge-ACK-6.18-a8624a1e5-rollback-package/` | stok 6.6 OTA `lineage-24.0-20261215-nightly-dodge-signed.zip`; OTA manifest sha256 `0948d86f...` | 10/10 imaj hash + AVB kapsamı geçti; `verify-rollback-set.py --rom-zip ...` OK; manifest sha256 `65afeef583c63278db67e8f4ceae8568532a95c8d160473f4d96eb8735a942c4` |

Cihaza yazmadan önce çalışma kökünde tek komutla host ön kontrolünü
çalıştır (`adb`/`fastboot` sürümü, boş alan ve kanıt dosyası dahil; ölçülen
`super` 15,354,134,528 bayt olduğu için yedekte en az 16 GiB boş alan gerekir;
host ön kontrolü bu 16 GiB eşiğini arar):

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
  `65afeef583c63278db67e8f4ceae8568532a95c8d160473f4d96eb8735a942c4`.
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
- **Ham `super.img` yedeği (2026-12-21):** `D:/phone-backup/super-stock-6.6.img`,
  `15354134528` bayt, SHA256
  `5431b5901c1605be9ea42dcef9f2dffaeb0ba1c6f50a62ed193ad20328e79b12`;
  cihaz SHA256 aynı, host precheck PASS. OTA payload'ı `super`'u tek imaj
  olarak vermez; Aşama A'da ölçülen boyut 15,354,134,528 bayttır (derleme
  referansı 13,329,498,112; fark +2,024,636,416 bayt, §3.0). Yöntem ve
  geri yükleme aşağıda. Aşama D'ye başlamak için §3.1 kapıları ve ayrı açık
  onay gerekir.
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

Yedek, cihazda henüz hiçbir yazma yapılmadan önce alınır. Aşama A'da ölçülen
`super` partition boyutu **15,354,134,528 bayttır** (14.30 GiB; derleme
referansı 13,329,498,112 bayttı, fark +2,024,636,416 bayt). PC'de en az 16 GiB
(17,179,869,184 bayt) boş yer bırak; `super.img` bu ölçülen boyutta olur.
Önce A yöntemini dene; cihaz desteklemiyorsa B'ye geç.

A) fastbootd `fetch` (cihaz destekliyorsa):

```bash
fastboot reboot fastboot
fastboot getvar is-userspace              # beklenen: yes
fastboot getvar partition-size:super      # 15354134528 (0x3932D8000; Aşama A ölçümü)
fastboot getvar max-fetch-size            # komut yoksa veya fetch desteklenmiyorsa B'ye geç
fastboot fetch super super.img
```

`Device does not support fetch command` hatası normal olabilir; bu durumda
B'yi kullan.

B) 6.6 Android'de root ADB veya Lineage recovery root kabuğu:

```bash
adb devices
# Android'de root:
adb shell 'su -c "blockdev --getsize64 /dev/block/by-name/super"'   # 15354134528
adb shell 'su -c "sha256sum /dev/block/by-name/super"'              # cihaz hash'ini kaydet
adb exec-out "su -c 'cat /dev/block/by-name/super'" > super.img
# Recovery root kabuğunda su gerekmez:
# adb exec-out 'cat /dev/block/by-name/super' > super.img
```

Yedek doğrulaması (cihaz dışına kopyalamadan önce):

```bash
stat -c %s super.img                  # 15354134528 (macOS: stat -f %z)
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
`vbmeta_system.img` 8192 ve `vbmeta_vendor.img` 4096 bayttır; cihazdaki
partition kapasiteleri üç vbmeta partition'ında da 65,536 bayttır (bkz. 3.0).

### 3.0 Aşama A cihaz ölçümü (2026-12-20, salt-okunur)

Kaynak kanıtlar: `stage-a-evidence/20261220T225807Z/` (normal sistem) ve
`stage-a-evidence/recovery-20261220T231641Z/` (recovery). Cihaza hiçbir
partition yazılmadı.

Ölçülen cihaz: model `PJZ110`, cihaz kodu `OP5D0DL1`, proje `23821`, model
`Qualcomm Technologies, Inc. Sun MTP,dodge` (standart; T0 değil), slot `a`,
LineageOS `24.0-20261215-NIGHTLY-dodge`, kernel
`6.6.164-4k-g2d6daf0b0524`, bootloader `unlocked: yes`, `secure: yes`.
fastbootd'de mantıksal partition'lar yalnız slot ekli adlarla bulundu:
`system_dlkm_a` ve `vendor_dlkm_a` (`is-logical: yes`); eklsiz adlar
`Partition not found` verdi. Dinamik grup `oneplus_dynamic_partitions_a`,
üst sınır `13,325,303,808` bayt; `super-partition-name: super`.

**Fiziksel partition ölçümleri:**

| Partition | Ölçülen kapasite (bayt) | Derleme/plan referansı (bayt) | Karar |
|---|---:|---:|---|
| `super` | 15,354,134,528 (`0x3932D8000`) | 13,329,498,112 | kabul; fiziksel baseline (fark +2,024,636,416) |
| `boot_a` / `vendor_boot_a` | 100,663,296 | 100,663,296 | eşleşti |
| `init_boot_a` | 8,388,608 | 8,388,608 | eşleşti |
| `dtbo_a` | 25,165,824 | 25,165,824 | eşleşti |
| `recovery_a` | 104,857,600 | 104,857,600 | eşleşti |
| `vbmeta_a` | 65,536 | 12,288 (imaj) | kabul; kapasite > imaj |
| `vbmeta_system_a` | 65,536 | 8,192 (imaj) | kabul; kapasite > imaj |
| `vbmeta_vendor_a` | 65,536 | 4,096 (imaj) | kabul; kapasite > imaj |
| `userdata` | 491,767,689,216 | 233,871,900,672 | kabul; 512 GB fiziksel baseline |

`vbmeta*` satırlarındaki referans değerler imaj dosya boyutudur; cihaz
partition kapasitesi üçünde de 65,536 bayttır ve imajlar sığar. `userdata`
farkı 512 GB cihaz ile 256 GB derleme referansı arasındaki farktır; paketler
`userdata`'ya dokunmaz. **Fiziksel boyut kararı (2026-12-20):** Bu cihaz için
fiziksel kapasite baseline'ı Stage A ölçümüdür (`super` 15,354,134,528,
`vbmeta*` 65,536, `userdata` 491,767,689,216); derleme/plan değerleri build
referansıdır. Mantıksal partition boyutları, grup üst sınırı ve boş alan
planla eşleştiği için bu fark yazma blokajı değildir; partition tablosu
değiştirilmez. `super.img` yedeği ölçülen 15,354,134,528 bayt için alınır.

**Mantıksal partition ölçümleri (lpdump, slot `a`):**

| Mantıksal partition | Ölçülen = plan (bayt) | Durum |
|---|---:|---|
| `odm_a` | 2,500,194,304 | eşleşti |
| `product_a` | 2,563,067,904 | eşleşti |
| `system_a` | 1,090,596,864 | eşleşti |
| `system_dlkm_a` | 7,561,216 | eşleşti |
| `system_ext_a` | 635,969,536 | eşleşti |
| `vendor_a` | 359,313,408 | eşleşti |
| `vendor_dlkm_a` | 60,719,104 | eşleşti |

Mantıksal toplam `7,217,422,336`; grup üst sınırı `13,325,303,808`; stok boş
alan `6,107,881,472`; resize sonrası (`system_dlkm` 16,777,216) kalan boş alan
`6,098,665,472` bayt. **Mantıksal boyutların tamamı, grup üst sınırı ve boş
alan planla birebir eşleşiyor.** Fiziksel `super` 2,024,636,416 bayt daha
büyük olsa da dinamik grup sınırı ve boş alan değişmiyor; resize hesabı
aynı kalıyor.

**AVB/verification bulgusu (normal boot ve recovery'de doğrulandı):**

- Bootloader iki modda da `verifiedbootstate=orange`, `unlocked: yes`,
  `secure: yes`, `ro.boot.avb_version=1.4` veriyor; ancak
  `androidboot.vbmeta.digest` ve `androidboot.veritymode` bootconfig'de,
  kernel komut satırında ve `/proc/device-tree/chosen/bootargs` içinde yok.
  `ro.boot.vbmeta.digest`, `ro.boot.veritymode` ve
  `ro.boot.vbmeta.device_state` property'leri boş.
- Cihazdaki `vbmeta_a` (ilk 12288 bayt), `vbmeta_system_a` (ilk 8192) ve
  `vbmeta_vendor_a` (ilk 4096) SHA256 değerleri rollback/OTA paketiyle aynı:
  `590dc2eb...114f28`, `566c13d7...18c795`, `6e9b857c...615f87`. Yani bu
  imajlar test tarafından değiştirilmedi. `vbmeta_a` `Flags=3` (bit0
  `HASHTREE_DISABLED` + bit1 `VERIFICATION_DISABLED`); `vbmeta_system_a` ve
  `vbmeta_vendor_a` `Flags=0`; chain descriptor flags `0`.
- `fstab.default` ve recovery fstab'ı mantıksal partition'larda
  `avb=vbmeta_system` / `avb=vbmeta_vendor`, boot/init_boot/vendor_boot/dtbo/
  recovery için `avb=vbmeta` istiyor. Buna rağmen normal boot `dmesg` ve
  recovery `dmesg` aynı hatayı veriyor:
  `[libfs_avb] Invalid hash size:`, `Failed to verify vbmeta digest`,
  `Returning avb_handle with status: VerificationDisabled`.
- Normal boot'ta ardından `/system`, `/system_ext`, `/product`, `/vendor`,
  `/vendor_dlkm`, `/system_dlkm`, `/odm` için `AVB HASHTREE disabled` yazıyor;
  bu partition'lar dm-verity olmadan bağlanıyor. Recovery mantıksal
  partition'ları mount etmiyor; recovery fstab'ı yine AVB istiyor.
  `/cache/recovery` recovery'de yok; `/tmp/recovery.log` ek AVB bilgisi
  içermiyor.
- **Neden kapalı:** İki katman var. (1) Ana `vbmeta_a` imajı `flags=3` ile
  hashtree ve verification disable bayraklarını taşıyor (bu, mevcut
  OTA/rollback imajıyla aynı). (2) Bootloader vbmeta özetini (`vbmeta.digest`)
  ve verity modunu (`veritymode`) sağlamıyor; `libfs_avb` özeti
  doğrulayamadığı için `VerificationDisabled` dönüyor ve HASHTREE'yi
  kapatıyor.
- **Karar (2026-12-20):** Çalışan sistemde ve recovery'de AVB/verification
  fiilen kapalı; bu durum resmî LineageOS `dodge` derlemesi (`vbmeta`
  `flags=3`) ve OnePlus bootloader'ının `vbmeta.digest`/`veritymode`
  sağlamamasından gelir, test paketinden değil. **AVB stok baseline olarak
  kabul edildi; bu iki konu artık yazma blokajı değildir.** Test sırasında
  AVB/verification ek olarak kapatılmaz; ana `vbmeta_a` stok SHA256 ve
  `flags=3` ile sabit kalır; ana `vbmeta` ve `init_boot` flaşlanmaz.
  `vbmeta_system`/`vbmeta_vendor` Aşama B/C'de stok kalır; Aşama D'de yalnız
  doğrulanmış DLKM test imajlarıyla değişir (aynı testkey, `flags=0`, geçerli
  AVB imzası/footer, stok descriptor/FEC uyumu). Tüm test imajları geçerli
  AVB imzası/footer'ı ve `flags=0` taşır. Stok baseline `dmesg` satırları
  `[libfs_avb] Invalid hash size:`, `Failed to verify vbmeta digest`,
  `VerificationDisabled` ve `AVB HASHTREE disabled` satırlarıdır; bunların
  dışındaki yeni AVB/dm-verity hatası veya mount hatası durdurur.
  Kanıt: `stage-a-evidence/20261220T225807Z/` ve
  `stage-a-evidence/recovery-20261220T231641Z/`.

Stok dinamik partition geometrisi (BoardConfig + OTA payload manifesti):

| Değer | Bayt |
|---|---:|
| Derleme/plan referansı `super` partition boyutu | 13,329,498,112 |
| Cihazda ölçülen `super` partition boyutu (3.0) | 15,354,134,528 |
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

Sonuç: Aşama A ölçümünde mantıksal boyutlar, grup üst sınırı ve boş alan
planla birebir eşleşti; resize rahatça sığar (`fits=true`, kalan ~5.68 GiB).
Fiziksel `super` derleme referansından 2,024,636,416 bayt büyüktür; bu Stage A
fiziksel baseline'ı olarak kabul edildi. Dinamik grup üst sınırı ve boş alan
değişmediği için resize hesabı aynıdır. AVB stok baseline kabul edildi. Bu
iki konu yazma blokajı değildir; resize veya flaş yine de ayrı açık onay,
doğrulanmış `super` yedeği ve §3.1 kapıları ister.

### 3.1 Aşama D öncesi zorunlu kapılar

1. Host ön kontrolü (§5 tek komut): test, DLKM ve dönüş paketleri hash + AVB
   kontrollerinden geçmiş, 6.6 ROM ZIP'i doğrulanmış, **en az 16 GiB
   (17,179,869,184 bayt) boş alan** (ölçülen `super` 15,354,134,528 bayt;
   §2.1) ve `adb`/`fastboot` araçları hazır olmalı; `system_dlkm` yeni imaj
   16,777,216 bayt doğrulanmalı. `host-precheck.py` en az 16 GiB
   (17,179,869,184 bayt) boş alanı ve ölçülen `super` boyutunu zorunlu tutar.
2. Aşama B (ilk 6.18 açılışı, yalnız boot/vendor_boot/dtbo) ve aşama C
   (modül check-only) başarıyla tamamlanmış olmalı. `init_boot`, ana `vbmeta`,
   `vbmeta_system`, `vbmeta_vendor`, DLKM ve `super` bu aşamalarda stok kalır.
3. Cihazdan salt-okunur `super` yedeği alınmış, SHA256'sı kaydedilmiş ve
   cihaz dışına kopyalanmış olmalı. Tam 6.6 ROM kökte ve SHA256'sı
   doğrulanmış olmalı; geri yükleme adımları yazılı olmalı. Bu kapı
   kapanmadan D'ye girilmez.
4. Ayrı açık onay, yeterli batarya ve güvenilir USB bağlantısı olmalı.
   Bilinmeyen imza veya mantıksal/ölçülen baseline dışı boyut
   uyuşmazlığında flaşlama durur.
5. AVB stok baseline korunmalı: ana `vbmeta_a` stok OTA/rollback SHA256 ve
   `flags=3` ile aynı kalmalı; ana `vbmeta` ve `init_boot` flaşlanmamalı.
   `vbmeta_system_a`/`vbmeta_vendor_a` Aşama B/C'de stok OTA/rollback
   SHA256 ile aynı kalmalı; Aşama D'de yalnız doğrulanmış DLKM test
   imajlarıyla değişmeli (aynı testkey, `flags=0`, geçerli AVB footer/imza,
   stok descriptor/FEC uyumu). Tüm test imajları `flags=0` taşımalı ve test
   sırasında `disable` bayrağı eklenmemeli. Stokta AVB'nin kapalı olması
   (LineageOS `flags=3` + bootloader `vbmeta.digest`/`veritymode` yok) kabul
   edilmiş baseline'dır (3.0); yeni AVB hatası veya bu baseline'dan sapma
   durdurur.

### 3.2 fastbootd ön kontrolü ve slot adı tespiti (salt-okunur)

```bash
fastboot reboot fastboot
fastboot getvar is-userspace            # beklenen: yes
fastboot getvar current-slot            # SLOT: a veya b; kaydet
fastboot getvar slot-count
fastboot getvar super-partition-name
fastboot getvar partition-size:super    # 15354134528 (0x3932D8000; Aşama A ölçümü)

SLOT=$(fastboot getvar current-slot 2>&1 | tr -d '\r' | sed -n 's/^current-slot: *//p')
echo "SLOT=$SLOT (a veya b olmalı)"

for p in odm product system system_dlkm system_ext vendor vendor_dlkm; do
  echo "== $p"
  fastboot getvar "has-slot:$p" 2>&1
  fastboot getvar "is-logical:$p" 2>&1
  fastboot getvar "partition-size:$p" 2>&1
  echo "== ${p}_${SLOT}"
  fastboot getvar "is-logical:${p}_${SLOT}" 2>&1
  fastboot getvar "partition-size:${p}_${SLOT}" 2>&1
done

for p in vbmeta_system vbmeta_vendor; do
  echo "== $p"
  fastboot getvar "has-slot:$p" 2>&1
  fastboot getvar "is-logical:$p" 2>&1
  fastboot getvar "partition-size:$p" 2>&1
  echo "== ${p}_${SLOT}"
  fastboot getvar "is-logical:${p}_${SLOT}" 2>&1
  fastboot getvar "partition-size:${p}_${SLOT}" 2>&1
done
# Cihazda erişilebilirse salt-okunur `lpdump` çıktısını da kaydet.
```

- `SLOT` boş veya `a`/`b` dışıysa dur. `SLOT` değerini `current-slot`
  çıktısından al. Bazı fastbootd sürümleri
  mantıksal partition'ları slot ekli adla (`system_dlkm_a`) saklar ve
  `resize-logical-partition` için bu adı ister; AOSP uyumluluk testi
  `slot-count > 0` iken eki ekler. Bazıları eklsiz adı kabul eder.
- `is-logical` yanıtı `yes` olan ve beklenen stok boyutu veren adı seç:
  eklsiz ad `yes` ise `SYS=system_dlkm`, `VEN=vendor_dlkm`; yalnız slot ekli
  ad `yes` ise `SYS=system_dlkm_$SLOT`, `VEN=vendor_dlkm_$SLOT`. İkisi de
  `yes` ise slot ekli adı kullan. Seçilen adları ve tüm çıktıları kaydet.
- `partition-size` değerleri `system_dlkm` için `7561216`, `vendor_dlkm`
  için `60719104` ve `super` için Aşama A ölçümü `15354134528` değilse DUR;
  resize yapma. Derleme referansı `13329498112`dir; bu cihazın Stage A fiziksel
  baseline'ı `15354134528` olduğundan ölçülen değer kullanılır. Değerler hex
  gelirse ondalık karşılığıyla karşılaştır.
- Aşama A'da fastbootd eklsiz mantıksal adları (`system_dlkm`, `vendor_dlkm`
  vb.) `Partition not found` ile reddetti; `system_dlkm_a` ve `vendor_dlkm_a`
  `is-logical: yes` ve stok boyutlarını verdi. `SLOT=a` seçildi.
- Aşama A'da `vbmeta_system_a` ve `vbmeta_vendor_a` fiziksel (`is-logical: no`)
  ve kapasite `65536` ölçüldü; imajlar `8192`/`4096` olduğundan sığar.
  `vbmeta_a` kapasitesi de `65536`; kapasite ile imaj boyutunu karıştırma.
- `vbmeta_system`/`vbmeta_vendor` mantıksal çıkarsa aynı kuralı uygula
  (`VBSYS`, `VBVEN` adlarını doğrula); fiziksel A/B ise fastboot varsayılan
  olarak aktif slotu hedefler, `--slot`/`set_active` kullanma.

### 3.3 Aşama D: resize ve DLKM flaş sırası (yalnız açık onayla)

Bu komutlar henüz çalıştırılmadı; Aşama D için §3.1 kapıları ve ayrı açık
onay gerekir. Değişkenleri doldur:
`DLKM=OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package`;
Aşama A'da seçilen adlar `SYS=system_dlkm_a`, `VEN=vendor_dlkm_a` oldu.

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
  stok baseline dışında yeni AVB/dm-verity hatası yoktur (`[libfs_avb] Invalid
  hash size:`, `Failed to verify vbmeta digest`, `VerificationDisabled` ve
  `AVB HASHTREE disabled` baseline; mount hatası veya verity corruption yeni
  hatadır), `/system_dlkm` ve `/vendor_dlkm` mount edilir,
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
fastboot getvar partition-size:super    # 15354134528 (0x3932D8000; Aşama A ölçümü)
fastboot flash super /guvenli/offdevice/super-stock-6.6.img
```

`max-download-size`/raw imaj nedeniyle reddedilirse zorlama; bu yöntemi
atlayıp 2'ye geç (veya yetkinse `img2simg` ile sparse hazırla).

2. Bilinen iyi stok 6.6 recovery'de root ADB kabuğu (`super` mount edilmemiş
   olmalı):

```bash
adb devices
adb shell 'blockdev --getsize64 /dev/block/by-name/super'   # 15354134528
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

**2026-12-20 AVB ve boyut kararı:** AVB stok baseline kabul edildi (resmî
LineageOS vbmeta `flags=3` + bootloader `vbmeta.digest`/`veritymode` yok;
§3.0). Fiziksel `super`/`vbmeta*`/`userdata` baseline'ı Stage A ölçümüdür.
Bu iki konu yazma blokajı değildir. Aşama B/C/D için AVB baseline'ının
değişmemesi (§3.1 kapı 5), doğrulanmış `super` yedeği ve ayrı açık onay
gerekir; aşağıdaki B/C/D satırları bu koşullarla geçerlidir.

| Aşama | Ne yapılır | Kapı |
|---|---|---|
| A | Host doğrulaması, yedek seti, salt-okunur cihaz envanteri (slot, `uname -r`, build, model/`compatible`, varyant 23821/23893 T0/standart). Komutlar ve kanıt şablonu: `device-stage-a-inventory.md`; ölçüm ve AVB bulgusu §3.0 | Hash/AVB tam; `super` yedeği tamam; cihaz yazılmadı. **2026-12-20 geçmiş durumu (güncel durum için satır B'ye bak):** envanter alındı (PJZ110, proje 23821, standart, slot a); AVB stok baseline kabul edildi; fiziksel boyutlar Stage A baseline; `super` yedeği yok; doğrulanmış yedek ve açık onay olmadığı için yazma BLOKE. |
| B | İlk 6.18 açılışı: yalnız `boot`, `vendor_boot`, `dtbo`; onay/komut/kanıt/geri dönüş paketi `stage-b-approval-package.md` | ADB açılır; `uname -r` doğru; kritik `dmesg` hatası yok; gerekiyorsa 6.6'ya dön. **2026-12-21:** `super` yedeği doğrulandı (`D:/phone-backup/super-stock-6.6.img`, `15354134528` bayt, SHA256 `5431b5901c1605be9ea42dcef9f2dffaeb0ba1c6f50a62ed193ad20328e79b12`); açık onayla yalnız `boot`, `vendor_boot`, `dtbo` yazıldı; açılış kanıtı bekleniyor. |
| C | `vendor-modules` + `msm_drm.ko` check-only | 12 modül/vermagic/CRC/ön koşul sonucu kaydedilir; `--load` ayrı onay |
| D | `system_dlkm` resize + DLKM/vbmeta flaş | AVB baseline değişmedi, mount, `/proc/modules`, FEC testi; hata halinde geri dönüş |

Her aşamada kaydet: komut çıktıları, `getvar`/slot/slot adı seçimi, paket imaj
SHA256, `super.img` boyut/SHA256 ve harici kopya yolu, tam ROM yerel SHA256 +
payload manifest doğrulaması, `uname -r`, `/proc/modules`, `dmesg`,
`pstore`/ramoops, `avbtool` çıktıları.
Aynı başarısız imajı tekrar tekrar deneme; hata kanıtını alıp dur. Bu runbook
ilk hazırlanırken cihaza hiçbir komut gönderilmedi; 2026-12-20'de Aşama A
salt-okunur envanteri alındı ve hiçbir partition yazılmadı. 2026-12-21'de
Aşama B test yazımı (`boot`, `vendor_boot`, `dtbo`) açık onayla yapıldı;
açılış kanıtı bekleniyor.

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
- Dönüş paketi: manifest sha256 `65afeef5...42c4`, 10 imaj/README dosya seti +
  `verify-rollback-set.py --rom-zip`.
- 6.6 ROM ZIP'i: 3,191,272,844 bayt, sha256 `8125d509...037ad`, payload
  manifest ve metadata hash doğrulaması.
- Boş alan: varsayılan olarak çalışma kökünün diski; komut en az 16 GiB
  (17,179,869,184 bayt) arar ve ölçülen `super` boyutu 15,354,134,528 bayt
  (0x3932D8000) olarak sabittir. Aşama A'da ölçülen `super` 15,354,134,528
  bayt olduğundan `super.img` yedeği için en az 16 GiB boş alan bırak.
  Yedek başka diske alınacaksa `--backup-dir` ver.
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
