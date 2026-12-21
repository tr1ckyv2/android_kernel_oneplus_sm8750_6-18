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
- CI artifact: `.freebuff/aosp-boot-50640503014` (run `50640503014`, commit
  `a38c436c3aa7dff01d095e5a0d9bd512966032b6`)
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

DTBO boyutları ve SHA256 değerleri RPMh taşımasını içeren
[50706528832 numaralı derlemeden](https://github.com/tr1ckyv2/android_kernel_oneplus_sm8750_6-18/actions/runs/50706528832)
alındı. Kaynak commit `97807f9c7`, cihaz ağacı `d77b6851f`. Dört dosya da
yerel derlemeyle birebir eşleşti. Modül karşılaştırmalarında kullanılan
`50640503014` referansı korunuyor.

| # | DTBO dosyası | Boyut | SHA256 (kısa) |
|---:|---|---:|---|
| 0 | `dodge-23821-sun-overlay-T0.dtbo` | 649792 | `bb4577a45178a720...` |
| 1 | `dodge-23821-sun-overlay.dtbo` | 651069 | `b36b6fcd889af946...` |
| 2 | `dodge-23893-sun-overlay-T0.dtbo` | 648979 | `bbe734025b32a999...` |
| 3 | `dodge-23893-sun-overlay.dtbo` | 650416 | `2be3651d4a57a1a4...` |

## DLKM yerleşimi taslağı

| Partition / liste | Referans | Artifact eşleşmesi | Not |
|---|---:|---|---|
| `system_dlkm` | 77 | 75 kurulu, 0 built-in, 2 eksik: `diag.ko`, `ptp_kvm.ko` | `erofs`, `avb=vbmeta_system`, logical |
| `system_dlkm` KUnit | 18 | 17 kurulu, 1 eksik: `lib_test.ko` | `SYSTEM_KERNEL_MODULES` içinde ayrıca |
| `vendor_dlkm` | 362 (4 kapsam dışı → etkin 358) | 39 kurulu, 1 built-in (`hwmon.ko`), 322 eksik (etkin 318) | `erofs`, `avb=vbmeta_vendor`, logical |
| Vendor ramdisk ilk-stage | 123 (13 kapsam dışı → etkin 110) | 53 paketli, 5 aday eşleşme, 65 eksik (etkin 52 eksik; adaylarla 57 açık) | artifact first-stage 84 modül |
| Recovery | 399 (17 kapsam dışı → etkin 382) | 89 kurulu + `hwmon.ko` built-in, 309 eksik (etkin 292) | stok ramdisk 399 modül |

Bu sayılar temiz artifact temelidir. `device-package.py` referans
listelerini doğrular; her artifact için kapsamı bu temele göre hesaplar,
farkı raporlar ve engelleri günceller. Yeni artifact'te eski sayılara eşitlik
aranmaz. Eksik modüller ve aday adlar paketleme engeli olarak kalır.

### Kapsam dışı: Tuna/Kera SoC modülleri

Aynı kanıtla üç referans listesindeki Tuna/Kera modülleri dodge için kapsam
dışıdır:

- **İlk-stage (13):** `pinctrl-tuna.ko`, `pinctrl-kera.ko`, `gcc-tuna.ko`,
  `gcc-kera.ko`, `gpucc-kera.ko`, `gpucc-tuna.ko`, `dispcc-tuna.ko`,
  `camcc-kera.ko`, `camcc-tuna.ko`, `tcsrcc-tuna.ko`, `qnoc-kera.ko`,
  `qnoc-tuna.ko`, `cambistmclkcc-tuna.ko`.
- **vendor_dlkm (4):** `evacc-tuna.ko`, `debugcc-kera.ko`,
  `debugcc-tuna.ko`, `videocc-tuna.ko`.
- **Recovery (17):** 13 ilk-stage modülü + yukarıdaki 4 modül.
- `system_dlkm` ve KUnit listelerinde Tuna/Kera modülü yok.
- Artifact'te Tuna/Kera modülü yok.

Kanıt:

- Stok Sun/SunP 8 DTB: 320 benzersiz compatible; içinde `tuna` veya `kera`
  geçen compatible **0**.
- Port artifact 8 DTB + 4 DTBO: 361 benzersiz compatible; içinde `tuna` veya
  `kera` geçen compatible **0**.
- Stok ramdiskteki 17 Tuna/Kera modülünün OF alias'ları `qcom,tuna-*` veya
  `qcom,kera-*` biçiminde; hiçbiri stok Sun/SunP veya port compatible
  kümeleriyle eşleşmiyor. 13 modülün stok `modules.load` içinde olması
  bağlandıkları anlamına gelmez (`debugcc-*` modüllerinin OF alias'ı yok).
- `driver-sources.tsv` ve `boot-port-dt-bindings.tsv` içinde tuna/kera satırı
  yok.

Etki:

- İlk-stage: referans 123 → etkin 110; paketli 53; eksik 65 → etkin 52;
  5 adayla birlikte etkin açık 57. Yeni artifact first-stage 84 modül içerir
  (`qcom-rpmh-regulator-legacy.ko` ve `proxy-consumer.ko` dahil).
- `vendor_dlkm`: referans 362 → etkin 358; 39 kurulu + 1 built-in; eksik
  322 → etkin 318 (kapsanan 40/358).
- Recovery: referans 399 → etkin 382; 89 kurulu + 1 built-in; eksik 309 →
  etkin 292 (kapsanan 90/382).

JSON'daki `dlkm.out_of_scope.lists` girdileri `device-package.py` tarafından
referans sayımından düşülür; `vendor_dlkm.img` engeli etkin referansı gösterir,
recovery kapsamı manifestte etkin sayılarla raporlanır.

### Aday modül incelemesi (ABI / alias)

Dört aday `.ko` dosyası aynı 6.18 artifact'inden ve aynı ABI'yi taşır:
`6.18.39-4k-dodge-dev-g17b650a4e41b-dirty SMP preempt mod_unload modversions aarch64`,
signer `Build time autogenerated kernel key`; imzalı ve `__versions` kayıtlı
(gcc 17, qnoc 6, rpmh 19, qmp-ufs 42 kayıt). Zorunlu bağımlılıkların tümü
first-stage içinde çözülür. Stok modüller 6.6.164 ABI'sindedir; 6.18'e
yüklenemez, bu yüzden aday 6.18 modülleri ve ad eşlemesi gerekir.

| Stok ad | 6.18 adayı | Alias / DT uyumu | ABI / bağımlılık | Sonuç |
|---|---|---|---|---|
| `gcc-sun.ko` | `gcc-sm8750.ko` (`gcc_sm8750`) | 8 port DTB'de `qcom,sm8750-gcc` eşleşir; stok `qcom,sun-gcc` eşleşmez | 17 `__versions`; `clk-qcom`, `icc-clk` first-stage'te | Uyumlu; modül adı farklı, load map gerekir |
| `qnoc-sun.ko` | `qnoc-sm8750.ko` (`qnoc_sm8750`) | 14 port alias'ının tümü eşleşir | 6 `__versions`; `icc-rpmh`, `icc-bcm-voter`, `qcom_rpmh`, `cmd-db` first-stage'te | Uyumlu; stok `qnoc-qos` bağımlılığı adayda yok; ad farklı |
| `rpmh-regulator.ko` | `qcom-rpmh-regulator.ko` + `qcom-rpmh-regulator-legacy.ko` | 6 ACK parent node'u modern sürücüde; 78 eski tarz vrm/arc/pbs node'u ve overlay `ldob9` legacy yardımcı modülde eşleşir | `qcom_rpmh`, `cmd-db`, `proxy-consumer` first-stage'te | `qcom-rpmh-regulator-legacy.ko` first-stage'e eklendi; ad eşlemesi devam ediyor |
| `phy-qcom-ufs-qmp-v4-sun.ko` + `phy-qcom-ufs.ko` | `phy-qcom-qmp-ufs.ko` (`phy_qcom_qmp_ufs`) | `qcom,sm8750-qmp-ufs-phy` eşleşir; node ayrıca `oneplus,dodge-qmp-ufs-phy` taşır (ikincil compatible ile bağlanır) | 42 `__versions`; zorunlu bağımlılık yok | Tek modül iki stok modülü karşılar; `modules.load` eşlemesi gerekir |

Not: `device-package.py` aday sayısını ad/alias eşleşmesi üzerinden 5 olarak
raporlar; bu sayı DT bağlanma kanıtı değildir. `rpmh-regulator` için legacy
alias kapsamı `qcom-rpmh-regulator-legacy.ko` ile kapatıldı; ad eşlemesi
(`rpmh-regulator.ko` → `qcom-rpmh-regulator*.ko`) staging sırasında korunur.

### `qcom-rpmh-regulator` vrm/pbs/arc DT incelemesi

- Port 8 temel DTB'nin her birinde 78 eski tarz düğüm var: 65
  `qcom,rpmh-vrm-regulator`, 12 `qcom,rpmh-arc-regulator`, 1
  `qcom,rpmh-pbs-regulator` (`/soc/rsc@16500000/drv@2/rpmh-regulator-*`).
  Aynı DTB'lerde 6 ACK tarzı parent var: 1 `qcom,pm8550-rpmh-regulators`
  (`regulators-b`), 4 `qcom,pm8550ve-rpmh-regulators` (`regulators-d/f/g/i`),
  1 `qcom,pm8550vs-rpmh-regulators` (`regulators-j`).
- Dört DTBO da `apps_rsc_drv2` sembolünü hedefler; bu sembol
  `/soc/rsc@16500000/drv@2` yoludur (fragment 87/88/90/91). Hedefe
  `rpmh-regulator-ldob9` vrm düğümü eklenir: compatible
  `qcom,rpmh-vrm-regulator`, `qcom,resource-name=ldob9`,
  `qcom,regulator-type=pmic5-ldo`, çocuk `regulator-pm-humu-l9`
  (`regulator-name=pm_humu_l9`). Temel port DTB'de aynı adlı düğüm de var.
- Stok Sun/SunP 8 DTB'nin her birinde aynı 78 eski tarz düğüm var; PM8550
  parent düğümü yok. Stok `rpmh-regulator.ko` ikili içinde
  `qcom,rpmh-vrm-regulator`, `qcom,rpmh-pbs-regulator` ve
  `qcom,rpmh-arc-regulator` string'leri bulunur.
- Aday `qcom-rpmh-regulator.ko` `.modinfo` içinde 32 alias var; bunlardan
  yalnız 3'ü port DT'de eşleşir ve 6 PM8550 parent düğümünü bağlar. ACK
  `qcom-rpmh-regulator.c` tablosu yalnız `qcom,pm*-rpmh-regulators`
  parent'larını kabul eder ve bu parent'ların çocuklarını tarar; vrm/pbs/arc
  compatible'ı yoktur.
- Eski düğümler ölü değil: port `sun.dtb` içinde 88 eski alt regülatörden
  14'ünün 27 harici `-supply` referansı var. Tüketici örnekleri:
  `remoteproc-cdsp` `nsp-supply`, `remoteproc-mss`/`adsp` `mx-supply` ve
  `cx-supply`, `remoteproc-spss` `sensors-supply`, `wcd939x`
  `vdd-usb-cp-supply`, `qcom,gdsc` `parent-supply`. Yeni 6 parent'ın 16 alt
  regülatöründen 8'i de referanslı; iki küme de canlı.
- Sonuç: aday yalnız 6 ACK parent'ı ve 16 alt regülatörü kapsar; 78 eski
  tarz düğümü ve overlay `ldob9` düğümünü bağlamaz. Bu kozmetik bir alias
  farkı değil, fonksiyonel boşluktur. Boot öncesi DT'yi ACK parent stiline
  dönüştürmek veya ACK sürücüsüne eski compatible desteği eklemek gerekir.

### Yol karşılaştırması: DT dönüşümü / ACK sürücüsüne eski compatible desteği

Ek DT verisi (port `sun.dtb`): 78 eski düğümde 90 alt regülatör vardır
(65 VRM kaynağında 69 çocuk, 12 ARC kaynağında 20 çocuk, PBS'te 1 çocuk).
Birden fazla çocuğu aynı RPMh kaynağına bağlayan 7 eski düğüm var:
`cxlvl` (3), `mmcxlvl` (3), `mxclvl` (3), `gmxclvl` (2), `mxlvl` (2),
`ldof1` (3), `ldog3` (3). VRM kaynakları PMIC harflerine göre dağılır:
b 18, d 6, f 4, g 6, i 5, j 5, k/m/n 7'şer LDO. Mevcut 6 ACK parent
b/d/f/g/i/j'den yalnız 16 alt regülatör içerir; bu 16 kaynak eski
node'larla aynı RPMh kaynağıdır (çift kayıt riski). Harici supply
tüketicileri (eski düğüm alt ağacı dışında) 11 eski alt regülatörde 24
referanstır: 2 VRM (`ldob15`, `ldoj2`), 22 ARC (GDSC `parent-supply`,
remoteproc `cx/mx/nsp/lcx/lmx/sensors-supply`); PBS `vrm.wcal` için 0.
Ayrıca 4 DTBO boot'ta `rpmh-regulator-ldob9` vrm düğümünü `drv@2` altına
ekler.

| Ölçüt | DT'yi ACK parent stiline dönüştürme | ACK sürücüsüne eski compatible desteği |
|---|---|---|
| ARC/PBS kapsamı | ACK modelinde ARC/PBS yok (yalnız VRM/XOB); ARC düğümleri parent stiline çevrilemez. 22 ARC supply referansı ACK rpmhpd/power-domain'e taşınmalı | ARC/PBS desteği sürücüye eklenir; tüketiciler değişmez |
| Çok çocuklu kaynaklar | ACK parent modeli kaynak başına tek çocuk kabul eder; `cxlvl`, `mmcxlvl`, `mxclvl`, `gmxclvl`, `mxlvl`, `ldof1`, `ldog3` çocukları birleştirilmeli veya tüketicileri taşınmalı | Eski node yapısı ve tüm `_ao`/`_so`/voter çocukları korunur |
| PMIC tablosu | k/m/n (7'şer LDO) mevcut 6 parent tablosunda yok; yeni tablo ve hardware tipi gerekir | Tablo gerekmez; `qcom,regulator-type` + `qcom,resource-name` kullanılır |
| DT/DTBO | Temel DTB ve 4 DTBO yeniden yazılmalı; overlay `ldob9`'u geri ekler | DT ve DTBO'lar değişmez; overlay'in eklediği `ldob9` dahil tüm eski düğümler bağlanır |
| Mevcut 6 parent | 16 kaynağı eski düğümlerle birleştirmek gerekir | Portun eklediği 6 parent (`dodge-power.dtsi`) kaldırılır; 16 etiket eski node etiketlerine çevrilir |
| Regülatör semantiği | `qcom,init-mode`/`qcom,supported-modes`/`qcom,set` ACK `regulator-*` biçimine çevrilir; mode numaraları farklı | Stok RPMh istek semantiği korunur |
| ACK eksikleri | Destek zaten yok | `cmd-db` (adres/aux/slave id), `rpmh_write`, ARC level mapping (rpmhpd örneği) ACK'te var. Proxy-consumer ve debug helper ACK'te yok; `qcom,set=3` için active+sleep vote kapsamı netleştirilmeli |

Öneri: **ACK sürücüsüne eski compatible desteği eklemek daha güvenlidir.**
DT ve DTBO değişmez; stok sun.dtb/overlay yapısı korunur; ARC/PBS ve çok
çocuklu kaynaklar doğrudan desteklenir. DT dönüşümü tek başına ARC/PBS
yüzünden yeterli değildir ve boot kritik voltaj/mode semantiğini değiştirir.
Sürücü yolu uygulandı: ACK'e `qcom-rpmh-regulator-legacy.ko` olarak legacy
VRM/ARC/XOB/PBS desteği eklendi; `proxy-consumer.ko` ACK staging'ine ve
first-stage köklerine alındı. Portun eklediği 6 ACK parent (`dodge-power.dtsi`)
kaldırıldı, 16 tüketici etiketi orijinal vendor etiketlerine döndürüldü ve
`check-dt.py` legacy düğüm/etiket kontrolleriyle güncellendi. Stok RPMh
active+sleep vote semantiği korunur; `qcom,set=3` davranışı cihaz dmesg
kontrolünde ayrıca doğrulanacak.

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

1. **DLKM kapsamı:** system 2, KUnit 1 eksik. Tuna/Kera kapsam dışı
   çıkarılınca etkin durum: `vendor_dlkm` 318 eksik (40/358 kapsanan),
   recovery 292 eksik (90/382 kapsanan), ilk-stage 52 eksik + 5 aday = 57
   açık (artifact `aosp-boot-50640503014`, CI run `50640503014`).
   `qcom-rpmh-regulator-legacy.ko` ve `proxy-consumer.ko` derlenip first-stage'e
   paketlendi; 78 eski tarz vrm/arc/pbs düğümü ve overlay `ldob9` artık
   yardımcı modülle bağlanır, `check-dt.py` legacy kontrolleri CI'da geçti.
   UFS PHY'de iki stok modül tek adaya eşleniyor; bu ad eşlemesi boot öncesi
   çözülmelidir.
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
