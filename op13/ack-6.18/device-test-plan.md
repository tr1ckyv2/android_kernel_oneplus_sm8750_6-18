# OnePlus 13 (dodge) 6.18 cihaz testi güvenli planı

Bu belge yalnızca plan ve ön koşul çıkarımıdır. Tek uygulama runbook'u:
`op13/ack-6.18/device-test-runbook.md` (dönüş seti doğrulaması ve
`system_dlkm` resize planı dahil). Cihaza bir şey yüklenmedi, flaşlanmadı
veya bağlanmadı. Güncel kaynak: `.freebuff/aosp-boot-50657632135`
artifact'ı (CI run `50657632135`, commit `a8624a1e5`, ACK `17b650a4e41b`).
Hazır boot test paketi:
`OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/` (eski `d56cd19a5` paketi
ilk DLKM dalgasından öncedir ve güncel değildir). CI runner'da libfec `fec`
ile FEC eklenerek üretilen DLKM/vbmeta test paketi:
`OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/`. Cihaz testi için
paketleri `origin/port-6.18` üzerindeki ilgili commit/SHA ile doğrula.

## Değişmeyen güvenlik kuralları

- AVB stok baseline korunur: resmî LineageOS dodge `vbmeta` imajı `flags=3`
  taşır ve OnePlus bootloader'ı `vbmeta.digest`/`veritymode` sağlamaz
  (Aşama A, 2026-12-20). Stokta kapalı olan AVB/verification baseline kabul
  edilir; test sırasında AVB/verification ek olarak kapatılmaz. Ana `vbmeta`
  ve `init_boot` değiştirilmez. İmza, AVB footer/hashtree kontrolleri
  kapatılmaz.
- 6.6 ve 6.18 modülleri karıştırılmaz.
- İlk 6.18 açılışında servis modülleri ve `msm_drm.ko` yüklenmez.
- `device-module-check.sh` önce yalnız check-only çalışır; `--load` ayrı ve
  açık bir onay ister.
- Bilinmeyen imaj veya imza uyuşmazlığında flaşlama durur; doğrulama
  kapatılmaz.

## Gerekli dosyalar

### Hazır test paketi (`a8624a1e5`)

`OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/` CI artifact'ı
`50657632135` (commit `a8624a1e5`) kullanılarak yeniden üretildi; eski
`d56cd19a5` paketinin yerini alır. Cihaza yüklenmedi. Paket içinde
`boot.img`, `vendor_boot.img`, `dtbo.img`, `manifest.json` ve `README.txt`
vardır; stok yedekler kök dizinde değiştirilmedi.
`.freebuff/verify_test_package.py` bağımsız doğrulaması `VERIFY OK` verdi.

| İmaj | Boyut (bayt) | SHA256 | İçerik |
|---|---:|---|---|
| `boot.img` | 100663296 | `7113ac6a3ac18832fa5091a5c5096707fc7287521be62731e982fdef4fd35e26` | 6.18 kernel (`aosp-boot-50657632135/Image`, SHA256 `de7172c8c6321892ca11e3010fe8e9c6eb297b8d2c633e44de76478729517c15`), cmdline boş, header v4 |
| `vendor_boot.img` | 100663296 | `bc172716baebc9febc349c263d4c548e8704ab52ef9663e70b5dc2b9e07ee12b` | 84 first-stage modül (98 yeni dosya, 14 metadata dahil), 8 staged DTB, 5 stok DTB, LZ4 legacy ramdisk, header v4 |
| `dtbo.img` | 25165824 | `cb31b50eb0f1a654f9d131cb70c1f37ff760551e6c95811fedb4b9410935ad00` | 4 adet dodge 6.18 overlay (23821/23893, T0/standart) |

First-stage paketi 84 modül içerir: stok 399 flat 6.6 modülü ve recovery
listesi korunur; 6.18 modülleri `/lib/modules/6.18.39-4k-dodge-dev-g17b650a4e41b-dirty/`
altına eklenir (`qcom-rpmh-regulator-legacy.ko` ve `proxy-consumer.ko` dahil).

#### AVB imza bilgileri

| Alan | Değer |
|---|---|
| İmzalama | `SHA256_RSA4096`, AOSP `testkey_rsa4096.pem` |
| Public key SHA1 | `2597c218aae470a130f61162feaae70afd97f011` (stok boot/vendor_boot/dtbo ile aynı) |
| Flags | `0` (verification veya hashtree disable flag yok) |
| Rollback index / location | `1796083200` / `0` (stok ile aynı) |
| Partition adları | `boot`, `vendor_boot`, `dtbo` |
| Hash algorithm | `sha256` |
| Salt | `boot`: `148c4d2d...405907b53`; `vendor_boot` ve `dtbo`: `9225b119...2f812f33` (stok ile aynı) |

| İmaj | AVB original image size | Hash descriptor digest | Doğrulama |
|---|---:|---|---|
| `boot.img` | 43274240 | `649e4cb734d9b5b9793d0c3dc446cceb9c061516b7779346904f5f0574c36117` | `avbtool verify_image`: imza ve hash geçti |
| `vendor_boot.img` | 30171136 | `6e70263da9727f01c3597768956dbc746ebf5e44f4ed5cba8975840f4bde40fb` | `avbtool verify_image`: imza ve hash geçti |
| `dtbo.img` | 2600960 | `ba5db3769de8ff52cf36befdee0d915a7c08312a1ddd061fca20653578b7b592` | `avbtool verify_image`: imza ve hash geçti |

Üç imaj da AVB footer içerir ve flags `0`'dır; host'ta imza ve hash
doğrulaması açıktır. Cihazda AVB stok baseline'dır (resmî LineageOS vbmeta
`flags=3` + bootloader `vbmeta.digest`/`veritymode` yok); test imajları bu
baseline'ı değiştirmez ve doğrulama ek olarak kapatılmaz.
Paket `.freebuff/build_avb_package.py` (`--artifact
.freebuff/aosp-boot-50657632135`), `.freebuff/tools/avbtool.py` ve
`.freebuff/verify_test_package.py` ile yeniden üretilip doğrulanabilir.

#### Stok vbmeta zinciri ve testkey uyum riski

İnceleme kaynakları: tam stok `vbmeta` imajı ve `.freebuff/devdump/vbmeta_a.bin`
(4096 baytlık baş kısım). Tam imaj, `lineage-24.0-20261215-nightly-dodge-signed.zip`
OTA'sındaki `payload.bin` içinden çıkarıldı; manifest hash'i
`590dc2eb5daa6b3f4625ccff7c953bfa721e2612fabb6506c154062a8c114f28`
ile eşleşti. Boyut 12288 bayt; vbmeta yapısı 9216 bayt (header 256 +
auth 576 + aux 8384). Stok ana vbmeta `avbtool 1.4.0`, `SHA256_RSA4096`,
rollback index `0`, location `0`, flags `3`. Ana vbmeta public key SHA1'i de
`2597c218aae470a130f61162feaae70afd97f011`.

