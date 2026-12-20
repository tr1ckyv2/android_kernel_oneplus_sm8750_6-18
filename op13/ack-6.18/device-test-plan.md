# OnePlus 13 (dodge) 6.18 cihaz testi güvenli planı

Bu belge yalnızca plan ve ön koşul çıkarımıdır. Cihaza bir şey yüklenmedi,
flaşlanmadı veya bağlanmadı. Kaynak: `origin/port-6.18` `d56cd19a5` ve
`.freebuff/aosp-boot-50640503014` artifact'ı (CI run `50640503014`, commit
`a38c436c3`). Hazır test paketi:
`OnePlus13-dodge-ACK-6.18-d56cd19a5-test-package/`. Cihaz testi için paketi
veya `origin/port-6.18` üzerinden yeniden üretilen artifact'ı aynı commit/SHA
ile doğrula.

## Değişmeyen güvenlik kuralları

- AVB, imza, şifreleme veya doğrulama kontrolleri kapatılmaz.
- 6.6 ve 6.18 modülleri karıştırılmaz.
- İlk 6.18 açılışında servis modülleri ve `msm_drm.ko` yüklenmez.
- `device-module-check.sh` önce yalnız check-only çalışır; `--load` ayrı ve
  açık bir onay ister.
- Bilinmeyen imaj veya imza uyuşmazlığında flaşlama durur; doğrulama
  kapatılmaz.

## Gerekli dosyalar

### Hazır test paketi (`d56cd19a5`)

`OnePlus13-dodge-ACK-6.18-d56cd19a5-test-package/` CI artifact'ı
`50640503014` kullanılarak hazırlandı. Cihaza yüklenmedi. Paket içinde
`boot.img`, `vendor_boot.img`, `dtbo.img`, `manifest.json` ve `README.txt`
vardır; stok yedekler kök dizinde değiştirilmedi.

| İmaj | Boyut (bayt) | SHA256 | İçerik |
|---|---:|---|---|
| `boot.img` | 100663296 | `949b1e63eea565ded40d53efe3b4632803f7f8fe31dbb38eff18f01cdbb29138` | 6.18 kernel (`aosp-boot-50640503014/Image`), cmdline boş, header v4 |
| `vendor_boot.img` | 100663296 | `c3a09911c270e2ca5dec5654284c1777fd1fac2a8b48874e795373633aa4cf5a` | 84 first-stage modül, 8 staged DTB, 5 stok DTB, LZ4 legacy ramdisk, header v4 |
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
| `boot.img` | 43274240 | `6baa293b2c01be7acc84b96706fa36336f91120dfa3adc202a28cc609b2e6cd1` | `avbtool verify_image`: imza ve hash geçti |
| `vendor_boot.img` | 30171136 | `da8101eba5267fd29501e243b5ee73a4705e0610df10ae29eacc03ab9bc9f21c` | `avbtool verify_image`: imza ve hash geçti |
| `dtbo.img` | 2600960 | `ba5db3769de8ff52cf36befdee0d915a7c08312a1ddd061fca20653578b7b592` | `avbtool verify_image`: imza ve hash geçti |

Üç imaj da AVB footer içerir; doğrulama açıktır. Ana vbmeta zincirinin ve
bootloader kabulünün cihazda doğrulanması gerekir; bu doğrulama kapatılmaz.
Paket `.freebuff/build_avb_package.py` ve `.freebuff/tools/avbtool.py` ile
yeniden üretilebilir.

#### Stok vbmeta zinciri ve testkey uyum riski

İnceleme kaynağı: `.freebuff/devdump/vbmeta_a.bin` (stok ana vbmeta'nın
4096 baytlık baş kısmı) ve pinli
`LineageOS/android_device_oneplus_sm8750-common@847d6619`
`BoardConfigCommon.mk` satır 232-265. Stok ana vbmeta `avbtool 1.4.0`,
`SHA256_RSA4096`, rollback index `0`, location `0`, flags `3`. Toplam imaj
boyutu 9216 bayt; 4096 baytlık dump kesildiği için son descriptor'lar
görünmüyor.

