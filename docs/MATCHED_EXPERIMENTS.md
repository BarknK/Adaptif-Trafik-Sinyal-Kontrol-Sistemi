# WP22 eşleştirilmiş SUMO deneyleri

Resmî matris, normal trafik, ana yol talep artışı ve yan yol talep artışını 42, 123 ve 456 tohumlarıyla çalıştırır. Her senaryo ve tohum iki kontrol modu kullanır. Her koşu 0–1.800 simülasyon saniyesini tam bir saniyelik adımlarla kapsar. Telemetri her beş adımda alınır. SUMO, talep erken biterse de yapılandırılmış sürenin sonuna kadar çalışır.

Her çift aynı .sumocfg, OSM, SUMO ağı, rota ve talep dosyalarını paylaşır. SHA-256 özetleri manifestte yer alır ve her koşudan sonra tekrar kontrol edilir. `fixed_normal` başlangıç programıdır. Adaptif mod, aynı başlangıç dizisini ve sürelerini doğrulayan WP15 kataloğunu yükler. Alternatif programlar yalnız doğrulanmış faz sınırında uygulanabilir. Çiftler sırayla çalışır ve ilk çalıştırılan mod çiftler arasında dönüşümlüdür. Her deneme yeni UUID, boş Kafka/ClickHouse dizinleri ve ayrı Spark checkpoint kullanır.

## Pencere ve tempo

Spark her koşuda SUMO’dan önce canlı başlatılır. Hazır işaretinin ardından beş saniye beklenir. İki mod aynı Kafka konularını, 10 simülasyon saniyelik pencereyi, WP20’nin 5 saniyelik gecikme ayarını ve aynı adım temposunu kullanır. Bekleme her adımın işlem süresine eklenir. Gözlenen hız ayrıca kayda alınır. Pencerenin kapanışı için gerçek telemetri kullanılır. Son örnek zamanından 5 saniye gerideki watermark, 1.790 saniyede biten pencereye kadar kapanışa izin verir. Üç kavşakta toplam 537 pencere ve her kavşakta 360 ham örnek beklenir. Son açık pencereler sayısal bir sonuçla doldurulmaz.

180 saniyelik adaptif pilot ayrı dizinde tutulur. 0,25 s/adım, WP21’in 0,50 s/adım beklemesini yarıya indiren ve gerçek uygulama, süreklilik, zaman aşımı ve pencere kanıtlarıyla sınanan çalışma temposudur. Hedef, gerçek kontrol girdisiyle çalışabilen daha hızlı bir ortak tempo bulmaktır. Pilot seçimi trafik performansı sonucuna göre yapılmaz. 0,25 s/adım ayarında pilot 51 kapanmış pencere, 48 uygun kontrol girdisi ve üç doğrulanmış uygulama üretti. Üç son pencere, simülasyon bitiminden sonraki Spark tamamlamasında görüldü. Kontrolcü bayat girdi bildirmedi. Resmî matris başlamadan önce pace sabitlenir ve devam komutunda değiştirilirse çalıştırıcı durur.

## Çalıştırma ve devam

Yeni deneylerin bağımsız çalıştırıcısı Linux süreç grupları ve dosya kilitleri kullanır. Proje kökünde SUMO/TraCI 1.26.0, PySpark 4.0.1, Java 21, Kafka 4.1.2 ve ClickHouse 25.8.33.6 hazır olmalı. WP20 Spark Kafka JAR dizinini kullan. Dört servis için loopback portlarının boş olduğunu doğrula. Docker ve Grafana eklentisi çalışma kontrolleri WP20/21’de açık kaldı. WP22’nin çalışma modu bağımsız servislerdir.

```bash
python -m infrastructure.compose.spark_jars .local/kafka-jars
common=(--kafka-home "$kafka_home" --clickhouse-bin "$clickhouse_bin" --spark-jars .local/kafka-jars --pace 0.25)
python -m experiments.run_matrix --pilot --output .local/wp22-pilot "${common[@]}"
python -m experiments.run_matrix --output .local/wp22 "${common[@]}" --limit 2
python -m experiments.verify_matrix .local/wp22 --allow-partial
```

Sonraki çift için aynı matris komutunu tekrarla. `--limit` bir çağrıda denenecek en fazla koşudur. `--limit 18` kullanılabilir. Tamamlanan koşular atlanır. `SIGINT` veya `SIGTERM`, mevcut denemeyi `incomplete` olarak kaydeder ve çalıştırıcının kendi servislerini kapatır. Önceki hata veya kesintinin logunu incele. Gerekirse aynı komuta `--retry` ekle. Başarısız deneme kaydı ve dizini kalır. Yeni UUID ile baştan çalışılır. Geçerli sonuç diske yazıldıktan sonra kesinti olmuşsa devam komutu önce o sonucu manifestte tamamlar. Kendi yarım kalmış koşularını başka bir Linux makinesinde sürdürmek için çalışma dizinini ve aynı sürümleri kullan. Yeni koşuları teslim edilen kanıt klasöründen ayrı tut. Yerel Spark/Kafka/ClickHouse servis veri dizinleri devam için gerekli değildir.

```bash
python -m experiments.verify_matrix .local/wp22
```

Bu son komut 18 benzersiz başarılı koşu ve 9 eşleşmiş çift ister. Çalışma komutlarını, girdi ve çıktı özetlerini, örnek aralığını, zamanlamayı, SUMO yolculuk sayılarını ve Kafka ölçümlerini kaydedilmiş veriden yeniden denetler.

## Ölçümler ve kanıt

