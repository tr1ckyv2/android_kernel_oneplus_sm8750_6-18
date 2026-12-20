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
| Eşleşen 6.18 `system_dlkm` ve `vendor_dlkm` imajları veya tam ROM | Mevcut ROM 6.6 DLKM içeriyor; 6.18 ile karıştırılamaz. Android kullanıcı alanı ve `msm_drm.ko` için gerekli |
| Ana `vbmeta` zinciri / eşleşen imza doğrulaması | Paketteki üç imaj stokla aynı public key ile imzalı; ana vbmeta ve cihaz kabulü ayrıca doğrulanır |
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
   aynı ROM kaynağı ve imza zinciriyle üret. `vendor_boot` ramdiskine yalnız 84 first-stage modülünü,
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