| Partition | Stok ana vbmeta'da kayıt | Kanıt | Anahtar SHA1 | Rollback location |
|---|---|---|---|---:|
| `boot` | Chain partition descriptor | `vbmeta_a.bin` baş kısmında doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 4 |
| `dtbo` | Chain partition descriptor | `vbmeta_a.bin` baş kısmında doğrudan okundu | `2597c218aae470a130f61162feaae70afd97f011` | 3 |
| `vendor_boot` | Chain partition descriptor | BoardConfig `BOARD_AVB_VENDOR_BOOT_KEY_PATH`; descriptor kuyruğu dump'ta yok | `2597c218aae470a130f61162feaae70afd97f011` | 6 |
| `recovery` | Chain partition descriptor | `vbmeta_a.bin` baş kısmında doğrudan okundu | `a3a134f0796a3e63093d8063f7eee7564d6ed0e3` | 1 |

Yani `boot`, `dtbo` ve `vendor_boot` doğrudan ana vbmeta hash descriptor'u
değil, **chain partition** olarak kayıtlıdır. BoardConfig ayrıca
`vbmeta_system` (location 2) ve `vbmeta_vendor` (location 5) için testkey
chain'i tanımlar. Üç imajımızın public key SHA1'i
`2597c218aae470a130f61162feaae70afd97f011`; stok boot/vendor_boot/dtbo
footer'ları ile ana vbmeta'daki boot/dtbo chain anahtarı aynıdır.

Risk değerlendirmesi:

- **boot / dtbo: düşük risk.** Ana vbmeta'daki chain descriptor doğrudan
  okundu. Anahtar, rollback location ve imajın kendi rollback index'i
  (`1796083200`) stokla aynı. İmaj flags değeri `0`; ana vbmeta flags `3`
  stok durumudur ve tarafımızca değiştirilmedi.
- **vendor_boot: düşük-orta risk.** BoardConfig bunu testkey chain'i ve
  location 6 olarak tanımlıyor. Stok `vendor_boot` footer'ı da aynı testkey
  SHA1'ine sahip. Ancak 4096 baytlık dump ana vbmeta'nın son chain
  descriptor'larını içermiyor. Tam dump veya stock ROM ile kuyruk doğrulanmadan
  bu maddede kesinlik yoktur; gizli bir doğrudan hash descriptor varsa yeni
  `vendor_boot.img` reddedilir. Cihaza dokunmadan tam dump alınana kadar bu
  risk açık kalır.
- **Rollback ve flags: düşük risk.** Üç imajın rollback index'i stok
  değerle aynı (`1796083200`); boot location 4, dtbo location 3,
  vendor_boot location 6 board config ile uyumlu. İmajlarda verification veya
  hashtree disable flag'i yok.
- **Ana vbmeta: değiştirilmemeli.** `vbmeta.img` paketine dokunulmadı.
  Bootloader kabulü cihazda test edilmedi. İleride `system_dlkm` ve
  `vendor_dlkm` için `vbmeta_system` (location 2) ve `vbmeta_vendor`
  (location 5) testkey ile yeniden üretilmeli; ana vbmeta'ya dokunmadan
  mevcut testkey chain'ine bağlanmalıdır.
- **`init_boot`: ayrı risk.** BoardConfig `BOARD_AVB_INIT_BOOT_*` chain'i
  tanımlamıyor. AOSP derlemesi init_boot'u ana vbmeta'ya descriptor olarak
  ekler. Bu yüzden yeni `init_boot.img` ana vbmeta'yı değiştirmeden
  kullanılamaz; bu pakette init_boot yoktur.

Sonuç: Üç imaj mevcut stok ana vbmeta ile anahtar ve rollback açısından
uyumlu görünüyor. `boot` ve `dtbo` için kanıt doğrudan; `vendor_boot` için
kanıt güçlü ama dump kesintisi nedeniyle tam değil. AVB doğrulaması açık
kalır; ana vbmeta değiştirilmez. Cihaz testinden önce tam stok vbmeta dump'ı
veya stok ROM ile chain descriptor kuyruğu doğrulanmalıdır.

### Mevcut artifact içeriği

