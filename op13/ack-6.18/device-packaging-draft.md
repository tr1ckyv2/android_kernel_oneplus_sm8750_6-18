# dodge 6.18 paketleme parametreleri — doğrulanmış taslak

Durum: parametreler doğrulandı; paketleme hâlâ engelli. Cihaza dokunulmadı;
imaj üretilmedi. `device-package.py` bu JSON'u okuyup doğrular ve engelleri
raporuna bağlar. Makine okunur kopya: `device-packaging-draft.json`.

## Kaynaklar

- `LineageOS/android_device_oneplus_dodge` @
  `345fc3480fa10f7952735ffc3c608545c9710aaa`
- `LineageOS/android_device_oneplus_sm8750-common` @
  `847d661973456e7d592959bbc0fc81397c57fe6c`
- `lineage-24-dodge.json`, `stock-vendor-boot.json`, `lineage-*.list`
- Doğrulama kanıtı: LineageOS `android_build` `lineage-24.0` `core/Makefile`,
  AOSP `avbtool.py` ve `dt_table` belgeleri, stok `vendor_boot_a.img` ve
  `dtbo_a.img`.

## Önyükleme imajları

| Alan | Değer | Kaynak / doğrulama |
|---|---|---|
| Boot header version | `4` (`BOARD_MKBOOTIMG_ARGS += --header_version 4`) | `BoardConfigCommon.mk:51-52` |
| Init boot header version | `4` (`BOARD_MKBOOTIMG_INIT_ARGS += --header_version 4`) | `BoardConfigCommon.mk:70-71` |
| Vendor boot header | `4` | `BOARD_MKBOOTIMG_ARGS` vendor_boot mkbootimg komutuna geçer; ayrı değişken yok. Stok `vendor_boot_header.header_version=4` |
| Ramdisk sıkıştırma | `lz4` | `BoardConfigCommon.mk:53`; stok ramdisk `lz4_legacy` |
| Kernel imaj adı / base / pagesize | `Image` / `0x00000000` / `4096` | `BoardConfigCommon.mk:92-94` |
| Generic kernel image | `true` | `BoardConfigCommon.mk:91` |
| Kernel cmdline | `console=ttynull log_buf_len=2M nohugevmalloc nosoftlockup qcom_geni_serial.con_enabled=0 sysctl.kernel.firmware_config.force_sysfs_fallback=1` | `BoardConfigCommon.mk:83-90` |
| Bootconfig | `androidboot.hardware=qcom`, `androidboot.hypervisor.protected_vm.supported=true`, `androidboot.load_modules_parallel=true`, `androidboot.memcg=1`, `androidboot.serialconsole=0`, `androidboot.usbcontroller=a600000.dwc3`, `androidboot.vendor.qspa=true` | `BoardConfigCommon.mk:74-81` |
| DTB / QCOM merge / DTBO | `BOARD_INCLUDE_DTB_IN_BOOTIMG=true`, `BOARD_USES_QCOM_MERGE_DTBS_SCRIPT=true`, `TARGET_NEEDS_DTBOIMAGE=true` | `BoardConfigCommon.mk:56-58` |
| Kernel DT ek bayrakları | `CONFIG_OPLUS_DEVICE_DTBS=y`, `CONFIG_DODGE_DTB=y` | `BoardConfigCommon.mk:98`, dodge `BoardConfig.mk:21` |
| Recovery | Kernel recovery imajından hariç; fstab `TARGET_RECOVERY_FSTAB` | `BoardConfigCommon.mk:214-215` |

### vendor_boot ramdisk ve DLKM yükleme listeleri

| Liste | Giriş | Board değişkeni / kaynak |
|---|---:|---|
| İlk-stage vendor ramdisk | 123 | `modules.list.msm.sun` (122) + `qrtr-gunyah.ko` |
| Vendor DLKM | 362 | `BOARD_VENDOR_KERNEL_MODULES_LOAD` |
| System DLKM | 77 | `BOARD_SYSTEM_KERNEL_MODULES_LOAD` |
| KUnit | 18 | `SYSTEM_KERNEL_MODULES` içinde ayrıca |
| Recovery | 399 | `BOARD_VENDOR_RAMDISK_RECOVERY_KERNEL_MODULES_LOAD`; `BOOT_KERNEL_MODULES` |
| Vendor blocklist | 60 `blocklist` satırı | `modules.vendor_blocklist.msm.sun`; vendor DLKM ve vendor ramdisk |
| System DLKM blocklist | 5 `blocklist` satırı | `modules.systemdlkm_blocklist.msm.sun`; `vendor_dlkm/lib/modules/system_dlkm.modules.blocklist` (`common.mk:280`) |