| Partition | Stok ana vbmeta'da kayıt | Kanıt | Anahtar SHA1 | Rollback location |
|---|---|---|---|---:|
| `boot` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 4 |
| `dtbo` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 3 |
| `vendor_boot` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 6 |
| `recovery` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 1 |
| `vbmeta_system` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 2 |
| `vbmeta_vendor` | Chain partition descriptor | Tam stok vbmeta'da doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 5 |
| `init_boot` | Doğrudan hash descriptor | Tam stok vbmeta'da doğrudan okundu; boyut 2867200, digest `1c31bf27...58c7f`, flags 0 | - | - |

Sonuç kesindir: `boot`, `vendor_boot` ve `dtbo` doğrudan hash descriptor'u
değil, **chain partition** olarak kayıtlıdır. Tam vbmeta'daki tüm chain
partition descriptor'ları aynı testkey SHA1'ini (`2597c218...`) ve flags `0`
kullanır. Doğrudan hash descriptor yalnızca `init_boot` içindir. Önceki
4096 baytlık dump kesildiği için görülen "recovery anahtarı farklı" değeri
yanlıştı; tam imajda recovery de testkey'dir. BoardConfig
(`LineageOS/android_device_oneplus_sm8750-common@847d6619`,
`BoardConfigCommon.mk` satır 232-265) bu düzenle uyumludur.

Risk değerlendirmesi:

- **boot / dtbo / vendor_boot: düşük risk.** Üçü de tam stok vbmeta'da
  testkey chain partition olarak doğrulandı. Anahtar, rollback location ve
  imajların rollback index'i (`1796083200`) stokla aynı. İmaj flags değeri
  `0`; ana vbmeta flags `3` stok durumudur ve tarafımızca değiştirilmedi.
  Gizli doğrudan hash descriptor yoktur.
- **`vbmeta_system` / `vbmeta_vendor`: düşük risk.** İkisi de testkey chain
  partition (location 2 ve 5). DLKM imajları için yeni `vbmeta_system` ve
  `vbmeta_vendor` stok imajdan testkey ile host'ta üretildi (aşağıda); ana
  vbmeta'ya dokunulmadı, cihaz kabulü henüz test edilmedi.
- **`init_boot`: yüksek risk.** Ana vbmeta'da doğrudan hash descriptor var.
  Yeni `init_boot.img` ana vbmeta'yı değiştirmeden kullanılamaz. Bu pakette
  init_boot yoktur; stok init_boot korunmalıdır.
- **Ana vbmeta: değiştirilmemeli.** `vbmeta.img` paketine dokunulmadı.
  Bootloader kabulü cihazda test edilmedi.

Sonuç: Test paketindeki üç imajın stok ana vbmeta zinciriyle anahtar,
chain partition ve rollback uyumu kesinleşti. Cihazdaki stok `vbmeta`
zinciri ve `flags=3` normal boot ve recovery'de doğrulandı; AVB/verification
stok baseline olarak kabul edildi. Test sırasında AVB/verification ek olarak
kapatılmaz; ana `vbmeta` ve `init_boot` değiştirilmez. Bootloader'ın test
imajlarını kabulü Aşama B'de görülecek.

### DLKM test paketi (`a8624a1e5`, CI FEC)

`OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-package/` artifact
`50657632135` ve stok OTA'dan çıkarılan referanslar kullanılarak CI runner'da
(`actions-618`) `dlkm-fec` hedefi ve AOSP libfec `fec` aracıyla (pin
`105feceb...`, AOSP önceden derlenmiş `fec`) üretildi (run `50681262232`,
sonuç `success`). Cihaza yüklenmedi. Girdiler
`op13/ack-6.18/dlkm-fec/inputs.lock.json` ile sabitlendi (lock sha256
`4cc7ebfc6ce29664f6fc318c435b4f4bca4eef482c960ce42e6a38bf6c5f3043`).
Paket `op13/ack-6.18/dlkm-fec/` kopyasıyla üretilip
`.freebuff/verify_dlkm_package.py --require-fec-parity` ve `avbtool
verify_image` ile doğrulandı (`VERIFY DLKM OK`). FEC parite baytları CI'da
`fec --encode` ile yeniden hesaplanıp imaj baytlarıyla birebir
karşılaştırıldı. İki bağımsız koşu (run `50680659929` önbelleği doldurdu,
run `50681262232` yalnız kalıcı önbellekten çalıştı; run `50682722025`
önbellekten aynı paketi üretti ve yedek arşivi oluşturdu) aynı dört imaj
SHA256 değerini, aynı manifesti ve aynı README'yi üretti; önceki koşular
(`50676369388`, `50678205993`) da aynı imaj hash'lerini vermişti.

| İmaj | Boyut (bayt) | SHA256 | İçerik |
|---|---:|---|---|
| `system_dlkm.img` | 16777216 | `6fa456930d67481d7bb12c63105e910aabaecae8b05832d316137ebf1fd2f482` | 13,217,792 bayt sıkıştırılmamış EROFS + 110,592 bayt AVB hashtree + FEC (roots 2, offset 13,328,384, size 106,496); 95 modül, 79 `modules.load`; root digest `14ec582b76678e13f4270e43398894a2f5a817ea54ddb03b5269d7a2df823499` |
| `vendor_dlkm.img` | 60719104 | `d193754d24a942b5f2efb8a64109448b6ab94fcf833bae5596880dbbc924332c` | 44,834,816 bayt sıkıştırılmamış EROFS + 356,352 bayt AVB hashtree + FEC (roots 2, offset 45,191,168, size 360,448); 84 modül, stok düzeni (modules.load/dep yok); root digest `b6793cbeb69ffae85ed8f56fa1d81f3b3338c6c9993fbfa3faf471962c3be6a7` |
| `vbmeta_system.img` | 8192 | `a6389169f18f3106c0c9119ead00291c45ed5096d6a3ea81921aac43ef23f0c3` | stok vbmeta_system tabanlı; yalnız `system_dlkm` hashtree descriptor'ı (FEC alanları dahil) değişti; diğer 16 descriptor stokla bayt bayt aynı; testkey, rollback `1796083200`, location 0, flags 0 |
| `vbmeta_vendor.img` | 4096 | `f64bfd13403de60b242b19dcb16d16d06f1b1720641379c83b8888271e0f3c98` | stok vbmeta_vendor tabanlı; yalnız `vendor_dlkm` hashtree descriptor'ı (FEC alanları dahil) değişti; diğer 9 descriptor stokla bayt bayt aynı; testkey, rollback `1796083200`, location 0, flags 0 |