- SUMO `trips.xml` tamamlanan yolculukların süre, bekleme, duruş ve hızını verir. Duruş, SUMO’nun `waitingCount` sayımıdır. Hız, her tamamlanan araç için rota mesafesinin yolculuk süresine bölünüp araçlar üzerinden ortalanmasıdır. Süresi sıfır olan yolculuğun hızı tanımsızdır. Tamamlanmamış, kalkmamış ve sistemden çıkarılmış araçlar ayrı sayılır. Throughput, gerçek varışların 1.800 simülasyon saniyesine bölünüp saatlik birime çevrilmesidir. `summary.xml` adım kapsamını, kalkışları ve kalkış sonrası ağ çıkışlarını çapraz doğrular. SUMO 1.26 özetindeki `arrived` sayacı, erken çıkarılan araçları da içerebilir. Deney net varış sayısını yolculuk kayıtlarından ayırır. [SUMO TripInfo](https://sumo.dlr.de/docs/Simulation/Output/TripInfo.html) · [SUMO Summary](https://sumo.dlr.de/docs/Simulation/Output/Summary.html)
- Kavşak kuyruk ortalaması ve tepe değeri düzenli beş saniyelik ham WP08 ölçümlerinden alınır. Hız ve bekleme araç-gözlemi ağırlıklıdır. Araç örneği yoksa sonuç null kalır. Spark pencereleri ham örneklerden bağımsız yeniden hesaplanır.
- WP19, kayıt/saniye oranını SUMO alt sürecinin başlatılması ile canlı Spark’ın son beklenen pencereyi üretip durdurulması arasındaki duvar zamanı üzerinden verir. SUMO alt sürecinin duvar süresi ayrı kaydedilir. Oran üç Kafka çıkışı için ayrı verilir. Telemetri sürekliliği planlı kavşak örnekleri üzerinden ölçülür. Gecikme için yalnız doğrulanmış TraCI uygulamaları kaynakla eşleştirilir. Uygulama yoksa örnek sayısı sıfır ve özet değerleri null olur.
- Her koşu `result.json`, `commands.json`, `kafka.jsonl.gz`, SUMO XML dosyaları ve servis loglarıyla doğrulanır. Adaptif modda kontrol ve faz izi, sabit modda yerel ham JSONL de saklanır. Kafka ve ClickHouse çalışma dizinleri geçicidir. Manifest her deneme öncesi ve başarı veya hata ardından atomik güncellenir. Önceki denemeler saklanır.
- Pilot veya hata denemeleri resmî sonuç sayısına dahil edilmez. Bu aşamada yüzde değişim, tablo ve akademik karşılaştırma üretilmez. Tam eşleştirilmiş kayıtlar WP23 için girdidir.


## Tamamlanan resmî matris

18 koşu ve 9 sabit/adaptif çift tamamlandı. Resmî manifest `experiments/evidence/wp22/manifest.json` dosyasındadır. Her koşunun mutlak trafik ve akış ölçümleri, zaman damgaları, komutları ve kaynak kanıtı manifestin gösterdiği UUID dizinindedir. Pilot kayıtları `experiments/evidence/wp22-pilot` altında ayrı tutulur.

Üç kavşakta 19.440 planlı örneğin tamamı görüldü. 209.945 tekil ham Kafka kaydı ve 9.666 kesinleşmiş pencere doğrulandı. 2.660 kontrol kaydından 214’ü TraCI uygulaması olarak faz izi ve kaynak metrikle eşleşti. Uygulama gecikmesi bu 214 olayda ölçüldü. Sabit koşuların gecikme alanları null kaldı.

Arşiv açıldıktan sonra proje kökünden `python -m experiments.verify_matrix experiments/evidence/wp22` komutu tüm çiftleri saklanan kanıttan yeniden doğrular. Bu kontrol canlı servis gerektirmez. Resmî koşular bağımsız SUMO/TraCI, Kafka, Spark ve ClickHouse üzerinde yürütüldü. Docker ve Grafana eklentisi çalışma kontrolleri WP20/21’deki açık durumunu korur.


## Arşivi doğrulama ve özgün dosyaları açma

İlk kontrol paketindeki beş koşu, tam matrisin aynı kimlikli beş koşusuyla eşleşir. Kalan 13 koşu tamamlanmış deney arşivinden alınmıştır. Sıkıştırma öncesi ve sonrası aynı manifest kullanılır. Pilot dizinindeki ilk başarısız deneme ve sonraki başarılı pilot, resmî 18 koşunun dışındadır.

Kafka arşivi yerel JSONL ile aynı olay içeriklerini taşır. `.order` dosyası ilgili akıştaki kayıtların özgün sırasını ardışık sıra numarası farklarıyla saklar. SUMO özeti `summary.xml.xz` biçimindedir. Doğrulayıcı geçici bir dizinde özgün dosyaları açar, her birinin SHA-256 değerini eski manifestle karşılaştırır ve ölçümleri yeniden hesaplar. Karma, eksik dosya veya sıra hatasında işlem durur. Her adaptif fazın durumu ve süresi de sinyal kataloğuyla karşılaştırılır.

Python 3.12 ile proje kökünde çalıştırın. Bu iki komut yalnızca standart kütüphaneyi kullanır. İkinci komut isteğe bağlıdır ve yeni, boşta bir dizin adı gerektirir. Yaklaşık 150 MB geçici disk alanı ayırın.

```bash
python -m experiments.verify_matrix experiments/evidence/wp22
python -m experiments.compact_evidence .local/wp22-full
```

Windows’ta `python` yerine `py -3.12` kullanılabilir. Beklenen çıktı 18 koşu kimliği, `verified_pairs` alanında 9 ve boş bir `pending_cases` listesidir. Dosyaları elle açmak veya Docker başlatmak gerekmez.
