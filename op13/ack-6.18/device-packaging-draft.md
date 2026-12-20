# dodge 6.18 paketleme parametreleri — taslak

Durum: **taslak**. Cihaza dokunulmadı; imaj üretilmedi. Kaynak, sabitlenmiş
LineageOS cihaz ağaçlarıdır. Makine okunur kopya: `device-packaging-draft.json`.

## Kaynaklar

- `LineageOS/android_device_oneplus_dodge` @
  `345fc3480fa10f7952735ffc3c608545c9710aaa`
- `LineageOS/android_device_oneplus_sm8750-common` @
  `847d661973456e7d592959bbc0fc81397c57fe6c`
- `lineage-24-dodge.json` (yerel kopya bu commitleri ve board boyutlarını doğrular)
- Karşılaştırma için temiz artifact: `.freebuff/aosp-boot-50577095639`
- `stock-vendor-boot.json`: stok `vendor_boot`/`dtbo` başlık kanıtı

## Önyükleme imajları

| Alan | Değer | Kaynak |
|---|---|---|
| Boot header version | `4` (`BOARD_MKBOOTIMG_ARGS += --header_version 4`) | `BoardConfigCommon.mk:51-52` |
| Init boot header version | `4` (`BOARD_MKBOOTIMG_INIT_ARGS += --header_version 4`) | `BoardConfigCommon.mk:70-71` |
| Vendor boot header | Ayrı `BOARD_VENDOR_BOOT_HEADER_VERSION` yok; `4` varsayımı `BOARD_BOOT_HEADER_VERSION=4` ve stok `vendor_boot_header.header_version=4` kanıtına dayanır | `BoardConfigCommon.mk` + `stock-vendor-boot.json` |
| Ramdisk sıkıştırma | `lz4` (`BOARD_RAMDISK_USE_LZ4 := true`) | `BoardConfigCommon.mk:53` |
| Kernel imaj adı | `Image` | `BoardConfigCommon.mk:94` |
| Kernel base / pagesize | `0x00000000` / `4096` | `BoardConfigCommon.mk:92-93` |
| Generic kernel image | `true` | `BoardConfigCommon.mk:91` |
| Kernel cmdline | `console=ttynull log_buf_len=2M nohugevmalloc nosoftlockup qcom_geni_serial.con_enabled=0 sysctl.kernel.firmware_config.force_sysfs_fallback=1` | `BoardConfigCommon.mk:83-90` |
| Bootconfig | `androidboot.hardware=qcom`, `androidboot.hypervisor.protected_vm.supported=true`, `androidboot.load_modules_parallel=true`, `androidboot.memcg=1`, `androidboot.serialconsole=0`, `androidboot.usbcontroller=a600000.dwc3`, `androidboot.vendor.qspa=true` | `BoardConfigCommon.mk:74-81` |
| DTB bootimg'e dahil | `true` | `BoardConfigCommon.mk:56` |
| QCOM merge DTBs | `true` | `BoardConfigCommon.mk:57` |
| DTBO imajı | `TARGET_NEEDS_DTBOIMAGE := true` | `BoardConfigCommon.mk:58` |
| Kernel DT ek bayrakları | `CONFIG_OPLUS_DEVICE_DTBS=y`, `CONFIG_DODGE_DTB=y` | `BoardConfigCommon.mk:98`, dodge `BoardConfig.mk:21` |
| Recovery | Kernel recovery imajından hariç (`BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE := true`), fstab `TARGET_RECOVERY_FSTAB` | `BoardConfigCommon.mk:214-215` |

### vendor_boot ramdisk ve DLKM yükleme listeleri

| Liste | Giriş sayısı | Board değişkeni / kaynak |
|---|---:|---|
| İlk-stage vendor ramdisk | 123 | `modules.list.msm.sun` (122) + `qrtr-gunyah.ko` (`BOARD_VENDOR_RAMDISK_KERNEL_MODULES_LOAD`) |
| Vendor DLKM (`modules.load`) | 362 | `BOARD_VENDOR_KERNEL_MODULES_LOAD` |
| System DLKM (`modules.load.system_dlkm`) | 77 | `BOARD_SYSTEM_KERNEL_MODULES_LOAD` |
| KUnit (`modules.kunit`) | 18 | `SYSTEM_KERNEL_MODULES` içinde ayrıca eklenir |
| Recovery (`modules.load.recovery`) | 399 | `BOARD_VENDOR_RAMDISK_RECOVERY_KERNEL_MODULES_LOAD`; `BOOT_KERNEL_MODULES` |
| Vendor blocklist | 60 `blocklist` satırı | `modules.vendor_blocklist.msm.sun`; hem vendor DLKM hem vendor ramdisk için |
| System DLKM blocklist | 5 `blocklist` satırı | `modules.systemdlkm_blocklist.msm.sun`; `vendor_dlkm/lib/modules/system_dlkm.modules.blocklist` olarak kopyalanır (`common.mk:280`) |

Not: Board dosyası vendor ramdisk modül dizinini açıkça yazmaz; artifact düz
`/lib/modules` düzenini kullanır. Stok `vendor_boot` ramdiskinde 399 modül
vardır; bizim ilk-stage paketimiz 82 modüldür.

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

Cihaz ağacında `dt_table`, `mkdtimg`, `BOARD_PREBUILT_DTBOIMAGE` veya
`dtbo` overlay listesi yoktur. DTBO, kernel/merge script yolundan üretilir.
Cihaz ağacından gelen parametreler:

