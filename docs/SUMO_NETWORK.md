# Gölcük D-130 SUMO ağı

WP03, WP02’deki ham OpenStreetMap anlık görüntüsünü **Eclipse SUMO ve netconvert 1.26.0** ile dönüştürdü. WP06-R1, Donanma’da iki bitişik düğümü yerel bir ağ yamasıyla tek çatışma alanına dönüştürdü. Ağ biçimi sürümü `1.20` ve konum projeksiyonu WGS84 / UTM 35N. Özgün OSM dosyasının SHA-256 değeri WP02 ile aynıdır. Harita verisi © OpenStreetMap contributors, ODbL 1.0. [OpenStreetMap telif ve lisans bilgisi](https://www.openstreetmap.org/copyright)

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

Şerit erişimi ve dönüş şeridi etiketleri içe aktarıma dahil edilir. Bisiklet erişim seçeneği kaynakta işaretlenen bisiklet yasağını korur. Tahmini U dönüşleri kapalı tutuldu. İlk dönüşümde OSM sinyalleri kullanılır ve otomatik kavşak/sinyal birleştirme kapalıdır. Diğer ayarlarda SUMO 1.26.0 OSM içe aktarma varsayılanları kullanıldı. [netconvert seçenekleri](https://eclipse.dev/sumo/docs/netconvert.html) · [OSM içe aktarma](https://eclipse.dev/sumo/docs/Networks/Import/OpenStreetMap.html)

### Donanma yerel ağ yaması

İlk dönüşümden sonra betik iki netconvert adımı daha çalıştırır. Düğüm dosyası sadece `5569156222` ve `1625789642` düğümlerini `donanma_joined` olarak birleştirir. Bağlantı dosyası, yeni düğümdeki 10 giriş-çıkış şerit eşleşmesini sabitler. Sinyal bağlantı dosyası, sekiz denetimli hareketi özgün indekslerine bağlar. Betik geçici sinyal dosyasına `fixed_normal` fazlarını varsayılan `0` programı olarak ekler. Hedef ağ, deneme dosyaları olmadan yeniden üretilebilir. [Netconvert düğüm ve bağlantı tanımları](https://eclipse.dev/sumo/docs/Networks/PlainXML.html)

| Sıra | İşlenen dosya veya seçenek |
| --- | --- |
| 1 · OSM dönüşümü | Yukarıdaki OSM komutu, geçici `base.net.xml` çıktısı |
| 2 · Birleştirme | `--sumo-net-file base.net.xml --node-files simulation/network/donanma-r1.nod.xml`, geçici `joined.net.xml` çıktısı |
| 3 · Bağlantılar ve indeksler | `--sumo-net-file joined.net.xml --connection-files simulation/network/donanma-r1.con.xml --tllogic-files resolved.tll.xml`, hedef ağ çıktısı |

Son iki adımda `--no-turnarounds true --junctions.join false --tls.guess false --tls.join false` kullanılır. `resolved.tll.xml`, `donanma-r1.tll.xml` ve mevcut sabit programdan betik tarafından geçici olarak oluşturulur. `149630492#10` ve `-149630492#10` üzerindeki dört yol, yeni düğümün iç hareketlerine katılır. Kuzeyden İzmit yönüne geçişin 14,86 m’deki iç bekleme noktası, eski komşu düğüm girişine karşılık gelir. İzmit yönündeki iki düz hareketin sinyalsiz durumu korunur. Bu hareketler, birleşik düğümde çakışan kontrollü hareketlere SUMO’nun yol verme matrisi üzerinden tepki verir. Güneydeki mevcut sinyal programı, bileşik hareketleri bağlantı adacığına girmeden ortak alanın girişinde tutar. Bu bekleme noktaları simülasyon modelinin parçasıdır. [Kök neden ve doğrulama](SIMULATION_VALIDATION.md)

Depo kökünden ağ ve WP04 sinyal programları birlikte açılabilir. Program dosyası yüklendiğinde `fixed_normal` başlangıçta etkin olur. [Fazlar ve doğrulama](TRAFFIC_LIGHTS.md)

```bash
sumo-gui --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
  --additional-files simulation/network/traffic-lights.add.xml
sumo --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
  --additional-files simulation/network/traffic-lights.add.xml \
  --xml-validation.net local --begin 0 --end 1 --no-step-log true --verbose true
```

SUMO-GUI’de harita ile üç sinyalize kavşak açılır. Araçlı inceleme için depo kökünden `sumo-gui -c simulation/scenarios/normal-seed42.sumocfg` çalıştırılabilir.

## OSM ve SUMO kimlikleri

Eşleştirme, SUMO denetleyicileri ve şerit bağlantıları üzerinden doğrulandı. İlk dönüşümde üç sinyal düğümü OSM kimliklerini ve koordinatlarını korudu. R1’de Donanma’nın iki kaynak düğümü aynı birleşik SUMO kimliğine karşılık gelir. `simulation.intersection_ids` denetleyici kimliklerini, `simulation.intersection_mapping` fiziksel kavşak eşlemesini içerir.

| Kavşak | OSM düğümü | SUMO kavşağı | SUMO denetleyicisi | Denetlenen şerit bağlantısı |
| --- | --- | --- | --- | ---: |
| İskele Yolu | `1625834504` | `1625834504` | `1625834504` | 5 |
| Belediye Önü | `5553356464` | `5553356464` | `5553356464` | 4 |
| Donanma | `5569156222` ve bitişik `1625789642` | `donanma_joined` | `donanma_joined` | 8 |

## Ağ istatistikleri

| Öğe | Toplam | Kavşak içi öğeler hariç |
| --- | ---: | ---: |
| Kavşak | 741 | 441 |
| Kenar | 3.480 | 1.089 |
| Şerit | 3.585 | 1.143 |
| Trafik ışığı denetleyicisi | 3 | 3 |

## Trafik kuralları ve doğrulama

- **Dönüş yasağı.** Girdideki tek `type=restriction` ilişkisi `18505075` için `641775212` kavşağında `1348494725#2 → 1348495356` bağlantısı yoktur. `1348494725#2 → 1348687013` düz geçişi iki şeritte de vardır.
- **Yön ve erişim.** Yalova yönünde 17, İzmit yönünde 28 kenar boyunca kesintisiz binek araç şerit bağlantısı doğrulandı. Üç ışık D-130 düz geçişini ve yerel giriş/çıkış bağlantılarını kontrol ediyor. Açıkça etiketlenmiş 37 tek yön, 12 şerit sayısı ve 6 hız sınırı kaynak OSM ile uyumlu bulundu. `579856507` yaya yolunun iki yönünde `bicycle=no` korundu ve binek araç girişi kapalıdır.
- **Yükleme ve yeniden üretme.** Ağ ve sinyal doğrulayıcıları, SUMO’nun yerel XML şemalarıyla araçsız yükleme ve geçerli JSON kontrolü geçti. Ayrı hedefe ikinci üretim `cmp` ile aynı sonucu verdi. R1 ağının SHA-256 değeri `964a0b936fa621e8b2dfea72fa7972d19a8e2fae35aebe2c819169b63f37af4f`. Önceki ağın yerel yolları yeni iç hareketlere eşlenerek 2.142 dış şerit bağlantısının tamamı karşılaştırıldı. Kalan 1.089 dış kenarda şerit sayısı, şerit hızları ve erişim sınıfları korundu.

## Bilinen sınırlar

- D-130’un `maxspeed=50` etiketli şeritlerinde SUMO hızı 13,89 m/s. WP04, hız etiketi eksik `trunk` kesimlerine 50 km/sa, `trunk_link`, `secondary` ve `tertiary` kesimlerine 40 km/sa simülasyon varsayımı uygular. Donanma’nın `149630492` yan kolu ikinci gruptadır. Şerit dönüş bağlantıları, kaynakta ayrıntı bulunmadığında netconvert tarafından hesaplanır. Bu değerler veya bağlantılar için saha teyidi yapılmadı.
- WP03’teki Donanma yol veren yeşil uyarısı, güncel hız varsayımlarıyla yeniden üretimde görülmedi. WP04’ün her programı güneyden sola dönüşü ayrı bir korumalı fazda açar. Ağda İskele Yolu ve Belediye Önü için otomatik varsayılan program, Donanma için `fixed_normal` fazlarından türetilen varsayılan program bulunur. Senaryolar, `fixed_normal` kimliğini ek dosyadan yükler.
- Netconvert bazı yerel kenarlarda keskin açı ve bağlantısız uç uyarıları verdi. Örneğin iki yöndeki `579827737` yaya yolu ile `579970638` ve `579970639` yerel kenarları çıkış bağlantısı uyarısı aldı. İskele Yolu ve Belediye Önü yakınındaki bazı kısa şeritler üç sabit zamanlı koşuda kullanıldı. Tüm olası hareket bileşimleri için saha verisi ve ayrı test yoktur. Kaynaktaki önerilen demiryolu tipi ve duraksız toplu taşıma ilişkisi içe aktarılmadı.
- Ham dosya sınır kutusunu kesen yolların tamamını içerebildiğinden ağın izdüşüm sınırı yaklaşık 3,24 × 1,40 km’dir. Ham alan verisi korundu. Birleşim Donanma’daki yerel şerit uçları ve iç bağlantıları değiştirir. Bu revizyonda araçlı doğrulama başsız SUMO’da yürütüldü.
