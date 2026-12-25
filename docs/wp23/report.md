# Gölcük D-130’da eşik tabanlı adaptif sinyal kontrolü

**Eşleştirilmiş SUMO deneyleri ve canlı akış ölçümleri**

## Özet

Kocaeli’nin Gölcük ilçesinde D-130 üzerindeki üç bağlantılı kavşak için önceden tanımlı planları seçen bir adaptif denetleyici incelendi. Normal talep, ana yol talep artışı ve yan yol talep artışı üçer tohumla, sabit ve adaptif modlarda çalıştırıldı. Eşleştirilmiş 18 koşunun her biri 1.800 simülasyon saniyesini kapsadı. Adaptif modda 214 doğrulanmış program uygulaması ve en yeni kaynak örneğine göre 7,43 sn p95 uygulama gecikmesi kaydedildi. Yolculuk beklemesi ve duruş ölçümleri bazı koşullarda düşerken ortalama kavşak kuyruğu üç senaryoda da arttı. Sonuçlar bu ağ ve sentetik talep profilleri için betimleyicidir.

## 1. Problem ve araştırma soruları

Sabit zamanlı planlar ani talep artışları sırasında mevcut yeşil sürelerini korur. Bu çalışmada canlı telemetriyle çalışan eşik temelli bir denetleyicinin beklemeyi, kuyruğu, seyahat süresini, varış hızını, ortalama hızı ve duruş sayısını nasıl değiştirdiği incelendi. Akışın ne ölçüde eksiksiz kaldığı ve kaynak gözleminden programın doğrulanmış uygulanmasına ne kadar süre geçtiği de ölçüldü. Kararlar önceden tanımlı kurallar ve programlarla verildi.

## 2. Çalışma alanı ve veri