- `TARGET_NEEDS_DTBOIMAGE := true`, `BOARD_USES_QCOM_MERGE_DTBS_SCRIPT := true`
- `BOARD_INCLUDE_DTB_IN_BOOTIMG := true`
- `BOARD_DTBOIMG_PARTITION_SIZE := 25165824`
- `BOARD_KERNEL_PAGESIZE := 4096`, `BOARD_FLASH_BLOCK_SIZE := 262144`

Stok kanıt (`stock-vendor-boot.json`): `dtbo` `version=0`, `header_size=32`,
`entry_size=32`, `page_size=4096`, 6 giriş; girişlerde `id=0`, `rev=0`,
`custom=[0,0,0,0]`. Temiz artifact'te 4 taslak giriş vardır:

| # | DTBO dosyası | Boyut | SHA256 (kısa) |
|---:|---|---:|---|
| 0 | `dodge-23821-sun-overlay-T0.dtbo` | 649816 | `a15f8ac0670f8c0e...` |
| 1 | `dodge-23821-sun-overlay.dtbo` | 651093 | `9df3ae270af314b6...` |
| 2 | `dodge-23893-sun-overlay-T0.dtbo` | 649003 | `c8657284fc846e24...` |
| 3 | `dodge-23893-sun-overlay.dtbo` | 650440 | `11381558c295a081...` |

Taslak `dt_table` girişleri `id=0/rev=0/custom=[0,0,0,0]` ile bu 4 DTBO'dur;
gerçek `qcom,msm-id`/`qcom,board-id` eşleşmesi ve slot seçimi AOSP
`mkdtimg`/merge script çıktısıyla doğrulanmalıdır.

## DLKM yerleşimi taslağı

| Partition | Kaynak liste | Artifact eşleşmesi | Not |
|---|---|---|---|
| `system_dlkm` | `modules.load.system_dlkm` (77) | 75 kurulu, 0 built-in, 2 eksik: `diag.ko`, `ptp_kvm.ko` | `erofs`, `avb=vbmeta_system`, logical |
| `system_dlkm` KUnit | `modules.kunit` (18) | 17 kurulu, 1 eksik: `lib_test.ko` | `SYSTEM_KERNEL_MODULES` içinde ayrıca |
| `vendor_dlkm` | `modules.load` (362) | 39 kurulu, 1 built-in (`hwmon.ko`), 322 eksik | `erofs`, `avb=vbmeta_vendor`, logical |
| Vendor ramdisk | `modules.list.msm.sun` (122) + `qrtr-gunyah.ko` | 52 paketli, 5 aday eşleşme, 66 eksik | artifact first-stage 82 modül |
| Recovery | `modules.load.recovery` (399) | 90 kurulu/built-in, 309 eksik | stok ramdisk 399 modül |

Kaynak listeler çoklu SoC (tuna/kera/sun) ve eski sürüm adları içerir.
`lineage-vendor-dlkm.list`/`lineage-system-dlkm.list` bu commitlerdeki
listelerle aynı kümededir; `lineage-first-stage.list` yalnız `qrtr-gunyah.ko`
ekler. Blocklist dosyaları kernel kaynağındadır; cihaz ağacında yalnız yolu
vardır.

## AVB taslağı

- `BOARD_AVB_ENABLE := true`, `BOARD_AVB_MAKE_VBMETA_IMAGE_ARGS += --flags 3`
- Anahtar yolu (tümü): `external/avb/test/data/testkey_rsa4096.pem`
- Algoritma: `SHA256_RSA4096`; rollback index: `PLATFORM_SECURITY_PATCH_TIMESTAMP`
- Rollback index konumları: boot `4`, dtbo `3`, recovery `1`,
  vbmeta_system `2`, vbmeta_vendor `5`, vendor_boot `6`
- `vbmeta_system`: `system system_dlkm system_ext product pvmfw`
- `vbmeta_vendor`: `odm vendor vendor_dlkm`
- Güvenlik yaması: `BOOT_SECURITY_PATCH := 2026-09-01`

## Açık noktalar (taslak olduğu için doğrulanmalı)

1. `BOARD_VENDOR_BOOT_HEADER_VERSION` ayrı tanımlı değil; v4 varsayımı stok
   kanıtla destekleniyor, AOSP build çıktısıyla doğrulanmalı.
2. `BOARD_AVB_INIT_BOOT_*` tanımı yok; `init_boot` AVB anahtar/konumu AOSP
   varsayılanından doğrulanmalı.
3. `dt_table` giriş `id/rev/custom` ve `qcom,board-id` eşleşmesi bu taslakta
   stok varsayılanıdır; gerçek üretim `mkdtimg`/merge çıktısıyla kontrol edilmeli.
4. Vendor DLKM 322, system DLKM 2, KUnit 1 ve ilk-stage 66 aday/eksik giriş
   var; eşleşen 6.18 modülleri veya bilinçli kapsam kararı gerekir.
5. Vendor ramdisk modül dizini ve `modules.load`/`modules.dep` yerleşimi AOSP
   build tarafından üretilmeli; bu taslak yalnız Board değişkenlerini ve
   artifact'teki düz `/lib/modules` paketini gösterir.
6. AVB test anahtarı yolu cihazın mevcut doğrulama anahtarıyla uyumlu olmalı;
   doğrulama kapatılmayacak. Cihaza hiçbir şey yüklenmedi.