Seçilen modüller ve bağımlılık kapanışı:

- `system_dlkm`: referans 76 derlenmiş modül + 16 derlenmiş KUnit modülü
  (`lib_test.ko`, `clk_test.ko` derlenmedi) + kapanış için eklenen 3 modül
  (`crc-ccitt.ko`, `netfs.ko`, `pwrseq-core.ko`). `diag.ko` yoktur.
  `modules.load` KUnit modüllerini içermez, 79 adı `.ko`'suz ve bağımlılık
  sırasındadır. `modules.dep` stok libmodprobe biçimindedir: hem modül hem
  bağımlılık yolları `/system_dlkm/lib/modules/<ad>.ko` tam yoludur.
  `modules.alias`, `modules.softdep`, `etc/build.prop`,
  `etc/fs_config_dirs`, `etc/fs_config_files` vardır; boş fs_config
  dosyaları stok gibi layout 0 / raw 0'dır. `NOTICE.xml.gz` bu test imajına
  eklenmedi.
- `vendor_dlkm`: referans 69 derlenmiş + 2 aday eşleşme
  (`qcom_stats` -> `qcom_rpmh_stats_v4.ko`, `rproc_qcom_common` ->
  `qcom_common.ko`) + `crm-v2.ko` + referans 4 harici (`msm_drm.ko`,
  `oplus_trackpoint_report.ko`, `oplus_bsp_tp_notify.ko`,
  `oplus_bsp_fpga_notify.ko`) + bağımlılık kapanışı için `clk-debug.ko`
  (referans `debugcc-sun.ko` için) ve 7 servis modülü (`boot_mode.ko`,
  `buildvariant.ko`, `oplusboot.ko`, `oplus_charger_present.ko`,
  `oplus_ftm_mode.ko`, `oplus_bsp_boot_projectinfo.ko`,
  `oplus_bsp_fpga_monitor.ko`, `msm_drm.ko` zinciri için). Toplam 84 modül.
  `cdt_integrity.ko` imajda yoktur. `cfg80211.ko`/`mac80211.ko` için
  `rfkill.ko`/`libarc4.ko` bağımlılıkları `system_dlkm` imajında karşılanır.
- Her iki imajda `/lib/modules` düzdür, blok 4096, EROFS compat `0x7`,
  incompat `0x1`, superblock CRC32C, SELinux xattr'ları
  `u:object_r:system_dlkm_file:s0` (system) ve
  `u:object_r:vendor_configs_file:s0` / `u:object_r:vendor_file:s0`
  (vendor) stokla uyumludur.

FEC, resize ve cihaz öncesi koşullar:

- **FEC eklendi.** Hashtree footer'ları stoktaki gibi `FEC num roots 2`
  içerir; FEC verisi hashtree'nin hemen ardından gelir (system_dlkm offset
  13,328,384 size 106,496; vendor_dlkm offset 45,191,168 size 360,448).
  Parite baytları CI runner'da `fec --encode --roots 2` ile yeniden
  hesaplanıp imajdaki baytlarla birebir doğrulandı. İmajlarda AVB hashtree/FEC
  footer doğrulaması host'ta açıktır; cihazda dm-verity stok baseline'da
  kapalıdır (runbook §3.0); FEC'in cihaz tarafında hata düzeltirken çalışması
  henüz test edilmedi. Paket komutu:
  `gh workflow run persistent-baseline.yml --ref port-6.18 -f target=dlkm-fec`.
- **Girdiler kalıcı sabit ve doğrulanır.** `inputs.lock.json` şunları pinler:
  aosp-boot run/artifact `50657632135` / `op13-aosp-boot-50657632135-1`,
  artifact zip sha256 `d17ff654db290449b78986c033ffdc7e26d8aa8129e12d7764ac28b762da5c10`,
  aosp-boot ağaç sha256 `226e678897e6224b35028550fdb50fcd53bb55e397e9b75def567c7ec8644830`,
  OTA URL/offset, OTA manifest sha256
  `0948d86f775ab4470ce6e414cdae87c968f3f8384df9eb9c99bb53a778e0dd3b`
  ve dört stok imajın sha256 değerleri. Workflow girdileri
  `~/.cache/op13-618/dlkm-fec-inputs/4cc7ebfc6ce29664` kalıcı önbelleğine
  arar; her dosyayı SHA256 ile doğrular, önbellek yoksa artifact ve OTA'dan
  indirip aynı lock'a göre doğrularak doldurur. İlk koşu (run
  `50680659929`) önbelleği doldurdu; ikinci koşu (run `50681262232`)
  artifact/OTA ağına erişmeden yalnız önbellekten üretti. Artifact
  2026-12-27'de süresi dolduktan sonra da önbellekli yeniden üretim
  çalışır; önbellek silinmişse ve artifact süresi dolmuşsa hedef,
  "pinned aosp-boot artifact ... unavailable" hatası verir ve girdilerin
  ayrı bir kopyadan geri gelmesi gerekir.
- **Yedek arşiv ve geri yükleme.** `inputs_lock.py` ikinci bir kalıcı
  kopyayı `~/.cache/op13-618/dlkm-fec-inputs-backup/` altında
  `dlkm-fec-inputs-4cc7ebfc6ce29664.tar.gz` olarak tutar (run
  `50682722025`, commit `96007ecf5`; sha256
  `f8bc3918e49cace6fc7a8cc1bf4a1efabbc721cbb630a554f4b6f53aab847818`).
  Birincil önbellek eksik veya bozuksa workflow önce bu arşivi lock
  SHA256'larıyla doğrulayıp önbelleği ondan doldurur; ağ/artifact gerekmez.
  Yerel kopya: `OnePlus13-dodge-ACK-6.18-a8624a1e5-dlkm-inputs-backup.tar.gz`
  (101,513,292 bayt, sha256
  `ebe55151b7c2de6e07aff376b84fc536d127ac081b02169f682525be1b85bc31`,
  `.sha256` yan dosyasıyla; `seed` ile doğrulandı). Herhangi bir runner'a
  geri yüklemek için:
  `python3 -B .freebuff/inputs_lock.py seed --lock .freebuff/dlkm-fec-inputs.lock.json --archive <arsiv.tar.gz> --cache-root "$HOME/.cache/op13-618/dlkm-fec-inputs"`.
  `export --lock ... --cache-root ... --out <arsiv.tar.gz>` yeni kopya üretir.
