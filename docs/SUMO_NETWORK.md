# Gölcük D-130 SUMO ağı

WP03, WP02’deki ham OpenStreetMap anlık görüntüsünü **Eclipse SUMO ve netconvert 1.26.0** ile dönüştürdü. Ağ biçimi sürümü `1.20` ve konum projeksiyonu WGS84 / UTM 35N. Özgün OSM dosyasının SHA-256 değeri WP02 ile aynıdır. Harita verisi © OpenStreetMap contributors, ODbL 1.0. [OpenStreetMap telif ve lisans bilgisi](https://www.openstreetmap.org/copyright)

## Yeniden üretme ve açma

Python 3 ile `PATH` üzerinde `netconvert` ve `sumo` gerekir. Linux x86-64 ortamında Python 3.12 ve `python -m pip install eclipse-sumo==1.26.0` ile doğrulandı. Grafik arayüz için ayrıca `sumo-gui` ve bir masaüstü oturumu gerekir.

- Girdi `simulation/network/kocaeli-golcuk-d130.osm`
- Çıktı `simulation/network/kocaeli-golcuk-d130.net.xml`
- Üretim komutu `python3 scripts/generate_sumo_network.py`
- Yapısal doğrulama `python3 scripts/validate_sumo_network.py`

Üretim betiği dosya yollarını `config/project.json` üzerinden alır ve aşağıdaki seçeneklerle netconvert’i çalıştırır. Çıktı geçici bir dizinde üretilir. Tarih ve yerel yolları içeren XML yorumu sabit bir açıklamayla değiştirilir, ardından dosya hedefe taşınır. Ağ öğeleri netconvert’in çıktısıdır.

```bash
netconvert --osm-files simulation/network/kocaeli-golcuk-d130.osm \
  --output-file ../golcuk-netconvert.net.xml \
  --osm.turn-lanes true --osm.lane-access true --osm.bike-access true \
  --no-turnarounds true --junctions.join false --tls.guess false --tls.join false
```

Şerit erişimi ve dönüş şeridi etiketleri içe aktarıma dahil edilir. Bisiklet erişim seçeneği kaynakta işaretlenen bisiklet yasağını korur. Tahmini U dönüşleri kapalı tutuldu. OSM sinyalleri kullanıldı ve yakın kavşaklar veya sinyaller birleştirilmedi. Diğer ayarlarda SUMO 1.26.0 OSM içe aktarma varsayılanları kullanıldı. [netconvert seçenekleri](https://eclipse.dev/sumo/docs/netconvert.html) · [OSM içe aktarma](https://eclipse.dev/sumo/docs/Networks/Import/OpenStreetMap.html)

Depo kökünden ağın açılması ve araçsız yükleme kontrolü yapılabilir.

```bash
sumo-gui --net-file simulation/network/kocaeli-golcuk-d130.net.xml
sumo --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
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
| Kavşak | 744 | 442 |
| Kenar | 3.486 | 1.091 |
| Şerit | 3.591 | 1.145 |
| Trafik ışığı denetleyicisi | 3 | 3 |

## Trafik kuralları ve doğrulama

- **Dönüş yasağı.** Girdideki tek `type=restriction` ilişkisi `18505075` için `641775212` kavşağında `1348494725#2 → 1348495356` bağlantısı yoktur. `1348494725#2 → 1348687013` düz geçişi iki şeritte de vardır.
- **Yön ve erişim.** Yalova yönünde 17, İzmit yönünde 28 kenar boyunca kesintisiz binek araç şerit bağlantısı doğrulandı. Üç ışık D-130 düz geçişini ve yerel giriş/çıkış bağlantılarını kontrol ediyor. Açıkça etiketlenmiş 37 tek yön, 12 şerit sayısı ve 6 hız sınırı kaynak OSM ile uyumlu bulundu. `579856507` yaya yolunun iki yönünde `bicycle=no` korundu ve binek araç girişi kapalıdır.
- **Yükleme ve yeniden üretme.** Python doğrulayıcısı, SUMO’nun yerel ağ şemasıyla araçsız `0–1 s` yükleme testi ve geçerli JSON kontrolü geçti. Ayrı hedefe ikinci üretim `cmp` ile aynı sonucu verdi. Ağ SHA-256 değeri `033006258ff5c27d778d0148e084140a0530cee8bf4f5f6e4440887fb3f8aa54`.

## Bilinen sınırlar

- D-130’un `maxspeed=50` etiketli şeritlerinde SUMO hızı 13,89 m/s. Hız etiketi eksik bazı İzmit yönü ana yol kesimleri ve `149630492` numaralı Donanma yan kolu 27,78 m/s typemap varsayılanını aldı. Şerit dönüş bağlantıları, kaynakta ayrıntı bulunmadığında netconvert tarafından hesaplanır. Bu değerler veya bağlantılar için saha teyidi yapılmadı.
- Donanma’da `-149630492#10 → 579827755#11` sola dönüşü için netconvert, varsayılan programdaki yol veren yeşil ve yaklaşım hızı hakkında uyarı üretti. Ağdaki üç program netconvert’in varsayılanıdır. Sinyal fazlarının saha karşılığı ve kalibrasyonu bekliyor.
- Netconvert bazı yerel kenarlarda keskin açı, düşük dönüş hızı ve bağlantısız uç uyarıları verdi. Örneğin iki yöndeki `579827737` yaya yolu ile `579970638` ve `579970639` yerel kenarları çıkış bağlantısı uyarısı aldı. Kavşak çevresinde 0,20–0,34 m’ye kısalan bazı bağlantı şeritleri var. Bu kenarlar doğrulanan ana D-130 güzergâhını kesmiyor. Kaynaktaki önerilen demiryolu tipi ve duraksız toplu taşıma ilişkisi içe aktarılmadı.
- Ham dosya sınır kutusunu kesen yolların tamamını içerebildiğinden ağın izdüşüm sınırı yaklaşık 3,24 × 1,40 km’dir. Ham alan verisi ve geometri korundu. Bu aşamada grafik arayüz oturumu açılmadı, araç talebi ve performans deneyi çalıştırılmadı.
