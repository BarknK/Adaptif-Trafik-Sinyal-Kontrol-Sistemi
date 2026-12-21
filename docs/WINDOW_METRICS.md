# Kavşak pencere metrikleri

WP12, Kafka’daki WP10 v1 kayıtlarını Spark 4.0.1 ile okur. Kavşak gözlemlerini simülasyon zamanına göre birleştirir ve kapanmış pencereleri `traffic.intersection.metrics` konusuna UTF-8 JSON olarak yazar. Kurulum, sürümler ve broker adresi seçenekleri WP11 ile ortaktır. [Spark kurulumu](SPARK_INGESTION.md)

## Çalıştırma

Kafka konularını hazırla ve üreticinin yazdırdığı `Run ID` değerini al. Üretici komutundan sonra `run_id` değişkenine yazdırılan UUID’yi ata. Aşağıdaki Bash örneği yayımlanmış veriyi okur. Yeniden başlatmada aynı checkpoint yolunu kullan.

```bash
python -m infrastructure.kafka.init_topics
python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 120 --sample-interval 5 --kafka
read -r -p "Üreticinin Run ID değeri: " run_id
export PYSPARK_SUBMIT_ARGS="--master local[2] --conf spark.sql.shuffle.partitions=3 pyspark-shell"
checkpoint=$(mktemp -d)
python -m services.streaming.window_metrics --run-id "$run_id" --checkpoint "$checkpoint" --available-now --lateness-seconds 5
```

Sürekli okumak için `--available-now` seçeneğini kaldır. `config/project.json` içinde `streaming.window_seconds` varsayılanı 10, `streaming.lateness_seconds` varsayılanı 30 simülasyon saniyesidir. Komut satırındaki `--window-seconds` ve `--lateness-seconds` bunları geçersiz kılar. `TRAFFIC_CONFIG_PATH` proje JSON dosyasını seçer. Kafka adresleri için `--bootstrap-servers`, `KAFKA_BOOTSTRAP_SERVERS` veya `--internal` kullanılabilir. `--max-offsets` mikro parti başına kaynak ofset hedefidir. İlk okuma varsayılan olarak `earliest` ile başlar. `latest` seçimi o anda var olan Kafka verisini kapsam dışı bırakır.

## Simülasyon saati ve pencere kapanışı

Bir sorgu bir `run_id` seçer. Birden çok koşuyu okumak için her koşu için ayrı bir checkpoint ve sorgu kullan. Bu seçim Spark’ın sorgu genelindeki watermark’ını başka bir koşunun simülasyon zamanından yalıtır. Koşu içindeki grup anahtarı `run_id`, `scenario_id`, `seed`, `control_mode` ve `intersection_id` alanlarını içerir.

`simulation_time_s` mikrosaniye kesinliğiyle, yapay bir UTC epoch başlangıcından itibaren Spark zaman damgasına çevrilir. Bununla hizalanan pencereler simülasyon saniyesi 0’dan başlar ve `[başlangıç, bitiş)` aralıklarını kullanır. Örneğin 10. saniyede gelen gözlem 10 saniyelik `[10, 20)` penceresine aittir. Hızlandırılmış SUMO ve yeniden yayım pencere sınırlarını değiştirmez. `produced_at_utc` duvar saati ayrı tutulur.

Watermark, seçilen koşudaki görülen en ileri kavşak zamanından yapılandırılmış gecikmenin çıkarılmasıyla ilerler. Spark, watermark pencere bitişine eriştiğinde sonucu append modunda yayımlar. Watermark gerisinde kalan gözlemler düşebilir. Ayarı aynı koşudaki kavşakların Kafka bölümleri arasındaki gözlem sırası farkını karşılayacak şekilde seç. Yeniden yayımda orijinal kimlikleri, zamanları ve zaman sırasına yakın akışı koru. Bir koşu bittiğinde watermark’ın kapanış sınırına erişmediği son pencereler bekler. `--available-now` bu pencereleri zorla kapatmaz.

## Çıktı sözleşmesi v1

Yalnız `intersection` kayıtları hesaplara girer. WP08 bunları her eşsiz giriş şeridini bir kez sayarak ve kavşak içindeki araçları tekilleştirerek üretir. Araç ve şerit kayıtları aynı gözlemle tekrar birleştirilmez. Geçerli v1 şeması bir koşu, adım ve kavşak için bir olay kimliği tanımlar. Aynı `event_id` ve simülasyon zamanı Spark state içinde tekilleştirilir. Yeniden denemelerin aynı ölçüm değerlerini koruması gerekir. WP10 sözleşmesinde aynı gözlemin hangi kopyasının bir düzeltme olduğunu belirten alan bulunmaz. Yeni bağımsız SUMO koşusu yeni `run_id` kullanır.

