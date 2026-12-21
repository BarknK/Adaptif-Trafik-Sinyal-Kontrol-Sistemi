# Kafka telemetrisini Spark ile okuma

Proje kökünde Python 3.12 sanal ortamı ve JDK 17 veya 21 kullan. WP11 çalıştırıcısı PySpark 4.0.1 ile gelen Spark 4.0.1 ve Scala 2.13.16 üzerinde çalışır. Resmî bağlayıcı koordinatı `org.apache.spark:spark-sql-kafka-0-10_2.13:4.0.1` sürüm ve Scala ikili sürümüyle eşleşir. İlk başlatmada Maven Central erişimi ve yazılabilir Ivy önbelleği gerekir.

```bash
python -m pip install -r services/streaming/requirements.txt
```

[WP10 komutlarıyla](KAFKA.md#wp10-telemetri-üreticisi) brokerı hazırla ve bir telemetri koşusu yayımla. Aşağıdaki Bash örneği, yeni ve ayrı bir checkpoint ile o anda mevcut kayıtları okuyup çıkar. Dizinin yolunu sonraki başlatmada kullanmak için sakla.

```bash
export PYSPARK_SUBMIT_ARGS="--master local[2] pyspark-shell"
checkpoint=$(mktemp -d)
python -m services.streaming.read_telemetry --checkpoint "$checkpoint" --available-now --samples 2
```

Sürekli okuma için `--available-now` seçeneğini kaldır. `TRAFFIC_CONFIG_PATH` varsayılan olarak `config/project.json` dosyasını seçer. Kaynak `kafka_topics.raw_telemetry` alanıdır. Broker seçimi WP10 ile ortaktır: `--bootstrap-servers`, host için `KAFKA_BOOTSTRAP_SERVERS` veya iç ağ için `--internal` ve `KAFKA_INTERNAL_BOOTSTRAP_SERVERS`. İlk başlatmada `--starting-offsets earliest` saklanan en eski veriden başlar. Bilerek sadece yeni verileri okumak için `latest` seçilebilir.

Aynı broker, konu ve sorgu için aynı kalıcı checkpoint yoluyla yeniden başlat. Spark son tamamlanan mikro partiden devam eder; mevcut checkpoint ilk ofset seçimine göre önceliklidir. Her bağımsız deneme için ayrı bir boş dizin seç. Bir checkpoint’i eşzamanlı iki süreçle veya farklı bir kaynakla kullanma. Kafka saklama süresi nedeniyle beklenen ofset kaybolursa `failOnDataLoss=true` ile sorgu hata verir.

Okuyucu her değeri UTF-8 JSON olarak çözer ve [üreticinin v1 şemasıyla](TELEMETRY.md) doğrular. Araç, şerit, kavşak ve simülasyon kayıtlarının bütün alanları, null ölçüleri, kaynak UTC zamanı ve simülasyon saniyesi korunur. Spark satırı Kafka anahtarı, konu, bölüm, ofset ve UTC Kafka zamanını taşır. Her mikro partide tür sayıları yazdırılır. `--samples N` mikro parti başına en çok N tam kayıt ve metaverisini gösterir (0–100, varsayılan 0). Bölümler arası çıktı sırası garanti edilmez.

Bu tanı okuyucusu her bölümü sürücüye sırayla aktarır. Mikro parti büyüklüğü `--max-offsets` ile ayarlanır (varsayılan 1000). Bozuk UTF-8, JSON veya v1 şema hatası konu, bölüm ve ofsetle sorguyu durdurur. Hatalı parti için commit oluşmaz. Yeniden başlatmada o parti tekrarlanabilir; önceden yazılmış tanı satırları da tekrarlanabilir. Hata kayıtlarını incelemek için bildirilen Kafka konumunu kullan. Aynı checkpoint ile yeniden başlatma bozuk kaydı atlamaz.

## WP11 doğrulaması

Python 3.12, OpenJDK 21, Spark 4.0.1 ve bağımsız Kafka 4.1.2 ile normal senaryo, seed 42, 120 adım, 30 saniye örnekleme çalıştırıldı. Spark iki mikro partide 26 araç, 40 şerit, 12 kavşak ve 4 simülasyon kaydı okudu. 82 kaydın tamamı WP10 JSONL çıktısıyla karşılaştırıldı. Anahtarlar, UTC Kafka zamanının okunabilirliği ve bölüm-ofset çiftlerinin tekilliği doğrulandı. Aynı checkpoint ile ikinci başlatmada sonradan yayımlanan dört WP08 örneği okundu. Üçüncü başlatmada bozuk JSON bölüm 0, ofset 20’de hata verdi. Checkpoint’te 0–3 ofset dosyaları ve yalnız 0–2 commit dosyaları bulundu.

Bu ortamda JVM doğrudan Maven adını çözemedi. Entegrasyon testinde resmî bağlayıcı, token sağlayıcısı, Kafka clients 3.9.1 ve commons-pool2 2.12.0 Maven Central’dan edinilip yayımlanmış özetleriyle kontrol edilerek yerel JAR önbelleğinden kullanıldı. Docker kontrolleri [WP09 takibinde](KAFKA.md) açıktır. [Apache Spark 4.0.1 Kafka bağlayıcı belgesi](https://spark.apache.org/docs/4.0.1/streaming/structured-streaming-kafka-integration.html)