- **system_dlkm resize gerekir.** Sıkıştırılmamış EROFS 13,217,792 bayt;
  stok logical partition 7,561,216 bayttır. İmaj 16 MiB partition için
  üretildi; fastbootd'de `resize-logical-partition system_dlkm 16777216`
  (veya eşdeğeri) yapılmadan stok boyuta sığmaz. Bu cihaz değişikliği ayrı
  onay ve super/DLKM yedeği ister. `vendor_dlkm` stok 60,719,104 bayta sığar.
- vbmeta dosyalarında `pvmfw`, `product`, `system`, `system_ext`, `odm`,
  `vendor` descriptor'ları ve tüm property'lar stokla bayt bayt aynı kaldı;
  yalnız `system_dlkm`/`vendor_dlkm` hashtree descriptor'ları yenilendi.
  İmzalar AOSP testkey (`2597c218...`), ana vbmeta değiştirilmedi.
- Cihazda doğrulanmayan yüzeyler: fastbootd resize ve flaşlama, bootloader'ın
  test imajlarını kabulü, sıkıştırılmamış EROFS'un dm-verity ile mount'u, DLKM
  partition'larından modül yükleme ve yeni dosyaların SELinux etiketleri.
  AVB/verification stok baseline'ı kabul edildi (runbook §3.0).

### Mevcut artifact içeriği

| Dosya / dizin | Durum | Amaç |
|---|---|---|
| `Image` | var | 6.18 kernel (release `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`) |
| `sun*.dtb` (8 adet) | var | Sun/SunP ve thermal/v2 taban DTB'leri |
| `dodge-23821-*.dtbo`, `dodge-23893-*.dtbo` (4 adet) | var | dodge overlay DTBO'ları; 23821/23893 ve T0/standart varyantları |
| `aosp-first-stage/lib/modules/` | var | 84 modül, `modules.load`/`modules.dep`/`modules.builtin`; düz `/lib/modules` düzeni |
| `aosp-kernel/lib/modules/6.18.39-.../` | var | 262 in-tree modül; DLKM imajı değil, dizin |
| `vendor-modules/*.ko` | var | 11 OnePlus servis modülü; ilk açılışta ramdisk'e konmaz |
| `msm_drm.ko` | var | 33 MB display modülü; display testi ayrı aşama |
| `vendor-modules/device-manifest.tsv`, `load-order.txt`, `service-modules.json` | var | SHA, vermagic, CRC, sıra ve cihaz kontrolü |
| `boot-chain-audit.md`, `boot-partition-plan.json`, `rom-boot-readiness.json` | var | Denetim ve eksik kapsama raporları |

### Henüz üretilmemiş / dışarıdan gerekli dosyalar

| Gereken | Neden |
|---|---|
| `init_boot.img` | Header v4, 4096 sayfa boyutu; boot zinciri parçası (paket dışında ayrıca gerekli) |
| Eşleşen 6.18 tam ROM (system/product/system_ext/odm/vendor vb.) | Host-only `system_dlkm`/`vendor_dlkm` test imajları üretildi; kalan 6.18 Android kullanıcı alanı yoktur. Mevcut ROM 6.6 DLKM içeriyor; 6.18 ile karıştırılamaz |
| Ana `vbmeta` zinciri / yeni `vbmeta_system` ve `vbmeta_vendor` | Ana vbmeta stok doğrulandı ve değiştirilmedi. DLKM test `vbmeta_system`/`vbmeta_vendor` stok tabandan testkey ile üretildi; cihaz kabulü doğrulanmadı |
| Aynı imza zinciriyle üretilmiş test ROM/imajları | AVB kapatılmadan açılış için gerekli; imza uyuşmazsa plan durur |
| Bilinen iyi 6.6 LineageOS ROM ZIP'i ve boot/vendor_boot/dtbo/init_boot kopyaları | ROM ZIP kökte mevcut; sha256 `8125d509...037ad` resmi API ile doğrulandı. Geri yükleme yolu cihazda henüz denenmedi; boot/vendor_boot/dtbo/init_boot kopyaları `rollback-package` içinde |
| Cihazda root ADB kabuğu, `sha256sum`, `modinfo` veya `strings`, `insmod`/`rmmod` | `device-module-check.sh` ve kontrollü yükleme için |

### İlk-stage durumu

- 84 modülün tamamı hard-dependency sırasında; denetimde 0 sıra hatası var.
- Servis modüllerinin istediği 10 ön koşul bu pakette:
  `smem`, `llcc_qcom`, `gh_msgq`, `gh_dbl`, `gh_rm_drv`, `qcom_tzmem`,
  `qcom_scm`, `secure_buffer`, `mem_buf_dev`, `qcom_iommu_util`.
- Display için `qcom_dma_heaps`, `dispcc-sun`, `gpucc-sun` da first-stage
  paketinde. `msm_drm.ko` ayrıca servis modüllerine bağlı; bu yüzden ilk
  açılışta yüklenmemeli.
- Risk: stok first-stage listesindeki 123 girişten 53'ü paketli, 5'i aday ve
  65'i eksik (13 Tuna/Kera kapsam dışı, 52 etkin eksik; `device_info`,
  `qcom-cpufreq-hw`, `qcom-dcvs`, `oplusboot` benzeri girişler dahil).
  84 modüllü paket açılış için yeterli diye kabul edilmez;
  önce temel açılış denenmeli. Ayrıntı: `boot-chain-audit.md`.
- `boot-partition-plan.json`: `flash_ready=false`,
  `rom_partition_contents_verified=false`. `rom-boot-readiness.json`:
  `actual_boot_verified=false`. Bu raporlar açılış kanıtı değildir.

## DLKM eksik analizi (`system_dlkm` ve `vendor_dlkm`)

Kaynak: `.freebuff/aosp-boot-50640503014` (ilk analiz) ve
`.freebuff/aosp-boot-50657632135` (ilk dalga sonrası güncel) içindeki
`system-dlkm-coverage.tsv`, `vendor-dlkm-coverage.tsv` ve `kernel.config`.
Bu bölüm yalnız host analizi ve hazırlık adımlarıdır; cihaza dokunulmadı.

### `system_dlkm`

Referans 77 modül. Run `50657632135` artifact'ında 76'sı derlenmiş
(`system-dlkm-coverage.tsv`: 76 `built`, 1 `missing`); tek eksik `diag.ko`.
`ptp_kvm.ko` ilk dalgada derlendi.