Stok `vendor_boot_a.img` ramdiski ayrıştırıldı (436 giriş, 399 modül):
top-level dizinler `lib` ve `system`; modüller `lib/modules/` altında;
`modules.load`, `modules.load.recovery`, `modules.blocklist`, `modules.dep`
aynı dizinde; fstab `system/etc/fstab.default`. Artifact'in düz
`lib/modules` yerleşimi bu düzenle uyumlu.

## Partition / dinamik partition taslağı

| Değer | Boyut / ayar |
|---|---:|
| `BOARD_BOOTIMAGE_PARTITION_SIZE` | 100663296 (96 MiB) |
| `BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE` | 8388608 (8 MiB) |
| `BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE` | 100663296 (96 MiB) |
| `BOARD_DTBOIMG_PARTITION_SIZE` | 25165824 (24 MiB) |
| `BOARD_RECOVERYIMAGE_PARTITION_SIZE` | 104857600 (100 MiB) |
| `BOARD_PVMFWIMAGE_PARTITION_SIZE` | 1048576 |
| `BOARD_USERDATAIMAGE_PARTITION_SIZE` | 233871900672 |
| `BOARD_SUPER_PARTITION_SIZE` | 13329498112 |
| `BOARD_ONEPLUS_DYNAMIC_PARTITIONS_SIZE` | 13325303808 (super - 4 MiB) |
| `BOARD_SUPER_PARTITION_GROUPS` | `oneplus_dynamic_partitions` |
| Dinamik partition listesi | `odm product system system_dlkm system_ext vendor vendor_dlkm` |
| `BOARD_FLASH_BLOCK_SIZE` | 262144 (4096 * 64) |
| AB_OTA | `AB_OTA_UPDATER := true`; boot, dtbo, init_boot, odm, product, pvmfw, recovery, system, system_dlkm, system_ext, vbmeta, vbmeta_system, vbmeta_vendor, vendor, vendor_boot, vendor_dlkm |
| Dosya sistemleri | `system_dlkm`/`vendor_dlkm`/`vendor`/`odm`: `erofs`; `system`/`system_ext`/`product`: `ext4`; metadata partition açık |

`fstab.default`: `system_dlkm` ve `vendor_dlkm` `logical,first_stage_mount`,
`slotselect`; sırasıyla `avb=vbmeta_system` ve `avb=vbmeta_vendor`.
`boot`, `init_boot`, `vendor_boot`, `dtbo`, `recovery` `avb=vbmeta` ve
`first_stage_mount`. `userdata` `f2fs`, inlinecrypt/wrappedkey.

## DT table taslağı

Cihaz ağacında `dt_table`, `mkdtimg`, `BOARD_PREBUILT_DTBOIMAGE` veya overlay
listesi yoktur. DTBO kernel/merge script yolundan üretilir.

- **Tablo alanları doğrulandı:** AOSP `dt_table_entry` `id`, `rev`,
  `custom[4]` alanları kullanılmıyorsa sıfır olmalıdır. Stok `dtbo_a.img`'de
  6 girişin tümü `id=0`, `rev=0`, `custom=[0,0,0,0]`; header `version=0`,
  `header_size=32`, `entry_size=32`, `page_size=4096`.
- **Overlay özellikleri:** 4 DTBO'nun tümünde `qcom,board-id` hücreleri
  `[0x08000400, 0x00000000]`; `qcom,msm-id` 16 hücre (Sun/SunP, rev
  `0x100/0x200`, varyant `0/1`). Temel 8 DTB'nin `msm-id` değerleriyle
  eşleşir.
- **Kalan sınır:** Gerçek DTBO imajı üretimi ve bootloader/slot seçimi
  cihaz olmadan sınanmaz. Cihazdaki 23821/23893 ve T0/standart seçimi
  doğrulanmalıdır.

| # | DTBO dosyası | Boyut | SHA256 (kısa) |
|---:|---|---:|---|
| 0 | `dodge-23821-sun-overlay-T0.dtbo` | 649816 | `a15f8ac0670f8c0e...` |
| 1 | `dodge-23821-sun-overlay.dtbo` | 651093 | `9df3ae270af314b6...` |
| 2 | `dodge-23893-sun-overlay-T0.dtbo` | 649003 | `c8657284fc846e24...` |
| 3 | `dodge-23893-sun-overlay.dtbo` | 650440 | `11381558c295a081...` |

## DLKM yerleşimi taslağı