Çalışma alanı **Gölcük, Kocaeli, Türkiye**. D-130’un yaklaşık 1,29 km’lik kent içi kesiminde doğudan batıya İskele Yolu, Belediye Önü ve Donanma kavşakları yer alır. Ham OpenStreetMap anlık görüntüsü 10 Aralık 2026’da alındı. SUMO 1.26.0 netconvert ile ağ üretildi. Donanma’da iki komşu OSM düğümü açıkça tanımlanmış bir ağ yamasıyla birleştirildi. Kullanılan dönüşüm, bağlantılar ve iki yöndeki güzergâhlar proje belgelerinde kayıtlıdır. [Çalışma alanı](../STUDY_AREA.md) · [SUMO ağı](../SUMO_NETWORK.md) · [Gölcük kavşak incelemesi](https://dergipark.org.tr/tr/download/article-file/844224)

| Kavşak | OSM referansı | SUMO TLS | Enlem ve boylam |
| --- | --- | --- | --- |
| İskele Yolu | 1625834504 | `1625834504` | 40,7156720 · 29,8299069 |
| Belediye Önü | 5553356464 | `5553356464` | 40,7167253 · 29,8245066 |
| Donanma | 5569156222 | `donanma_joined` | 40,7170877 · 29,8148256 |

**Harita verisi © OpenStreetMap contributors.** Anlık görüntü ODbL 1.0 lisanslıdır. Arşivde özgün XML, dönüşüm dosyaları ve deneyde kullanılan ağ bulunur. [OpenStreetMap atıf ve lisansı](https://www.openstreetmap.org/copyright) · [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) · [Özgün alan sorgusu](https://api.openstreetmap.org/api/0.6/map?bbox=29.8115,40.7138,29.8330,40.7200)

Talep sentetiktir. Normal senaryoda sabit talep profili kullanıldı. 600–1.200 simülasyon saniyeleri arasında ana yol senaryosunda batıya giden ana akış 2,5 kat, yan yol senaryosunda Belediye Önü ve Donanma katılım akışları 3 katına çıkarıldı. Talep dosyası kalkış üretimini 1.620. saniyede bitirir. Son 180 saniye kalan araçların ilerlemesine ayrıldı. Rotaların ve kalkış zamanlarının tekrar üretiminde 42, 123 ve 456 tohumları kullanıldı. [Senaryo üretimi](../TRAFFIC_SCENARIOS.md) · [Talep yapılandırması](../../simulation/scenarios/traffic-demand.json)

## 3. Sistem ve kontrol yöntemi

![SUMO ile Python tek TraCI bağlantısını paylaşır. Kafka, Spark ve ClickHouse’a veri dağıtır. Spark pencereleri Kafka’ya verir. Adaptif Python koşusu pencereleri okur. Grafana ClickHouse’u sorgular.](fig-architecture.png)

*Şekil 1. Projeye özgü servis mimarisi. Grafana, ClickHouse üzerinden ölçümleri ve plan değişikliklerini gösterir.*

SUMO/TraCI 1.26.0 ve Python 3.12 telemetriyi üretir. Confluent Kafka istemcisi 2.12.2, kayıtları Apache Kafka 4.1.2’ye gönderir. PySpark 4.0.1, Java 21 üzerinde Kafka akışını işler. ClickHouse 25.8.33.6 analitik pencereleri ve kontrol olaylarını depolar. Grafana’ya ait pano ve Compose yapılandırması proje arşivindedir. Resmî koşular bağımsız servis süreçleriyle yürütüldü. [Teknik mimari](../ARCHITECTURE.md) · [Akış pencereleri](../WINDOW_METRICS.md) · [Compose](../COMPOSE_STACK.md)

![Kayıt kimlikleri ve UTC zamanları SUMO örneğinden Kafka’ya, Spark penceresine ve adaptif karara taşınır. TraCI doğrulaması sonrası uygulama olayı ve kaynak pencere kimliği yazılır.](fig-data-flow.png)

*Şekil 2. Projeye özgü veri akışı ve gecikme için saklanan kimlikler.*

Kavşak örnekleri her beş simülasyon saniyesinde yayımlandı. Spark, kavşak ve koşu bazında 10 saniyelik sabit pencereler ve 5 simülasyon saniyelik gecikme toleransı kullandı. Penceredeki kuyruk yaklaşım şeritleri üzerindeki kuyruk uzunluğu tahmininden gelir. Hız ve bekleme mevcut araç gözlemleriyle, doluluk şerit uzunluklarıyla ağırlıklanır. Bu değerler denetleyicinin anlık koşulları değerlendirmesinde kullanılır. Tablodaki yolculuk beklemesi ve hız, varış tamamlanınca hesaplanır. [Telemetri ölçümleri](../TELEMETRY.md) · [Pencere tanımı](../WINDOW_METRICS.md)

| Gösterge | Orta eşik | Yüksek eşik |
| --- | ---: | ---: |
| Ortalama kuyruk | ≥35 m | ≥80 m |
| Ortalama bekleme | ≥15 sn | ≥35 sn |
| Ortalama hız | ≤8 m/sn | ≤4 m/sn |
| Ortalama doluluk | ≥%20 | ≥%40 |

En az iki yüksek gösterge pencereyi yüksek sınıfa taşır. Diğer pencerelerde en az bir orta veya yüksek gösterge varsa sınıf ortadır. Denetleyici en az iki örneği olan pencereleri değerlendirir. Yüksek program için art arda üç yüksek pencere, yüksek programdan çıkmak için aynı toparlanma seviyesinde art arda iki pencere gerekir. Öneri aralığı 30 simülasyon saniyesidir. Eşikler saha verisiyle kalibre edilmedi ve koşu sonuçlarına göre değiştirilmedi. [Sınıflandırma kuralları](../CONGESTION.md) · [Karar motoru](../DECISION_ENGINE.md)

Her iki mod `fixed_normal` ile başlar. Adaptif denetleyici, önerinin geçerliliği sürüyorsa doğal tüm-kırmızı fazdan faz 0’a geçişte program değiştirebilir. TraCI geri okuması program kimliğini, fazı, sinyal desenini ve zamanlayıcıyı doğrular. Kanıtta dört saniyelik sarı ve üç saniyelik tüm-kırmızı geçişler kontrol edilir. Uygulama sayıları yalnız `applied` durumundaki doğrulanmış olayları kapsar. [Güvenli uygulama](../ADAPTIVE_ACTUATION.md)

## 4. Deney tasarımı ve ölçümler

Her senaryo ve tohum çifti aynı ağ, rota, senaryo dosyası ve başlangıç programını kullandı. Her koşu 1 saniyelik simülasyon adımlarını ve 0,25 saniyelik ek duvar saati beklemesini kullandı. Kavşak başına 360 örnek ve son watermark sınırı nedeniyle 179 kapanmış pencere bekleniyordu. Her koşu ayrı UUID, Kafka alanı ve Spark checkpoint ile, işlemler sırayla çalıştırılarak yürütüldü. Çiftler arasında ilk mod dönüşümlü seçildi. İki modda da Spark canlıydı. 180 saniyelik tempo pilotu ayrı tutuldu. [WP22 protokolü](../MATCHED_EXPERIMENTS.md)

- **Yolculuk ölçümleri.** Bekleme, tamamlanan araç başına SUMO `waitingTime` ortalamasıdır. Seyahat süresi, kalkıştan varışa `duration` ortalamasıdır. Hız, pozitif süreli tamamlanan her yolculuğun rota mesafesi/süre oranının araçlar üzerinden ortalamasıdır. Duruş, araç başına `waitingCount` ortalamasıdır. Planlı duruş süresi ayrı bir SUMO alanıdır. Ufukta yolda kalan, kalkamayan veya çıkarılan araçlar varışa ve tamamlanmış yolculuk ortalamalarına eklenmez. [SUMO TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html) · [SUMO Summary](https://sumo.dlr.de/docs/Simulation/Output/Summary.html)
- **Kuyruk ve varış hızı.** Kuyruk, üç kavşak üzerindeki geçerli beş saniyelik ham örneklerin ortalamasıdır ve metre/kavşak örneği olarak verilir. Bu değer kapanmış Spark penceresi ortalamasından ve yolculuk ortalamasından farklı bir ölçümdür. Varış hızı, gerçek varış sayısının 0,5 simülasyon saatine bölünmesiyle hesaplanır.
- **Akış hızı ve süreklilik.** Ham, pencere ve kontrol yayın hızları, ayrı ayrı tekil Kafka kayıt adedinin SUMO başlatma ile son beklenen pencerenin tamamlanıp Spark’ın durması arasındaki duvar saniyesine bölünmesiyle hesaplanır. Sayımlar sürece ve talebe bağlıdır. Süreklilik, gözlenen planlı kavşak örneği / beklenen planlı kavşak örneğidir. [WP19 yöntemi](../PIPELINE_MEASUREMENT.md)
- **Uçtan uca gecikme.** TraCI geri okuma UTC zamanı ile uygulamaya kaynak olan pencerenin en yeni ve en eski katkı UTC zamanları arasındaki fark ayrı ölçülür. Ölçülen olaylar kaynak `metric_id` ve benzersiz olay kimliği taşır. p50 ve p95, N gecikme küçükten büyüğe sıralandığında sırasıyla yukarı yuvarlanmış 0,50 × N ve 0,95 × N sıralarındaki değerlerdir. Senaryo tablosu ölçülebilir olayları birleştirir. Böylece daha çok uygulama yapan koşu, olay dağılımına daha çok katkıda bulunur. Tohum bazındaki p50/p95 değerleri koşu defterindedir. Sabit modda uygulama gecikmesi tanımsızdır, yüzde fark hesaplanmaz.

## 5. Sonuçlar

### 5.1. Kapsam ve varış sayımları

| Senaryo | Mod | Koşu | Kalkan | Varan | Yolda | Kalkmamış | Çıkarılan | Örnek |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Normal | Sabit | 3/3 | 2.268 | 2.244 | 24 | 0 | 0 | 3.240/3.240 |
| Normal | Adaptif | 3/3 | 2.268 | 2.244 | 24 | 0 | 0 | 3.240/3.240 |
| Ana yol artışı | Sabit | 3/3 | 2.718 | 2.694 | 24 | 0 | 0 | 3.240/3.240 |
| Ana yol artışı | Adaptif | 3/3 | 2.718 | 2.698 | 20 | 0 | 0 | 3.240/3.240 |
| Yan yol artışı | Sabit | 3/3 | 2.508 | 2.484 | 24 | 0 | 0 | 3.240/3.240 |
| Yan yol artışı | Adaptif | 3/3 | 2.508 | 2.451 | 57 | 0 | 0 | 3.240/3.240 |

18/18 koşu ve 9/9 çift doğrulandı. Üç kavşakta 19.440 planlı örneğin tamamı, 209.945 tekil ham Kafka kaydı ve 9.666 kapanmış pencere kaydedildi. Tabloda “Yolda” 1.800. saniyede sürmekte olan yolculukları, “Kalkmamış” SUMO yolculuk çıktısındaki kalkmamış araçları gösterir. Kesim dışındaki davranışlar ölçüm kapsamı dışındadır.

### 5.2. Trafik ölçümleri

Her satır üç eşleştirilmiş koşu üzerinden hesaplanır. Sabit ve adaptif ortalamalar tohumlara eşit ağırlık verir. **Δ**, her tohum için adaptif eksi sabit değerdir. **s**, bu üç mutlak farkın örneklem standart sapmasıdır. **Δ%**, 100 × (adaptif ortalama − sabit ortalama) / sabit ortalamadır. Pozitif yüzde artış demektir. Sıfır sabit payda veya eksik ölçüm olduğunda yüzde tanımsızdır ve “—” gösterilir. CSV’de tohum bazındaki işaretli yüzdeler ve bunların aralığı da saklanır. Yüzde farkların ortalaması ile ortalamaların yüzde farkı ayrı alanlardır.

| Senaryo | Ölçüm (birim) | n | Sabit ort. | Adaptif ort. | Δ ort. ± s | Δ% |
| --- | --- | --- | --- | --- | --- | --- |
| Normal | Yolculuk beklemesi · sn/araç | 3 | 20,21 | 19,75 | −0,46 ± 0,51 | −2,28 |
| Normal | Kavşak kuyruğu · m/kavşak örneği | 3 | 13,37 | 14,19 | +0,81 ± 0,50 | +6,08 |
| Normal | Seyahat süresi · sn/araç | 3 | 197,28 | 196,75 | −0,53 ± 0,63 | −0,27 |
| Normal | Varış hızı · araç/sim. saati | 3 | 1.496,00 | 1.496,00 | 0,00 ± 4,00 | 0,00 |
| Normal | Yolculuk hızı · m/sn | 3 | 11,10 | 11,11 | +0,02 ± 0,02 | +0,17 |
| Normal | Duruş sayısı · duruş/araç | 3 | 0,83 | 0,83 | −0,01 ± 0,02 | −0,81 |
| Ana yol artışı | Yolculuk beklemesi · sn/araç | 3 | 29,39 | 29,01 | −0,38 ± 2,39 | −1,29 |
| Ana yol artışı | Kavşak kuyruğu · m/kavşak örneği | 3 | 22,72 | 25,01 | +2,29 ± 1,64 | +10,08 |
| Ana yol artışı | Seyahat süresi · sn/araç | 3 | 214,84 | 214,31 | −0,53 ± 3,28 | −0,25 |
| Ana yol artışı | Varış hızı · araç/sim. saati | 3 | 1.796,00 | 1.798,67 | +2,67 ± 2,31 | +0,15 |
| Ana yol artışı | Yolculuk hızı · m/sn | 3 | 10,61 | 10,63 | +0,02 ± 0,13 | +0,21 |
| Ana yol artışı | Duruş sayısı · duruş/araç | 3 | 1,16 | 1,13 | −0,03 ± 0,06 | −2,17 |
| Yan yol artışı | Yolculuk beklemesi · sn/araç | 3 | 28,04 | 29,71 | +1,68 ± 0,87 | +5,98 |
| Yan yol artışı | Kavşak kuyruğu · m/kavşak örneği | 3 | 18,77 | 22,17 | +3,40 ± 0,59 | +18,14 |
| Yan yol artışı | Seyahat süresi · sn/araç | 3 | 198,08 | 201,14 | +3,06 ± 0,89 | +1,55 |
| Yan yol artışı | Varış hızı · araç/sim. saati | 3 | 1.656,00 | 1.634,00 | −22,00 ± 3,46 | −1,33 |
| Yan yol artışı | Yolculuk hızı · m/sn | 3 | 10,53 | 10,61 | +0,09 ± 0,05 | +0,82 |
| Yan yol artışı | Duruş sayısı · duruş/araç | 3 | 0,93 | 0,92 | −0,02 ± 0,02 | −1,63 |

![Altı trafik göstergesi için tohum başına işaretli değişim ve senaryo ortalamalarından değişim. Üç senaryoda kuyruk artar. Yan yol senaryosunda bekleme ve seyahat süresi artarken varış hızı düşer.](fig-traffic.png)

*Şekil 3. Tohum bazındaki trafik farkları. Siyah elmas, tablodaki senaryo ortalamalarından hesaplanan Δ% değerini gösterir.*

### 5.3. Akış ve uygulama gecikmesi

| Senaryo | Ölçüm (birim) | n | Sabit ort. | Adaptif ort. | Δ ort. ± s | Δ% |
| --- | --- | --- | --- | --- | --- | --- |
| Normal | Ham Kafka hızı · kayıt/sn | 3 | 22,09 | 22,23 | +0,15 ± 0,17 | +0,67 |
| Normal | Pencere yayım hızı · kayıt/sn | 3 | 1,15 | 1,14 | −0,01 ± 0,01 | −0,61 |
| Normal | Kontrol olay hızı · kayıt/sn | 3 | 0,00 | 0,64 | +0,64 ± 0,03 | — |
| Normal | Örnek sürekliliği · % | 3 | 100,00 | 100,00 | 0,00 ± 0,00 | 0,00 |
| Ana yol artışı | Ham Kafka hızı · kayıt/sn | 3 | 27,37 | 27,85 | +0,47 ± 0,84 | +1,73 |
| Ana yol artışı | Pencere yayım hızı · kayıt/sn | 3 | 1,14 | 1,13 | −0,01 ± 0,01 | −0,47 |
| Ana yol artışı | Kontrol olay hızı · kayıt/sn | 3 | 0,00 | 0,60 | +0,60 ± 0,02 | — |
| Ana yol artışı | Örnek sürekliliği · % | 3 | 100,00 | 100,00 | 0,00 ± 0,00 | 0,00 |
| Yan yol artışı | Ham Kafka hızı · kayıt/sn | 3 | 23,91 | 24,86 | +0,96 ± 0,28 | +4,00 |
| Yan yol artışı | Pencere yayım hızı · kayıt/sn | 3 | 1,14 | 1,13 | −0,01 ± 0,00 | −0,60 |
| Yan yol artışı | Kontrol olay hızı · kayıt/sn | 3 | 0,00 | 0,64 | +0,64 ± 0,02 | — |
| Yan yol artışı | Örnek sürekliliği · % | 3 | 100,00 | 100,00 | 0,00 ± 0,00 | 0,00 |

![Sabit ve adaptif çalıştırmaların ham Kafka ve pencere yayım hızları ile örnek sürekliliği. Her senaryo ve modun kavşak örneği kapsamı yüzde 100.](fig-stream.png)

*Şekil 4. Senaryo bazında mutlak akış ölçümleri. Kontrol olay hızı yukarıdaki tabloda yer alır.*

| Senaryo | Uygulama | Ölçülen | Dışlanan | En yeni p50 / p95 (sn) | En eski p50 / p95 (sn) |
| --- | --- | --- | --- | --- | --- |
| Normal | 73 | 73 | 0 | 6,76 / 7,43 | 8,06 / 8,72 |
| Ana yol artışı | 68 | 68 | 0 | 6,82 / 7,37 | 8,10 / 8,69 |
| Yan yol artışı | 73 | 73 | 0 | 6,81 / 7,82 | 8,11 / 9,11 |
| Toplam | 214 | 214 | 0 | 6,80 / 7,43 | 8,09 / 8,76 |

![Her senaryoda adaptif uygulamalar için en yeni ve en eski katkı örneklerine göre p50 ve p95 gecikme noktaları.](fig-latency.png)

*Şekil 5. Ölçülebilir doğrulanmış uygulamaların duvar saati gecikmesi. n olay sayısıdır.*

Toplam 214 uygulamanın en yeni kaynak örneğine göre p50 gecikmesi 6,80 sn, p95 gecikmesi 7,43 sn’dir. Uygulama listesinde gecikme dağılımı dışında kalan olay sayısı 0. Sabit kolun kontrol olay sayısı sıfır olduğu için kontrol kayıt hızındaki yüzde değişim tanımsızdır. Bu sıfır, sabit kola gecikme gözlemi eklemez.

## 6. Tartışma ve sınırlar

Ortalama bekleme süresi normal trafikte %2,28 azaldı, ana yol talebi arttığında %1,29 azaldı. Yan yol talebi arttığında bekleme süresi %5,98 arttı, seyahat süresi %1,55 arttı ve saatte varan araç sayısı %1,33 azaldı. Ortalama kavşak kuyruğu normal trafikte %6,08 arttı, ana yol senaryosunda %10,08 arttı, yan yol senaryosunda %18,14 arttı. Kuyruk farkı 9/9 tohum çiftinde pozitifti. Yolculuk bazında daha az bekleme ile daha yüksek örneklenmiş kavşak kuyruğu aynı koşuda görülebilir. Ölçümler farklı araç kümeleri ve zaman ağırlıkları taşır.

Yan yol talep artışında, adaptif modun tamamlanan yolculuklarda ortalama hızı yükselirken varış hızı düştü. 1.800 saniyede biten yolculukların kümesi iki modda farklı olabildiğinden daha yüksek ortalama hız tek başına ağdaki tüm talebin daha iyi karşılandığını göstermez. Yolda kalan araç sayıları, tamamlanan yolculuk ortalamalarıyla birlikte okunmalıdır. Akış hızlarındaki farklar ölçüm süresine ve üretilen kayıt hacmine bağlıdır. Akış sürekliliği planlı ham örnekleri kapsar. Son Spark penceresinin kapanışı ve kararın trafik etkisi ayrı ölçümlerdir.

Her senaryoda üç tohum bulunur. Farklar ve standart sapmalar bu deney setinin betimleyici özeti olarak değerlendirilmelidir. Gölcük geometrisi gerçek haritadan, talep ve başlangıç denetim planları proje varsayımlarından gelir. Saha trafik sayımı, saha gecikmesi ve gerçek denetleyici uygulaması ölçülmedi. 0,25 sn adım beklemesi, tek bilgisayar ve bağımsız servis yerleşimi, özellikle duvar saati gecikmesinin hangi ortam için geçerli olduğunu sınırlar. Bölüm 8, farklı bir bilgisayarda yapılan kısa servis testlerini ve kapsamlarını açıklar.

## 7. Yeniden üretim ve kanıt

Arşivdeki [resmî manifest](../../experiments/evidence/wp22/manifest.json) senaryo, tohum, mod, UUID ve dosya SHA-256 değerlerini bağlar. Manifest SHA-256 `74943f0af6b9032515e913f0a6ef3ce9bb2ce1b9cf3142de02011ad44bfe5b97`. Özgün WP22 kaynak arşivinin (revizyon öncesi) SHA-256 değeri `9eff0babb433fdf6d67d443ee5f6c57fe0eb0b0cb138e5867674955b5a0ef823`.

- [Koşu defteri](run-ledger.csv) her modun mutlak ölçümlerini, UUID’yi ve kaynak sonuç karmasını içerir.
- [Tohum çiftleri](paired-results.csv) iki koşu kimliği, mutlak fark ve tanımlı yüzde farkları içerir.
- [Senaryo özeti](scenario-summary.csv) üç çiftin mutlak özetlerini ve değişkenliğini içerir.
- [Uygulama olayları](latency-events.csv) UTC zamanları, `event_id`, kaynak `metric_id` ve gecikme statüsünü içerir. [Gecikme özeti](latency-summary.csv)
- [Makinece okunabilir analiz](analysis.json) tablo ve şekiller için ortak sonuç kaynağını verir.

```bash
python -m experiments.verify_matrix experiments/evidence/wp22
python -m pip install -r experiments/wp23-requirements.txt
python -m experiments.build_report --output docs/wp23
```

Doğrulayıcı yalnızca Python 3.12 standart kütüphanesini kullanır. [Kayıpsız saklama ve özgün dosyaları açma](../MATCHED_EXPERIMENTS.md)

Rapor için Matplotlib’in yanı sıra `dot` ve `pandoc` gerekir. Üretim Linux üzerinde Matplotlib 3.10.8, Graphviz 2.42.4 ve Pandoc 3.1.11.1 ile sınandı. `report.html` resimleri ve stili gömülü olarak saklar.

## 8. Docker Compose ve Grafana ile canlı doğrulama

25 Aralık 2026’da Windows üzerinde Docker Desktop ve WSL 2 kullanarak normal trafik senaryosunu iki kez çalıştırdık. İki koşuda da aynı güzergâhları ve 42 numaralı tohumu kullandık. Her koşu 145 simülasyon saniyesi sürdü. Bu kısa testler servislerin birlikte çalışmasını ve sinyal planlarının panoya yansımasını sınadı. Bölüm 5’teki karşılaştırmalar yalnızca 1.800 saniyelik 18 deneye dayanır.

### 8.1. Sinyal planlarının karşılaştırılması

`python -m scripts.demo verify` komutu önce sabit, ardından adaptif koşuyu başlattı. Grafana API’si her koşuda üç kavşak için toplam 42 tamamlanmış zaman penceresi döndürdü. TraCI kayıtlarıyla karşılaştırıldığında sabit koşuda plan değişikliği görülmedi. Adaptif koşuda üç kavşak da birer kez plan değiştirdi.

| Kavşak | Sabit koşuda son plan | Adaptif koşuda son plan |
| --- | --- | --- |
| İskele Yolu | `fixed_normal` | `adaptive_medium` |
| Belediye Önü | `fixed_normal` | `adaptive_low` |
| Donanma | `fixed_normal` | `adaptive_low` |

<figure>
<embed type="image/webp" src="../../docs/live/fixed.webp" style="display:block;width:100%;height:auto;aspect-ratio:1600/900" title="Şekil 6. Sabit koşuda üç kavşak da başlangıç planını korudu. Kontrol olayları tablosu boş kaldı." aria-label="Şekil 6. Sabit koşuda üç kavşak da başlangıç planını korudu. Kontrol olayları tablosu boş kaldı." />
<figcaption><a href="../../docs/live/fixed.webp">Şekil 6. Sabit koşuda üç kavşak da başlangıç planını korudu. Kontrol olayları tablosu boş kaldı.</a></figcaption>
</figure>

<figure>
<embed type="image/webp" src="../../docs/live/adaptive.webp" style="display:block;width:100%;height:auto;aspect-ratio:1600/899" title="Şekil 7. Adaptif koşuda İskele Yolu orta yoğunluk planına, Belediye Önü ve Donanma düşük yoğunluk planına geçti." aria-label="Şekil 7. Adaptif koşuda İskele Yolu orta yoğunluk planına, Belediye Önü ve Donanma düşük yoğunluk planına geçti." />
<figcaption><a href="../../docs/live/adaptive.webp">Şekil 7. Adaptif koşuda İskele Yolu orta yoğunluk planına, Belediye Önü ve Donanma düşük yoğunluk planına geçti.</a></figcaption>
</figure>

Grafana’daki mavi bölüm başlangıç planını, turuncu ve yeşil bölümler uygulanan yeni planları gösterir. Öneri, yenileme ve ret kayıtları uygulama sayısına girmez. Pano 30 dakikalık bir aralığı gösterdiği için kısa koşular grafiklerin yalnızca bir bölümünü kaplar. Son planın sağa uzanması, simülasyonun bu aralık boyunca sürdüğü anlamına gelmez.

### 8.2. Konteynerler yeniden oluşturulduğunda kayıtların durumu

Servisleri kapatıp Docker birimlerini koruduk. Aynı proje adı ve ayarlarla konteynerleri yeniden oluşturduk. Yeni bir simülasyon başlatmadan iki eski koşuyu kimlikleriyle Grafana’da seçtik. ClickHouse’tan gelen ölçümlerde son tamamlanmış pencere her iki koşu için de 140. saniyeydi. Örneğin Donanma’da 9,8 m kuyruk ve 14,2 sn ortalama bekleme görüntülendi.

<figure>
<embed type="image/webp" src="../../docs/live/up.webp" style="display:block;width:100%;height:auto;aspect-ratio:1400/512" title="Şekil 8. Yeniden kurulumdan sonra servislerin durumu, Kafka bölüm sonları ve Spark kayıt dizinleri." aria-label="Şekil 8. Yeniden kurulumdan sonra servislerin durumu, Kafka bölüm sonları ve Spark kayıt dizinleri." />
<figcaption><a href="../../docs/live/up.webp">Şekil 8. Yeniden kurulumdan sonra servislerin durumu, Kafka bölüm sonları ve Spark kayıt dizinleri.</a></figcaption>
</figure>

Kafka’daki üç trafik konusunun bölüm sonu değerleri değişmedi. Spark’ta her iki koşunun kayıt dizinleri korundu. Kontrol, seçilen verilerin tekrar okunabildiğini gösterir. Tüm mesajların içeriği, Spark’ın kesinti anından devam etmesi ve Grafana’ya özgü kullanıcı ayarlarının kalıcılığı ayrıca sınanmadı.

[Koşu kimlikleri, komut çıktıları ve önceki değerler](../FINAL_AUDIT.md#canlı-doğrulama) · [Sabit koşunun yeniden açılan panosu](../../docs/live/fixed-after.webp) · [Adaptif koşunun yeniden açılan panosu](../../docs/live/adaptive-after.webp)

## Kaynaklar

- Yazılım Laboratuvarı I, Proje II yönergesi, 2026–2027 güz dönemi. Ders kapsamında dağıtılan iki sayfalık proje belgesi.
- OpenStreetMap contributors, Gölcük D-130 anlık görüntüsü. [Telif ve lisans](https://www.openstreetmap.org/copyright)
- Eclipse SUMO ve TraCI. [SUMO belgeleri](https://sumo.dlr.de/docs/) · [TraCI trafik ışığı komutu](https://sumo.dlr.de/docs/TraCI/Change_Traffic_Lights_State.html)
- Apache Kafka ve Spark Structured Streaming. [Kafka belgeleri](https://kafka.apache.org/documentation/) · [Spark 4.0.1 akış kılavuzu](https://spark.apache.org/docs/4.0.1/streaming/apis-on-dataframes-and-datasets.html)
- ClickHouse ve Grafana OSS. [ClickHouse belgeleri](https://clickhouse.com/docs) · [Grafana belgeleri](https://grafana.com/docs/grafana/latest/)