| Modül | ACK kaynağı | Ayar / durum | Öncelik |
|---|---|---|---|
| `ptp_kvm.ko` | `drivers/ptp/ptp_kvm_arm.c` + `ptp_kvm_common.c` | `CONFIG_PTP_1588_CLOCK_KVM=m`; derlendi: `drivers/ptp/ptp_kvm.ko` | Kapandı |
| `diag.ko` | ACK ağacında yok | Vendor diag sürücüsü; açılış için zorunlu değil | Erteleme / vendor kaynağından port |

`ptp_kvm` KVM misafiri saat sürücüsüdür; boot kapısı değildir. `diag.ko`
tanılama kanalıdır; ilk 6.18 açılışını engellememelidir. `system_dlkm`
imajı için 76 hazır modül paketlenebilir; `diag.ko` ilk imajı bloke etmez.

### `vendor_dlkm`

Referans 362 satır. 4 Tuna/Kera modülü kapsam dışıdır (`evacc-tuna`,
`debugcc-kera`, `debugcc-tuna`, `videocc-tuna`). Etkin referans 358.

- Run `50657632135` artifact'ında 69 modül doğrudan derlenmiş (önceki
  artifact `50645772298`: 40; ilk dalga +29); 2 aday eşleşme var
  (`qcom_stats` -> `qcom_rpmh_stats_v4`, `rproc_qcom_common` ->
  `qcom_common`); 1 modül built-in (`hwmon.ko`, ayrı modül olarak
  paketlenemez).
- Ham 290 `missing` satırı vardır. Bunların 4'ü Tuna/Kera, 4'ü zaten harici
  derlenmiş (`msm_drm.ko` ve servis modülleri `oplus_bsp_tp_notify.ko`,
  `oplus_bsp_fpga_notify.ko`, `oplus_trackpoint_report.ko`). Kalan 282
  modülün derlenmesi gerekir.
- İlk analizde (run `50640503014`) kalan 312 modülün yaklaşık 117'sinin
  kaynak dosyası ACK ağacında vardı; bunlar çoğunlukla ayar açılarak
  derlenebilirdi. Yaklaşık 195'i vendor kaynağındadır (pinli OnePlusOSS
  deposu veya yeni port).

Öncelik tablosu ilk analizin (run `50640503014`) sınıflandırmasıdır; ilk
dalga ile kapanan modüller aşağıdaki sonuç bölümündedir.

| Öncelik | Kapsam | Adet | Temsili modüller |
|---|---|---:|---|
| 0 | `system_dlkm` eksikleri (kalan) | 1 | `diag` |
| 1 | Boot, ADB, USB, güç, bus ve PMIC | 42 | `msm_sysstats`, `msm_show_resume_irq`, `qcom_cpuss_sleep_stats`, `qcom_lpm`, `qpnp-power-on`, `qcom-spmi-adc5-gen3`, `qcom-vadc-common`, `qti-glink-adc`, `qcom-i2c-pmic`, `msm_geni_serial`, `i2c-msm-geni`, `spi-msm-geni`, `msm_gpi`, `pcie-pdc`, `pci-msm-drv`, `dwc3-msm`, `phy-msm-ssusb-qmp`, `phy-msm-snps-eusb2`, `phy-msm-m31-eusb2`, `repeater`, `repeater-qti-pmic-eusb2`, `redriver`, `ucsi_qti_glink`, `altmode-glink`, `qti_pmic_glink`, `qti-fixed-regulator`, `qcom-amoled-regulator`, `qcom-hv-haptics`, LED flash/vibratör modülleri |
| 2 | Display, GPU, dokunmatik, sensör, şarj, NFC | 97 | `msm_kgsl`, `msm_ext_display`, `msm-mmrm`, `msm_video`, `msm-eva`, `sync_fence`, `msm_hw_fence`, `synx-driver`, `governor_msm_adreno_tz`, `governor_gpubw_mon`, `panel_event_notifier`, `drm_dp_aux_bus`, `drm_display_helper`, `lt9611uxc`, `oplus_chg_v2`, `oplus_gauge_i2c_rst`, `qti_battery_debug`, `oplus_bsp_tp_*`, `oplus_bsp_uff_fp_driver`, `qti_qmi_sensor_v2`, `oplus_nfc`, `nxp-nci` |
| 3 | Ses, WLAN/BT, modem/rmnet, güvenli yollar | 98 | `*_dlkm` ses modülleri, `qca_cld3_*`, `cnss2`, `icnss2`, `cnss_*`, `btpower`, `ipam`, `ipanetm`, `rmnet_*`, `qcom_spss`, `qcom_glink_spss`, `glink_probe`, `glink_pkt`, `qsee_ipc_irq_bridge`, `qseecom_proxy`, `qcedev-mod_dlkm`, `qcrypto-msm_dlkm`, `smcinvoke_dlkm` |
| 4 | Tanılama, izleme, performans, ertelenebilir | 79 | `coresight-*`, `stm_*`, `mpam*`, `memlat`, `bwmon`, `qcom_dynamic_ramoops`, `dmesg_dumper`, `qcom_ramdump`, `qcom_va_minidump`, `hung_task_enh`, `msm_performance`, `rdbg`, `hvc_gunyah`, `gh_irq_lend`, `gh_mem_notifier`, `gh_panic_notifier`, `gh_rm_booster` |
| Kapsam dışı | Tuna/Kera | 4 | `evacc-tuna`, `debugcc-kera`, `debugcc-tuna`, `videocc-tuna` |

`msm_drm.ko` zaten ayrı olarak derlenmiş ve paketlenmiştir; `modinfo`
bağımlılıkları `oplus_bsp_boot_projectinfo`, `oplus_trackpoint_report`,
`llcc_qcom`, `boot_mode`, `oplus_bsp_fpga_monitor`, `oplus_bsp_fpga_notify`,
`oplus_bsp_tp_notify`, `mem_buf_dev`, `qcom_iommu_util` olarak görünüyor ve
bu modüllerin tamamı ilk aşamada veya servis payload'unda var. Display testi
bu yüzden DLKM imajının tamamlanmasını beklemeden ayrı yapılabilir.

### İlk DLKM dalgası sonucu (run `50657632135`)

İlk dalga `dodge.config` satırları (`CONFIG_PTP_1588_CLOCK_KVM`,
`CONFIG_QCOM_CRM_V2` ve 30 P1 sembolü; 32 ayar) `port-6.18` üzerinde commit
`5d555d7fd` ile eklendi. ACK 6.18
kaynak sahnelemesi ve uyum yamaları `2a04e6875`..`a8624a1e5` commit'leridir.
CI `persistent-baseline.yml target=aosp-boot` run `50657632135` (head
`a8624a1e5`) `completed success` oldu: derleme, modpost, modül paketleme ve
boot provider doğrulaması geçti. Artifact: `.freebuff/aosp-boot-50657632135`.