| Dosya / dizin | Durum | Amaç |
|---|---|---|
| `Image` | var | 6.18 kernel (release `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`) |
| `sun*.dtb` (8 adet) | var | Sun/SunP ve thermal/v2 taban DTB'leri |
| `dodge-23821-*.dtbo`, `dodge-23893-*.dtbo` (4 adet) | var | dodge overlay DTBO'ları; 23821/23893 ve T0/standart varyantları |
| `aosp-first-stage/lib/modules/` | var | 84 modül, `modules.load`/`modules.dep`/`modules.builtin`; düz `/lib/modules` düzeni |
| `aosp-kernel/lib/modules/6.18.39-.../` | var | 228 in-tree modül; DLKM imajı değil, dizin |
| `vendor-modules/*.ko` | var | 11 OnePlus servis modülü; ilk açılışta ramdisk'e konmaz |
| `msm_drm.ko` | var | 33 MB display modülü; display testi ayrı aşama |
| `vendor-modules/device-manifest.tsv`, `load-order.txt`, `service-modules.json` | var | SHA, vermagic, CRC, sıra ve cihaz kontrolü |
| `boot-chain-audit.md`, `boot-partition-plan.json`, `rom-boot-readiness.json` | var | Denetim ve eksik kapsama raporları |

### Henüz üretilmemiş / dışarıdan gerekli dosyalar

| Gereken | Neden |
|---|---|
| `init_boot.img` | Header v4, 4096 sayfa boyutu; boot zinciri parçası (paket dışında ayrıca gerekli) |
| Eşleşen 6.18 `system_dlkm` ve `vendor_dlkm` imajları veya tam ROM | Mevcut ROM 6.6 DLKM içeriyor; 6.18 ile karıştırılamaz. Android kullanıcı alanı ve `msm_drm.ko` için gerekli. Eksik analizi aşağıdaki bölümdedir |
| Ana `vbmeta` zinciri / `vbmeta_system` ve `vbmeta_vendor` | Paketteki üç imaj stok chain partition'larla aynı testkey'i kullanır; tam stok vbmeta kuyruğu ve yeni DLKM zincirleri ayrıca doğrulanır |
| Aynı imza zinciriyle üretilmiş test ROM/imajları | AVB kapatılmadan açılış için gerekli; imza uyuşmazsa plan durur |
| Bilinen iyi 6.6 LineageOS ROM ZIP'i ve boot/vendor_boot/dtbo/init_boot kopyaları | Geri dönüş için önceden doğrulanacak |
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

Kaynak: `.freebuff/aosp-boot-50640503014` içindeki `system-dlkm-coverage.tsv`,
`vendor-dlkm-coverage.tsv` ve `kernel.config`. Bu bölüm yalnız host analizi
ve hazırlık adımlarıdır; cihaza dokunulmadı.

### `system_dlkm`

Referans 77 modül. 75'i derlenmiş ve `aosp-kernel/lib/modules/...` içinde
hazır; 2'si eksik: `diag.ko` ve `ptp_kvm.ko`.

| Modül | ACK kaynağı | Ayar / durum | Öncelik |
|---|---|---|---|
| `ptp_kvm.ko` | `drivers/ptp/ptp_kvm_arm.c` + `ptp_kvm_common.c` | `CONFIG_PTP_1588_CLOCK=m`, `CONFIG_KVM=y`; yalnız `CONFIG_PTP_1588_CLOCK_KVM` kapalı | Kolay: `=m` yap, derle |
| `diag.ko` | ACK ağacında yok | Vendor diag sürücüsü; açılış için zorunlu değil | Erteleme / vendor kaynağından port |

`ptp_kvm` KVM misafiri saat sürücüsüdür; boot kapısı değildir. `diag.ko`
tanılama kanalıdır; ilk 6.18 açılışını engellememelidir. `system_dlkm`
imajı için 75 hazır modül paketlenebilir; `ptp_kvm.ko` derlenince eklenir.

### `vendor_dlkm`

Referans 362 satır. 4 Tuna/Kera modülü kapsam dışıdır (`evacc-tuna`,
`debugcc-kera`, `debugcc-tuna`, `videocc-tuna`). Etkin referans 358.

- 39 modül doğrudan derlenmiş; 2 aday eşleşme var (`qcom_stats` ->
  `qcom_rpmh_stats_v4`, `rproc_qcom_common` -> `qcom_common`); 1 modül
  built-in (`hwmon.ko`, ayrı modül olarak paketlenemez).
- Ham 320 `missing` satırı vardır. Bunların 4'ü Tuna/Kera, 4'ü zaten harici
  derlenmiş (`msm_drm.ko` ve servis modülleri `oplus_bsp_tp_notify.ko`,
  `oplus_bsp_fpga_notify.ko`, `oplus_trackpoint_report.ko`). Kalan 312
  modülün derlenmesi gerekir.