| Alan | Anlamı |
| --- | --- |
| `schema_version` | 1 |
| `metric_id` | UTF-8 kompakt JSON nesnesinin SHA-256 özeti. Nesne alan sırası `schema_version, run_id, scenario_id, seed, control_mode, intersection_id, window_start_s, window_end_s`. |
| `run_id`, `scenario_id`, `seed`, `control_mode`, `intersection_id` | WP10 kimlik alanları |
| `window_start_s`, `window_end_s` | Başlangıcı dahil, bitişi hariç tam simülasyon saniyeleri |
| `sample_count`, `populated_sample_count` | Kabul edilen tekil gözlemlerin sayısı ve bunlardan en az bir araç içerenlerin sayısı |
| `vehicle_observation_count` | Gözlemlerdeki araç sayılarının toplamı. Aynı araç farklı zamanlarda tekrar gözlenebilir. |
| `first_simulation_step`, `last_simulation_step` | Gözlenen en küçük ve en büyük adım |
| `first_produced_at_utc`, `last_produced_at_utc` | Kaynak kayıtlarının en eski ve en yeni UTC duvar saati. Mikrosaniyeli ISO 8601 biçiminde. |
| `mean_queue_length_m` | Gözlem başına toplam giriş şeridi tahmini kuyruk uzunluğunun aritmetik ortalaması, metre |
| `mean_occupancy_pct` | Her gözlemde zaten şerit uzunluğuyla ağırlıklandırılan doluluğun zaman örnekleri üstündeki aritmetik ortalaması, yüzde |
| `mean_waiting_time_s`, `mean_speed_mps` | Gözlemdeki araç sayısıyla ağırlıklandırılmış WP08 ortalamaları, saniye ve m/s. Payda `vehicle_observation_count`. |

Araçsız bir gözlem, kuyruk ve doluluk ortalamalarına kendi sayısal değeriyle katılır. Pencerede hiç araç gözlenmediyse hız ve bekleme JSON `null` olur. Hiç gözlem alınmayan pencere üretilmez. Gözlem sayıları ve adım sınırları kapsama hakkında bilgi verir. Örnekleme aralığı değişebilir ve son adım ayrıca örneklenebilir. Eksik zaman örnekleri için değer türetilmez.

## Ofsetler ve teslim

Kafka anahtarı `<run_id>:<intersection_id>` biçimindedir. Tüketiciler pencere sırasını sınır alanlarından belirleyebilir ve yeniden teslimi `metric_id` ile ayıklayabilir. Spark Kafka sink en az bir kez teslim eder. Broker yazdıktan sonra Spark parti commit’i gerçekleşmeden kesinti olursa aynı pencere tekrar yazılabilir.

Bir checkpoint yerel, kalıcı dizin olmalı ve tek sorguya ayrılmalıdır. Başlangıç ofseti sadece yeni checkpoint’te uygulanır. Koşu, broker adresi, konular ve pencere ayarları checkpoint’e bağlanır. Aynı dizinle yeniden başlatırken bu ayarları ve Spark state bölümlemesini koru. WP11 ve WP12 ayrı checkpoint’ler kullanır. Kafka saklama süresi checkpoint’in ihtiyaç duyduğu veriyi kaldırmışsa Spark hata verir. Bozuk v1 kayıtları Kafka konu, bölüm ve ofseti ile sorguyu durdurur. [Spark watermark davranışı](https://spark.apache.org/docs/4.0.1/streaming/apis-on-dataframes-and-datasets.html) · [Kafka sink teslim garantisi](https://spark.apache.org/docs/4.0.1/streaming/structured-streaming-kafka-integration.html#writing-data-to-kafka)

## WP12 doğrulaması

- `python -m unittest discover -s tests` ile 34 test, `python -m unittest infrastructure.kafka.test_admin` ile 4 test geçti.
- Gerçek Kafka 4.1.2 ve Spark 4.0.1 ile iki deterministik koşuda beş pencere bağımsız tüketicide doğrulandı. `[0,10)` örneğinde kuyruk 6 m, doluluk %20, bekleme 8 s ve hız 6 m/s olarak hesaplandı. Tekrar eden olay, sınır adımı, boş pencere ölçüleri ve farklı tohumlar sınandı. İlk koşu aynı checkpoint ile yeniden başlatıldı. Kapanmış pencereye gelen geç kayıt hesaba katılmadı. Gecikme sınırı içindeki gözlem sonraki pencereye katıldı.
- Canlı SUMO 1.26.0 normal senaryosu, seed 42, 120 adım ve 5 saniye örnekleme ile çalıştırıldı. Sonuç konusu üç hedef kavşak için toplam 33 kapanmış pencere döndürdü. Bağımsız tüketici her değeri WP10 JSONL verisinden hesaplanan sonuçlarla karşılaştırdı. Pencere kimliği, Kafka anahtarı, kaynak zamanları ve gözlem sayıları da eşleşti.
- Entegrasyon, WP11’de doğrulanan yerel Kafka bağlayıcı JAR’larıyla yürütüldü. WP09 Docker Compose ve named-volume kontrolleri [Kafka takibinde](KAFKA.md) açık.
- WP11 `python -m services.streaming.read_telemetry --available-now --checkpoint YENI_DIZIN` komutu gerçek brokerda 459 ham kaydı doğruladı.