| Ölçüm | `50640503014` | `50645772298` | `50657632135` |
|---|---:|---:|---:|
| `system-dlkm-coverage.tsv` built | 75 | 76 | 76 |
| `system-dlkm-coverage.tsv` missing | 2 | 1 | 1 (`diag.ko`) |
| `vendor-dlkm-coverage.tsv` built | 39 | 40 | 69 |
| `vendor-dlkm-coverage.tsv` missing | 320 | 319 | 290 |
| `aosp-all-modules.tsv` modül | 230 | 232 | 262 |

İlk dalgada 30 yeni modül derlendi:
`altmode-glink`, `crm-v2`, `i2c-msm-geni`, `i3c-master-msm-geni`,
`leds-qpnp-vibrator-ldo`, `leds-qti-flash`, `msm_geni_serial`, `msm_gpi`,
`msm_show_resume_irq`, `msm_sysstats`, `pcie-pdc`, `phy-msm-m31-eusb2`,
`phy-msm-snps-eusb2`, `phy-msm-ssusb-qmp`, `qcom-amoled-regulator`,
`qcom-hv-haptics`, `qcom-i2c-pmic`, `qcom-spmi-adc5-gen3`,
`qcom-vadc-common`, `qcom_cpuss_sleep_stats`, `qcom_lpm`, `qpnp-power-on`,
`qti-fixed-regulator`, `qti-glink-adc`, `qti_pmic_glink`, `redriver`,
`repeater-qti-pmic-eusb2`, `repeater`, `spi-msm-geni`, `ucsi_qti_glink`.
29'u `vendor-dlkm-coverage.tsv` içinde `built` oldu; `crm-v2.ko` referans
listede yoktur (`CONFIG_QCOM_CRM_V2=m`). Önceki artifact'ta derlenmiş
`ptp_kvm.ko` ve `leds-qcom-flash.ko` dahil ilk dalga toplam 32 modül üretti.

- P1 modüllerinin çoğu kapandı. ACK dışı kaynaklı P1 modülleri
  (`pci-msm-drv`, `dwc3-msm`, `q2spi-geni`, `smem-mailbox`, `haptic_feedback`,
  `leds_aw210xx_algo`, `oplus_haptic`) henüz yoktur.
- `aosp-kernel/lib/modules/6.18.39-.../` 262 `.ko` içerir. First-stage
  paketi 84, `storage-modules` 116, `vendor-modules` 11 modül (önceki
  artifact ile aynı).
- Hazır test paketi `OnePlus13-dodge-ACK-6.18-a8624a1e5-test-package/`
  olarak en son artifact'tan (`50657632135`, commit `a8624a1e5`) yeniden
  üretildi ve doğrulandı; eski `d56cd19a5` paketi güncel değildir.
- `system_dlkm` ve `vendor_dlkm` imajları ile yeni `vbmeta_system`/
  `vbmeta_vendor` CI runner'da libfec `fec` ile (2 FEC root) üretildi ve
  doğrulandı (`a8624a1e5-dlkm-package`, run `50681262232`). FEC parite
  baytları birebir doğrulandı; `system_dlkm` 16 MiB resize gereksinimi
  cihaz testi öncesi ayrıca ele alınmalıdır.

### Cihaza dokunmadan uygulanabilir hazırlık adımları

1. **(Tamamlandı, `5d555d7fd`; derleme düzeltmeleri `a8624a1e5`.)**
   `op13/ack-6.18/dodge.config` içine ilk dalga ayarları eklendi:
   `CONFIG_PTP_1588_CLOCK_KVM=m` ve ilgili P1 ayarları
   (`CONFIG_MSM_SYSSTATS`, `CONFIG_QCOM_SHOW_RESUME_IRQ`,
   `CONFIG_QCOM_CPUSS_SLEEP_STATS`, `CONFIG_CPU_IDLE_GOV_QCOM_LPM`,
   `CONFIG_INPUT_QPNP_POWER_ON`, `CONFIG_QCOM_SPMI_ADC5_GEN3`,
   `CONFIG_QCOM_VADC_COMMON`, `CONFIG_QTI_GLINK_ADC`,
   `CONFIG_MFD_I2C_PMIC`, `CONFIG_SERIAL_MSM_GENI`, `CONFIG_I2C_MSM_GENI`,
   `CONFIG_SPI_MSM_GENI`, `CONFIG_I3C_MASTER_MSM_GENI`,
   `CONFIG_MSM_GPI_DMA`, `CONFIG_QCOM_CRM_V2`, `CONFIG_QCOM_PCIE_PDC`,
   `CONFIG_USB_MSM_SSPHY_QMP`, `CONFIG_USB_MSM_EUSB2_PHY`,
   `CONFIG_USB_M31_MSM_EUSB2_PHY`, `CONFIG_QTI_PMIC_EUSB2_REPEATER`,
   `CONFIG_USB_REPEATER`, `CONFIG_USB_REDRIVER`, `CONFIG_UCSI_QTI_GLINK`,
   `CONFIG_QTI_ALTMODE_GLINK`, `CONFIG_QTI_PMIC_GLINK`,
   `CONFIG_REGULATOR_QTI_FIXED_VOLTAGE`, `CONFIG_REGULATOR_QCOM_AMOLED`,
   `CONFIG_INPUT_QCOM_HV_HAPTICS`, `CONFIG_LEDS_QCOM_FLASH`,
   `CONFIG_LEDS_QTI_FLASH`, `CONFIG_LEDS_QPNP_VIBRATOR_LDO`). Bu ayarların
   çoğu `arch/arm64/configs/vendor/sun_le.config` içinde zaten vardı; derleme
   hataları CI'da modül modül temizlendi.
2. Kaynağı ACK dışında olan P1 modüllerini (`dwc3-msm`, `pci-msm-drv`,
   `q2spi-geni`, `smem-mailbox`, `haptic_feedback`, `leds_aw210xx_algo`,
   `oplus_haptic`) pinli vendor kaynaklarından (`reference-sources.json`:
   sm8850-vendor `5ab2a689...`, sm8750-vendor `d50b305...`) `stage.sh` ile
   sahnele. `dwc3-msm` ve `pci-msm-drv` ADB/USB ve PCIe için yüksek öncelikli;
   iki ayrı `dwc3` sürücüsünü karıştırma.
