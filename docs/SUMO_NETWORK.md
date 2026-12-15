# Gölcük D-130 SUMO ağı

WP03, WP02’deki ham OpenStreetMap anlık görüntüsünü **Eclipse SUMO ve netconvert 1.26.0** ile dönüştürdü. Ağ biçimi sürümü `1.20` ve konum projeksiyonu WGS84 / UTM 35N. Özgün OSM dosyasının SHA-256 değeri WP02 ile aynıdır. Harita verisi © OpenStreetMap contributors, ODbL 1.0. [OpenStreetMap telif ve lisans bilgisi](https://www.openstreetmap.org/copyright)

## Yeniden üretme ve açma

Python 3 ile `PATH` üzerinde `netconvert` ve `sumo` gerekir. Linux x86-64 ortamında Python 3.12 ve `python -m pip install eclipse-sumo==1.26.0` ile doğrulandı. Grafik arayüz için ayrıca `sumo-gui` ve bir masaüstü oturumu gerekir.

- Girdi `simulation/network/kocaeli-golcuk-d130.osm`
- Çıktı `simulation/network/kocaeli-golcuk-d130.net.xml`
- Üretim komutu `python3 scripts/generate_sumo_network.py`
- Yapısal doğrulama `python3 scripts/validate_sumo_network.py`

Üretim betiği dosya yollarını `config/project.json` üzerinden alır ve aşağıdaki seçeneklerle netconvert’i çalıştırır. WP04 hız varsayımlarını içeren tip dosyası, SUMO’nun asıl OSM tip dosyasından sonra yüklenir. Betik pip kurulumunu ve `SUMO_HOME` dizinini destekler. Çıktı geçici bir dizinde üretilir. Tarih ve yerel yolları içeren XML yorumu sabit bir açıklamayla değiştirilir, ardından dosya hedefe taşınır. Ağ öğeleri netconvert’in çıktısıdır.

```bash
netconvert --osm-files simulation/network/kocaeli-golcuk-d130.osm \
  --type-files "$SUMO_HOME/data/typemap/osmNetconvert.typ.xml,simulation/network/osm-urban-speeds.typ.xml" \
  --output-file ../golcuk-netconvert.net.xml \
  --osm.turn-lanes true --osm.lane-access true --osm.bike-access true \
  --no-turnarounds true --junctions.join false --tls.guess false --tls.join false
```

Şerit erişimi ve dönüş şeridi etiketleri içe aktarıma dahil edilir. Bisiklet erişim seçeneği kaynakta işaretlenen bisiklet yasağını korur. Tahmini U dönüşleri kapalı tutuldu. OSM sinyalleri kullanıldı ve yakın kavşaklar veya sinyaller birleştirilmedi. Diğer ayarlarda SUMO 1.26.0 OSM içe aktarma varsayılanları kullanıldı. [netconvert seçenekleri](https://eclipse.dev/sumo/docs/netconvert.html) · [OSM içe aktarma](https://eclipse.dev/sumo/docs/Networks/Import/OpenStreetMap.html)

Depo kökünden ağ ve WP04 sinyal programları birlikte açılabilir. Program dosyası yüklendiğinde `fixed_normal` başlangıçta etkin olur. [Fazlar ve doğrulama](TRAFFIC_LIGHTS.md)

```bash
sumo-gui --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
  --additional-files simulation/network/traffic-lights.add.xml
sumo --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
  --additional-files simulation/network/traffic-lights.add.xml \
  --xml-validation.net local --begin 0 --end 1 --no-step-log true --verbose true
```

SUMO-GUI’de harita ile üç sinyalize kavşak açılır. Araçlı simülasyon için trafik talebi ayrıca hazırlanacaktır.

## OSM ve SUMO kimlikleri

Eşleştirme, oluşan SUMO kavşakları, denetleyiciler ve bunların şerit bağlantıları üzerinden yapıldı. `netconvert --proj.plain-geo true` ile dışa aktarılan kavşak koordinatları OSM koordinatlarıyla `0,000001°` içinde eşleşti. Bu dönüşümde üç kimlik de kaynak OSM numarasını korudu. `simulation.intersection_ids` denetleyici kimliklerini, `simulation.intersection_mapping` fiziksel kavşak eşlemesini içerir.

| Kavşak | OSM düğümü | SUMO kavşağı | SUMO denetleyicisi | Denetlenen şerit bağlantısı |
| --- | --- | --- | --- | ---: |
| İskele Yolu | `1625834504` | `1625834504` | `1625834504` | 5 |
| Belediye Önü | `5553356464` | `5553356464` | `5553356464` | 4 |
| Donanma | `5569156222` | `5569156222` | `5569156222` | 8 |

## Ağ istatistikleri

| Öğe | Toplam | Kavşak içi öğeler hariç |
| --- | ---: | ---: |
| Kavşak | 742 | 442 |
| Kenar | 3.484 | 1.091 |
| Şerit | 3.589 | 1.145 |
| Trafik ışığı denetleyicisi | 3 | 3 |

## Trafik kuralları ve doğrulama

- **Dönüş yasağı.** Girdideki tek `type=restriction` ilişkisi `18505075` için `641775212` kavşağında `1348494725#2 → 1348495356` bağlantısı yoktur. `1348494725#2 → 1348687013` düz geçişi iki şeritte de vardır.
- **Yön ve erişim.** Yalova yönünde 17, İzmit yönünde 28 kenar boyunca kesintisiz binek araç şerit bağlantısı doğrulandı. Üç ışık D-130 düz geçişini ve yerel giriş/çıkış bağlantılarını kontrol ediyor. Açıkça etiketlenmiş 37 tek yön, 12 şerit sayısı ve 6 hız sınırı kaynak OSM ile uyumlu bulundu. `579856507` yaya yolunun iki yönünde `bicycle=no` korundu ve binek araç girişi kapalıdır.
- **Yükleme ve yeniden üretme.** Ağ ve sinyal doğrulayıcıları, SUMO’nun yerel XML şemalarıyla araçsız yükleme ve geçerli JSON kontrolü geçti. Ayrı hedefe ikinci üretim `cmp` ile aynı sonucu verdi. WP04 ağının SHA-256 değeri `e771456ea31e303b290d15837cca0a6bc8ddd53795c6eb410051d70cb4091726`. Kavşak dışındaki 1.091 kenar ve bunlar arasındaki 2.144 şerit bağlantısı WP03 ile aynı. Hız değişikliği sonucunda netconvert iki kavşak içi öğeyi yeniden düzenledi.

## Bilinen sınırlar

- D-130’un `maxspeed=50` etiketli şeritlerinde SUMO hızı 13,89 m/s. WP04, hız etiketi eksik `trunk` kesimlerine 50 km/sa, `trunk_link`, `secondary` ve `tertiary` kesimlerine 40 km/sa simülasyon varsayımı uygular. Donanma’nın `149630492` yan kolu ikinci gruptadır. Şerit dönüş bağlantıları, kaynakta ayrıntı bulunmadığında netconvert tarafından hesaplanır. Bu değerler veya bağlantılar için saha teyidi yapılmadı.
- WP03’teki Donanma yol veren yeşil uyarısı, güncel hız varsayımlarıyla yeniden üretimde görülmedi. WP04’ün her programı güneyden sola dönüşü ayrı bir korumalı fazda açar. Ağ içinde netconvert’in otomatik programları yer alır. Simülasyon için ayrı WP04 ek dosyası yüklenir.
- Netconvert bazı yerel kenarlarda keskin açı ve bağlantısız uç uyarıları verdi. Örneğin iki yöndeki `579827737` yaya yolu ile `579970638` ve `579970639` yerel kenarları çıkış bağlantısı uyarısı aldı. Kavşak çevresinde 0,20–0,34 m’ye kısalan bazı şeritlerin araçlı değerlendirmesi WP06’ya bırakıldı. Kaynaktaki önerilen demiryolu tipi ve duraksız toplu taşıma ilişkisi içe aktarılmadı.
- Ham dosya sınır kutusunu kesen yolların tamamını içerebildiğinden ağın izdüşüm sınırı yaklaşık 3,24 × 1,40 km’dir. Ham alan verisi ve geometri korundu. Bu aşamada grafik arayüz oturumu açılmadı, araç talebi ve performans deneyi çalıştırılmadı.