- 312 modülün yaklaşık 117'sinin kaynak dosyası ACK ağacında var; bunlar
  çoğunlukla ayar açılarak derlenebilir. Yaklaşık 195'i vendor kaynağındadır
  (pinli OnePlusOSS deposu veya yeni port).

| Öncelik | Kapsam | Adet | Temsili modüller |
|---|---|---:|---|
| 0 | `system_dlkm` eksikleri | 2 | `ptp_kvm`, `diag` |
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

### Cihaza dokunmadan uygulanabilir hazırlık adımları

1. `op13/ack-6.18/dodge.config` içine ilk dalga ayarları ekle:
   `CONFIG_PTP_1588_CLOCK_KVM=m` ve kaynak dosyası ACK'te olan P1
   ayarları (`CONFIG_MSM_SYSSTATS`, `CONFIG_QCOM_SHOW_RESUME_IRQ`,
   `CONFIG_QCOM_CPUSS_SLEEP_STATS`, `CONFIG_CPU_IDLE_GOV_QCOM_LPM`,
   `CONFIG_INPUT_QPNP_POWER_ON`, `CONFIG_QCOM_SPMI_ADC5_GEN3`,
   `CONFIG_QCOM_VADC_COMMON`, `CONFIG_QTI_GLINK_ADC`,
   `CONFIG_MFD_I2C_PMIC`, `CONFIG_SERIAL_MSM_GENI`, `CONFIG_I2C_MSM_GENI`,
   `CONFIG_SPI_MSM_GENI`, `CONFIG_I3C_MASTER_MSM_GENI`,
   `CONFIG_MSM_GPI_DMA`, `CONFIG_QCOM_PCIE_PDC`, `CONFIG_USB_MSM_SSPHY_QMP`,
   `CONFIG_USB_MSM_EUSB2_PHY`, `CONFIG_USB_M31_MSM_EUSB2_PHY`,
   `CONFIG_QTI_PMIC_EUSB2_REPEATER`, `CONFIG_USB_REPEATER`,
   `CONFIG_USB_REDRIVER`, `CONFIG_UCSI_QTI_GLINK`,
   `CONFIG_QTI_ALTMODE_GLINK`, `CONFIG_QTI_PMIC_GLINK`,
   `CONFIG_REGULATOR_QTI_FIXED_VOLTAGE`, `CONFIG_REGULATOR_QCOM_AMOLED`,
   `CONFIG_INPUT_QCOM_HV_HAPTICS`, `CONFIG_LEDS_QCOM_FLASH`,
   `CONFIG_LEDS_QTI_FLASH`, `CONFIG_LEDS_QPNP_VIBRATOR_LDO`). Bu ayarların
   çoğu `arch/arm64/configs/vendor/sun_le.config` içinde zaten var; derleme
   hatalarını CI'da modül modül temizle.
2. Kaynağı ACK dışında olan P1 modüllerini (`dwc3-msm`, `pci-msm-drv`,
   `q2spi-geni`, `smem-mailbox`, `haptic_feedback`, `leds_aw210xx_algo`,
   `oplus_haptic`) pinli vendor kaynaklarından (`reference-sources.json`:
   sm8850-vendor `5ab2a689...`, sm8750-vendor `d50b305...`) `stage.sh` ile
   sahnele. `dwc3-msm` ve `pci-msm-drv` ADB/USB ve PCIe için yüksek öncelikli;
   iki ayrı `dwc3` sürücüsünü karıştırma.
3. `system_dlkm` için 75 hazır modülü ve `ptp_kvm.ko`'yu düz
   `/lib/modules/6.18.39-4k-dodge-dev-g17b650a4e41b-dirty/` düzeninde paketle;
   `depmod` ve `modules.load` üret; erofs imajını AVB testkey ile imzala ve
   `avbtool verify_image` ile doğrula. `diag.ko` ilk imajı bloke etmesin.
4. `vendor_dlkm` için 39 hazır modül, 2 aday eşleşme, 4 harici modül
   (`msm_drm.ko` ve üç servis modülü) ve yeni derlenen P1 modüllerini tek
   partition'da mükerrer olmadan topla. Aday eşleşmelerin adlarını ve
   bağımlılıklarını doğrula. İmajı `vbmeta_vendor` (location 5) testkey
   zinciriyle imzala; rollback index `1796083200` kalsın, AVB kapatılmasın.
   P2-P4 modülleri ilk vendor_dlkm imajına zorla eklenmesin.