3. **(Tamamlandı, CI FEC; `a8624a1e5-dlkm-package`, run `50681262232`.)**
   `system_dlkm` için 76 hazır modül (tek eksik `diag.ko`) + 16 KUnit modülü
   + bağımlılık kapanışı (`crc-ccitt`, `netfs`, `pwrseq-core`) düz
   `/lib/modules` düzeninde paketlendi; `modules.load/dep/alias/softdep`
   üretildi; EROFS AVB hashtree + FEC (roots 2) footer ile imzalandı ve
   doğrulandı. FEC paritesi CI'da `fec` ile birebir kontrol edildi; EROFS
   sıkıştırılmadığı için 16 MiB partition resize gerektirir.
4. **(Tamamlandı, CI FEC; `a8624a1e5-dlkm-package`, run `50681262232`.)**
   `vendor_dlkm`
   için 69 hazır modül, 2 aday eşleşme (`qcom_stats` ->
   `qcom_rpmh_stats_v4.ko`, `rproc_qcom_common` -> `qcom_common.ko`), 4
   referans harici (`msm_drm.ko` ve üç servis modülü), `crm-v2.ko` ve
   bağımlılık kapanışı (`clk-debug.ko` + 7 servis modülü) mükerrer olmadan
   toplandı; adlar ve bağımlılıklar doğrulandı. `vbmeta_vendor` (location 5,
   rollback `1796083200`, flags 0, testkey) ve `vbmeta_system` stok
   descriptor'ları korunarak üretildi; P2-P4 modülleri zorla eklenmedi.
5. Değişiklikleri `port-6.18` üzerinde commit edip CI'da
   `persistent-baseline.yml target=aosp-boot` çalıştır (ilk dalga: run
   `50657632135`, başarılı). Yeni artifact'ta `system-dlkm-coverage.tsv`
   (tek eksik `diag.ko`) ve `vendor-dlkm-coverage.tsv` (P1 kapanışı)
   sayılarını karşılaştır. CI artifact'ından yeni staging üret; tüm `ko`
   dosyalarında release/vermagic, SHA256, bağımlılık sırası ve AVB footer
   kontrolü yap.
6. Cihaz testi kapısı: DLKM imajları host AVB doğrulamasından geçmeden
   flash yapma. Tam stok vbmeta zinciri ve `flags=3` baseline'ı doğrulandı;
   AVB stok baseline kabul edildi (runbook §3.0); bootloader'ın test
   imajlarını kabulü Aşama B'de görülecek. Bu adımların hiçbiri cihaza
   dokunmaz; cihaz testi ayrı onay ister.

## Güvenli test sırası

### A. Cihaza dokunmadan hazırlık

1. `origin/port-6.18` üzerinden yeni `aosp-boot` artifact'ı üret (en son
   başarılı DLKM ilk dalga run'ı `50657632135`, commit `a8624a1e5`).
   `kernel.release`, `revisions.txt`, `aosp-first-stage-modules.tsv` ve
   `service-modules.json` değerlerini bu plandaki değerlerle karşılaştır.
2. Paketleme girdileri için `python3 op13/ack-6.18/device-package.py
   <aosp-boot-output> --out <staging>` çalıştır. Bu araç staging ağacı,
   `packaging-manifest.json` ve `packaging-readiness.tsv` üretir; imaj
   oluşturmaz. Bu hazırlıkta `boot`, `vendor_boot` ve `dtbo` paketi en son
   artifact'tan (`50657632135`, commit `a8624a1e5`) yeniden üretilip AVB ile
   imzalandı; `system_dlkm`, `vendor_dlkm`, `vbmeta_system` ve `vbmeta_vendor`
   CI FEC DLKM paketinde üretildi (run `50681262232`). `vendor_boot`
   ramdiskine yalnız 84
   first-stage modülü, `modules.load` ve depmod dosyaları kondu; servis
   modülleri ve `msm_drm.ko` ramdisk'e konmadı. Header/ramdisk/sayfa
   ayarları `lineage-24-dodge.json` ile doğrulandı; tüm imaj SHA256
   değerleri paket manifestlerinde kayıtlıdır.
3. Cihazdan yalnız okuma ile mevcut durumu kaydet: çalışan kernel, build
   parmak izi, varsa aktif slot, `/proc/device-tree/model` ve `compatible`,
   `/proc/modules` listesi. Hangi dodge varyantı olduğunu (23821/23893,
   T0/standart) bu kayıtla eşleştir. Verileri yedekle ve bilinen iyi 6.6
   ROM'a dönüş yolunu doğrula.
4. Hazır paketi kullanmadan önce `sha256sum` ile üç imajın hash'ini yukarıdaki
   tabloyla karşılaştır ve `avbtool verify_image --key testkey_rsa4096.pem`
   ile AVB imzasını doğrula. `.freebuff/verify_test_package.py` ve
   `.freebuff/verify_dlkm_package.py` bağımsız doğrulamalarını çalıştır. DLKM
   paketini flaşlama yalnız bu doğrulamalar ve `system_dlkm` 16 MiB resize
   onayı + yedek sonrası ayrı cihaz adımıdır; imajlarda FEC (roots 2) ve AVB
   hashtree/FEC footer doğrulaması host'ta açıktır (cihazda dm-verity stok
   baseline'da kapalıdır). Batarya ve USB bağlantısını kontrol et;
   bilinmeyen/eksik imzayla flaşlama yapma.

   **Aşama A baseline'ı (2026-12-20, salt-okunur):** model PJZ110, proje
   23821, standart, slot a. Fiziksel kapasite baseline'ı: `super`
   15,354,134,528 bayt, `vbmeta*` 65,536 bayt, `userdata` 491,767,689,216
   bayt. Derleme referansı: `super` 13,329,498,112, `userdata`
   233,871,900,672; fark yazma blokajı değildir, bu cihazda fiziksel
   baseline Stage A ölçümüdür. Mantıksal partition'lar, grup üst sınırı
   13,325,303,808 ve boş alan 6,107,881,472 (resize sonrası 6,098,665,472)
   planla eşleşir. Ham `super.img` yedeği 15,354,134,528 bayt olur; en az
   16 GiB boş alan gerekir. AVB stok baseline'dır: vbmeta `flags=3`,
   bootloader `vbmeta.digest`/`veritymode` sağlamaz (runbook §3.0).

### B. İlk 6.18 açılışı (modül yüklemeden)

5. Yalnız A adımında üretilen eşleşen test paketini imza/AVB doğrulaması
   geçtikten sonra kullan. İlk açılışta servis modülleri ve display modülü
   yüklenmez.