| Partition / liste | Referans | Artifact eşleşmesi | Not |
|---|---:|---|---|
| `system_dlkm` | 77 | 75 kurulu, 0 built-in, 2 eksik: `diag.ko`, `ptp_kvm.ko` | `erofs`, `avb=vbmeta_system`, logical |
| `system_dlkm` KUnit | 18 | 17 kurulu, 1 eksik: `lib_test.ko` | `SYSTEM_KERNEL_MODULES` içinde ayrıca |
| `vendor_dlkm` | 362 | 39 kurulu, 1 built-in (`hwmon.ko`), 322 eksik | `erofs`, `avb=vbmeta_vendor`, logical |
| Vendor ramdisk ilk-stage | 123 | 52 paketli, 5 aday eşleşme, 66 eksik | artifact first-stage 82 modül |
| Recovery | 399 | 89 kurulu + `hwmon.ko` built-in, 309 eksik | stok ramdisk 399 modül |

Bu sayılar temiz artifact temelidir. `device-package.py` referans
listelerini doğrular; her artifact için kapsamı bu temele göre hesaplar,
farkı raporlar ve engelleri günceller. Yeni artifact'te eski sayılara eşitlik
aranmaz. Eksik modüller ve aday adlar paketleme engeli olarak kalır.

## AVB taslağı

- `BOARD_AVB_ENABLE := true`, `BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS += --flags 3`
- Anahtar yolu (tüm chain'ler): `external/avb/test/data/testkey_rsa4096.pem`
- Algoritma: `SHA256_RSA4096`; rollback index: `PLATFORM_SECURITY_PATCH_TIMESTAMP`
- Konumlar: boot `4`, dtbo `3`, recovery `1`, vbmeta_system `2`,
  vbmeta_vendor `5`, vendor_boot `6`
- `vbmeta_system`: `system system_dlkm system_ext product pvmfw`
- `vbmeta_vendor`: `odm vendor vendor_dlkm`
- Güvenlik yaması: `BOOT_SECURITY_PATCH := 2026-09-01`
- **init_boot AVB doğrulandı:** cihaz ağacında `BOARD_AVB_INIT_BOOT_*` yok.
  Lineage/AOSP `Makefile`, `BOARD_AVB_INIT_BOOT_KEY_PATH` boşken
  `init_boot.img` hash footer'ını `avbtool` varsayılanı `algorithm NONE` ile
  imzasız üretir ve `init_boot` descriptor'ını
  `--include_descriptors_from_image` ile ana `vbmeta.img`'e dahil eder.
  `fstab.default` da `init_boot` için `avb=vbmeta` kullanır. Ana vbmeta
  anahtarı varsayılan `testkey_rsa4096.pem` / `SHA256_RSA4096`; cihazdaki
  doğrulama anahtarıyla uyumu host'ta doğrulanamaz.

## Doğrulama sonucu ve kalan engeller

Doğrulananlar:

1. `vendor_boot` header v4: Lineage mkbootimg argümanı ve stok header kanıtı.
2. `init_boot` AVB: ayrı chain gerekmiyor; descriptor ana vbmeta'da.
3. `dt_table` alanları: stok `dtbo_a.img` ve AOSP sıfır varsayılanı.
4. Vendor ramdisk düzeni: stok CPIO'da `lib/modules` + `system/etc/fstab.default`.
5. DLKM referans ve artifact sayıları: pinned listelerle uyumlu.

Kalan engeller (cihaza dokunulmadan çözülemez):

1. **DLKM kapsamı:** system 2, KUnit 1, vendor 322, ilk-stage 66 eksik +
   5 aday aday eşleşme; eşleşen 6.18 modülleri veya kapsam kararı gerekir.
2. **Vendor ramdisk iskeleti:** uyumlu 6.18 ROM'dan init, fstab, firmware,
   vendor dosyaları, modül bağımlılık haritaları ve AOSP mkbootimg v4 üretimi.
3. **DTBO seçimi:** gerçek DTBO imajı ve bootloader/slot seçimi cihaz testi ister.
4. **AVB anahtar uyumu:** ana vbmeta/chain anahtarları cihaz doğrulamasıyla
   eşleşmeli; AVB, imza veya şifreleme doğrulaması kapatılmayacak.

`device-package.py`, bu JSON'daki board/partition/DTBO/AVB/DLKM
parametrelerini, kaynak revizyonlarını, stok kanıtı, `lineage-*.list`
sayılarını, blocklist sayılarını ve DTBO hash/boyutlarını doğrular. DLKM
temel sayıları yalnız rapor karşılaştırmasıdır; yeni artifact'te eşitlik
aranmaz. Herhangi bir parametre uyuşmazlığında staging durur; hiçbir imaj
işaretlenmez ve cihaza dokunulmaz.