5. Değişiklikleri `port-6.18` üzerinde commit edip CI'da
   `persistent-baseline.yml target=aosp-boot` çalıştır. Yeni artifact'ta
   `system-dlkm-coverage.tsv` (2 eksik -> `ptp_kvm` kapanmalı) ve
   `vendor-dlkm-coverage.tsv` (P1 kapanışı) sayılarını karşılaştır. CI
   artifact'ından yeni staging üret; tüm `ko` dosyalarında release/vermagic,
   SHA256, bağımlılık sırası ve AVB footer kontrolü yap.
6. Cihaz testi kapısı: tam stok `vbmeta_a` chain descriptor kuyruğu (özellikle
   `vendor_boot`) doğrulanmadan ve DLKM imajları AVB doğrulamasından geçmeden
   flash yapma. Bu adımların hiçbiri cihaza dokunmaz; cihaz testi ayrı onay
   ister.

## Güvenli test sırası

### A. Cihaza dokunmadan hazırlık

1. `origin/port-6.18` `a38c436c3` üzerinden yeni `aosp-boot` artifact'ı üret.
   `kernel.release`, `revisions.txt`, `aosp-first-stage-modules.tsv` ve
   `service-modules.json` değerlerini bu plandaki değerlerle karşılaştır.
2. Paketleme girdileri için `python3 op13/ack-6.18/device-package.py
   <aosp-boot-output> --out <staging>` çalıştır. Bu araç staging ağacı,
   `packaging-manifest.json` ve `packaging-readiness.tsv` üretir; imaj
   oluşturmaz. Hazır `d56cd19a5` paketi kullanılıyorsa boot/vendor_boot/dtbo
   yeniden üretilmez; yalnız eksik `init_boot` ve eşleşen 6.18 DLKM imajlarını
   aynı ROM kaynağı ve imza zinciriyle üret; DLKM hazırlığı için aşağıdaki
   bölümü izle. `vendor_boot` ramdiskine yalnız 84 first-stage modülünü,
   `modules.load` ve depmod dosyalarını koy. Servis modüllerini ve
   `msm_drm.ko`'yu ramdisk'e koyma. Header/ramdisk/sayfa ayarlarını
   `lineage-24-dodge.json` ile doğrula. Üretilen her imajın SHA256 değerini
   kaydet.
3. Cihazdan yalnız okuma ile mevcut durumu kaydet: çalışan kernel, build
   parmak izi, varsa aktif slot, `/proc/device-tree/model` ve `compatible`,
   `/proc/modules` listesi. Hangi dodge varyantı olduğunu (23821/23893,
   T0/standart) bu kayıtla eşleştir. Verileri yedekle ve bilinen iyi 6.6
   ROM'a dönüş yolunu doğrula.
4. Hazır paketi kullanmadan önce `sha256sum` ile üç imajın hash'ini yukarıdaki
tabloyla karşılaştır ve `avbtool verify_image --key testkey_rsa4096.pem`
ile AVB imzasını doğrula. Batarya ve USB bağlantısını kontrol et;
bilinmeyen/eksik imzayla flaşlama yapma.

### B. İlk 6.18 açılışı (modül yüklemeden)

5. Yalnız A adımında üretilen eşleşen test paketini imza/AVB doğrulaması
   geçtikten sonra kullan. İlk açılışta servis modülleri ve display modülü
   yüklenmez.
6. Başarı kapısı: ADB kabuğu açılıyor, `uname -r` tam olarak
   `6.18.39-4k-dodge-dev-g17b650a4e41b-dirty`, `/proc/modules` içinde 10
   ön koşul var, `dmesg` içinde kritik hata yok, ramoops/DODGE-STAGE kaydı
   okunabiliyor. Başarısızsa dur; pstore/dmesg kaydını al ve bilinen iyi 6.6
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

## Geri dönüş planı

- **Flaş öncesi:** Bilinen iyi 6.6 LineageOS ROM ZIP'ini ve ilgili
  boot/init_boot/vendor_boot/dtbo/vbmeta/DLKM/super yedeklerini doğrula.
  Hangi slotun aktif olduğunu kaydet; slot değiştirme veya bootloader açma
  işlemi yapma.
- **AVB/imza hatası:** Doğrulamayı kapatma. Dur ve aynı imza zinciriyle
  imajları yeniden üret; olmazsa bilinen iyi ROM'a dön.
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