6. Başarı kapısı: ADB kabuğu açılıyor, `uname -r` tam olarak
   `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`, `/proc/modules` içinde 10
   ön koşul var, `dmesg` içinde kritik hata yok (stok AVB baseline
   `[libfs_avb] Invalid hash size:`, `Failed to verify vbmeta digest`,
   `VerificationDisabled` ve `AVB HASHTREE disabled` satırları kritik hata
   değildir), ramoops/DODGE-STAGE kaydı okunabiliyor. Başarısızsa dur; pstore/dmesg kaydını al ve bilinen iyi 6.6
   ortamına dön. Aynı imajı tekrar tekrar deneme.

### C. Yalnız modül ön kontrolü

7. Temel açılış geçtikten sonra `vendor-modules` ve `msm_drm.ko` dosyalarını
   `/data/local/tmp/op13-module-test/` altına kopyala. Önce yalnız
   `device-module-check.sh` çalıştır (check-only). Beklenen: 12 modül,
   release eşleşmesi, SHA256, tam vermagic, 10 ön koşul yüklü, hedef modüller
   yüklü değil. Çıktıyı kaydet. Bu adımda hiçbir modül yüklenmez.
8. Burada dur. Sonraki ayrı onayla: önce 11 servis modülünü `msm_drm.ko`
   olmadan sırayla yükle ve `dmesg`/`/proc/modules` kontrol et; display
   modülü en son, kendi saat/güç/DT kontrolünden sonra ayrı test edilir.

### D. DLKM imaj testi (ayrı onay; temel açılıştan sonra)

9. Bu aşama B ve C adımlarından bağımsız, açık onay ve tam yedek ister.
   B/C sırasında `system_dlkm`, `vendor_dlkm`, `vbmeta_system` ve
   `vbmeta_vendor` stokta kalır; DLKM paketi ilk 6.18 açılışına dahil edilmez.
   Çünkü `vendor_dlkm` paketi 10 OnePlus servis modülü ve `msm_drm.ko`
   içerir; Android init bu partition'ı otomatik yüklerse ilk açılış
   koşulunu bozabilir.
10. Flaş öncesi host'ta `sha256sum` ve `.freebuff/verify_dlkm_package.py`
    doğrulamalarını yinele; `avbtool verify_image --key testkey_rsa4096.pem`
    çıktılarını kaydet. Cihazda stok `super`/DLKM/vbmeta yedeklerini ve
    bilinen iyi 6.6 ROM dönüşünü doğrula. Cihazda `fastbootd`'de mevcut
    partition boyutlarını oku: `system_dlkm` stok 7,561,216 bayt, yeni imaj
    16,777,216 bayt; `super` 15,354,134,528 bayt, `vbmeta*` kapasitesi
    65,536 bayt (imajlar 12,288/8,192/4,096 sığar). Ham `super` yedeği
    15,354,134,528 bayt ve en az 16 GiB boş alan gerektirir. İmajlar stok
    gibi FEC roots 2 içerir; parite baytları
    CI'da `fec` ile doğrulandı. Yine de cihazda FEC hata düzeltme yolu ayrı
    gözlemlenmelidir.
11. Yalnız ayrı onayla, `fastbootd` üzerinden `resize-logical-partition
    system_dlkm 16777216` çalıştır; ardından `vbmeta_system`, `vbmeta_vendor`,
    `system_dlkm` ve `vendor_dlkm` imajlarını sırayla flaşla. `boot`,
    `vendor_boot`, `dtbo`, `init_boot` ve ana `vbmeta` bu aşamada değişmez.
    Her flaş sonrası `fastboot getvar`/slot durumunu kaydet; doğrulama veya
    imza hatasında dur.
12. Başarı kapısı: cihaz yeniden başlar, `uname -r` aynı 6.18 release'ini
    gösterir, `dmesg` içinde stok baseline dışında yeni dm-verity/AVB hatası
    yoktur (stok `[libfs_avb] Invalid hash size:`, `Failed to verify vbmeta
    digest`, `VerificationDisabled` ve `AVB HASHTREE disabled` baseline;
    mount hatası veya verity corruption yeni hatadır), `system_dlkm` ve
    `vendor_dlkm` mount edilir, `/proc/modules` içinde `system_dlkm`
    modülleri (ör. `zram`, `rfkill`, `bluetooth`) yüklenir, `vendor_dlkm`
    modülleri için `dmesg`'de vermagic/CRC hatası yoktur. Başarısızsa dur;
    pstore/dmesg kaydını al ve stok DLKM/vbmeta imajlarına geri dön. Bu
    adımlar cihaza dokunmadan önce ayrıca onaylanmalıdır.

## Geri dönüş planı

- **Flaş öncesi:** Kökteki bilinen iyi 6.6 LineageOS ROM ZIP'inin sha256'sını
  (`8125d509...037ad`) doğrula; ilgili boot/init_boot/vendor_boot/dtbo/
  vbmeta/DLKM/super yedeklerini doğrula.
  Hangi slotun aktif olduğunu kaydet; slot değiştirme veya bootloader açma
  işlemi yapma.
- **AVB/imza hatası:** Stok AVB baseline'ını değiştirme; doğrulamayı
  kapatma. Yeni bir AVB/dm-verity hatası veya imza uyuşmazlığında dur ve
  aynı imza zinciriyle imajları yeniden üret; olmazsa bilinen iyi ROM'a dön.
- **Açılış yok / ekran siyah / boot döngüsü:** Cihazı bootloader veya
  recovery'ye al; mümkünse pstore/ramoops kaydını oku; bilinen iyi 6.6
  boot/vendor_boot/dtbo veya tam ROM'u geri yükle. Aynı test imajını tekrar
  deneme.
- **Modül yüklemesi başarısız:** Script ilk hatada durur; otomatik `rmmod`
  yapmaz. Ekrandaki manuel ters `rmmod` listesini kullan, `dmesg` kaydını al
  ve temiz yeniden başlatma yap. `rmmod` başarısız olursa zorla soğuk
  yeniden başlat; gerekirse bilinen iyi ROM'a dön.
- **Display testi başarısız:** `msm_drm.ko`'yu yükleme/boşaltma döngüsüne
  sokma; kaydı al, yeniden başlat ve display saat/güç/DT kontrollerine dön.
- **Veri kaybı riski:** DLKM/ROM değişimi veriyi silebilir; geri dönüş
  öncesi yedek alındığını doğrula. Geri dönüşte önce boot zincirini, sonra
  tam ROM'u eski haline getir.
- **Kaydedilecek kanıtlar:** check-only çıktısı, `uname -r`, `/proc/modules`,
  `/sys/module`, `dmesg`, pstore/ramoops, paketteki üç imajın SHA256 değerleri
  ve `avbtool verify_image` çıktıları.
