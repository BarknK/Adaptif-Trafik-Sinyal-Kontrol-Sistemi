# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

Proje, gerçek bir kentsel yol ağında birbirini etkileyen en az üç sinyalize kavşağı simüle etmeyi ve trafik yoğunluğuna göre önceden tanımlı sinyal planları arasında geçiş yapmayı amaçlar. Eşik tabanlı adaptif kontrol, aynı senaryolarda sabit zamanlı kontrolle karşılaştırılacaktır. Makine öğrenmesi ve pekiştirmeli öğrenme kapsam dışıdır.

**Durum.** WP01 ile depo yapısı, yapılandırma şablonları ve ön mimari hazırlandı. WP02’de Kocaeli’nin Gölcük ilçesindeki D-130 kent geçişi seçildi ve ham OpenStreetMap verisi eklendi. WP03’te SUMO ağı ve üç kavşağın araç bağlantıları doğrulandı. WP04’te sabit zamanlı `fixed_normal` programı ve üç alternatif program her kavşak için doğrulandı. WP05’te üç sentetik trafik senaryosu ve üç tohum için dokuz rota veri kümesi ile taşınabilir SUMO ayarları hazırlandı.

Kavşaklar, yol bağlantıları, sınır kutusu ve harita atfı [çalışma alanı belgesinde](docs/STUDY_AREA.md) yer alır.

Ağı yeniden üretme, doğrulama ve SUMO-GUI ile açma adımları [SUMO ağı belgesinde](docs/SUMO_NETWORK.md) yer alır.

Gölcük’teki kavşakların fazları, programların yüklenmesi ve doğrulama komutları [trafik ışıkları belgesinde](docs/TRAFFIC_LIGHTS.md) yer alır.

Talep oranları, rota üretimi ve kısa SUMO doğrulaması [trafik senaryoları belgesinde](docs/TRAFFIC_SCENARIOS.md) yer alır.

WP06 tamamlandı. R1’de Donanma’daki iki araçlı blokaj giderildi. Üç sabit zamanlı senaryo seed 42 ile 1.800 saniye boyunca tekrar doğrulandı. [Tanı, ölçümler ve komutlar](docs/SIMULATION_VALIDATION.md)

WP07 tamamlandı. Python istemcisi SUMO'yu TraCI ile başlatır, adım adım ilerletir ve araç ile trafik ışığı bilgilerini okur. Üç kısa koşu geçti. Tam normal koşu, WP06-R1 ile aynı kalkış ve varış sayılarını verdi. Kafka yayını, akış analizi ve adaptif kontrol henüz geliştirilmedi. [TraCI kurulumu, komutlar ve testler](docs/TRACI_INTEGRATION.md)

WP08 tamamlandı. Araç, şerit, kavşak ve simülasyon telemetrisi yapılandırılabilir aralıklarla, mevcut SUMO oturumu üzerinden okunuyor. [Telemetri kurulumu, komutlar ve örnek kayıtlar](docs/TELEMETRY.md)

WP09’da Kafka yapılandırması ve üç telemetri alanının `null` düzeltmesi hazırlandı. Yerel Kafka 4.1.2 broker’ında konu, mesaj ve yeniden başlatma testleri geçti. Docker ağı ve volume doğrulaması bekliyor. [Kafka kurulumu ve doğrulama](docs/KAFKA.md)

## Teknoloji ve mimari

- **OpenStreetMap ve SUMO** gerçek yol geometrisini ve trafik simülasyonunu sağlar.
- **Python, TraCI ve Kafka** simülasyon verisini aktarır. **Spark Structured Streaming** kavşak bazında pencere metriklerini üretir.
- **Karar servisi** metrikleri değerlendirip uygun planı seçer ve kontrolü TraCI üzerinden SUMO’ya geri besler.
- **ClickHouse ve Grafana** metrikleri ve kontrol olaylarını saklar ve görselleştirir.
- **Docker Compose** servisleri birlikte başlatmak, **Git ve GitHub** ortak sürüm takibi için kullanılacaktır.

Servis sorumlulukları, önerilen Kafka topic adları ve yapılandırma kuralları [ön mimari belgesinde](docs/ARCHITECTURE.md) yer alır.

## Depo yapısı

| Dizin | İçerik |
| --- | --- |
| `config/` | Paylaşılan proje ayarları ve önerilen adlar |
| `simulation/` | SUMO ağı, rotalar ve senaryo tanımları |
| `services/` | Veri üretimi, akış analizi ve kontrol |
| `infrastructure/` | Kafka, Spark, ClickHouse ve Grafana yapılandırmaları |
| `experiments/`, `results/` | Deney tanımları ve sürümlenecek nihai sonuçlar |
| `scripts/`, `tests/` | Yardımcı komut dosyaları ve doğrulama |
| `docs/` | Mimari ve [iş paketi takibi](docs/PROGRESS.md) |

## SUMO'yu Python ile çalıştırma

Python 3.12 ve SUMO 1.26.0 kuruluyken sanal ortamı etkinleştir ve proje kökünde aşağıdaki komutları çalıştır.

```bash
python -m pip install -r services/producer/requirements.txt
python -m services.producer.run_simulation --scenario normal --seed 42
```

## Yerel telemetri

```bash
python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 120
```

Ek seçenekler arasında `--sample-interval`, `--types` ve isteğe bağlı `--jsonl` bulunur. Kafka yayını için `--kafka` ekle. [Kurulum, broker seçimi ve örnek çalıştırma](docs/KAFKA.md#wp10-telemetri-üreticisi)

## Kafka’yı yerelde çalıştırma

Docker Compose v2 ve etkin Python 3.12 sanal ortamıyla proje kökünden çalıştır.

```bash
python -m pip install -r infrastructure/kafka/requirements.txt
docker compose up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.init_topics
python -m infrastructure.kafka.smoke_test
```

[Windows ve Linux komutları ile yeniden başlatma deneyi](docs/KAFKA.md)

## Spark ile telemetri okuma

[WP11 kurulumu, Kafka kaynağı ve checkpoint ile yeniden başlatma](docs/SPARK_INGESTION.md)

[WP12 kavşak pencere metrikleri ve Kafka çıktı sözleşmesi](docs/WINDOW_METRICS.md)

## Kavşak yoğunluğunu sınıflandırma

[WP13 eşikleri, sınıflandırma sözleşmesi ve Kafka okuma komutu](docs/CONGESTION.md)

[WP14 program önerileri, çevrimdışı çalıştırma ve WP15 arayüzü](docs/DECISION_ENGINE.md)

## Adaptif SUMO koşusu

[WP15 canlı döngü, güvenli uygulama ve geçiş izleri](docs/ADAPTIVE_ACTUATION.md)

## ClickHouse analitik depolama

[WP16 kurulumu, Kafka aktarımı ve analiz sorguları](docs/CLICKHOUSE.md)

## Grafana veri kaynağı

[WP17 Grafana kurulumu, salt okunur erişim ve örnek sorgular](docs/GRAFANA_DATASOURCE.md)

## Gölcük D-130 trafik panosu

[WP18 pano kullanımı, filtreler ve doğrulama](docs/GRAFANA_DASHBOARD.md)

## Gecikme ve akış ölçümü

[WP19 ölçüm komutu, süreklilik ve rapor sözleşmesi](docs/PIPELINE_MEASUREMENT.md)

## Entegre Compose çalıştırması

[WP20 Compose kurulumu, koşu komutları ve yerel kontrol](docs/COMPOSE_STACK.md)

## Entegrasyon doğrulaması

[WP21 bağımsız eşleştirme komutu, kontrol matrisi ve WP22 hazırlığı](docs/INTEGRATION_MATRIX.md)

## Planlanan deneyler

Her deneyde aynı yol ağı, talep, rota dosyası, simülasyon süresi ve başlangıç koşullarıyla sabit zamanlı ve adaptif kontrol karşılaştırılacak. En az bir normal ve iki yoğunluk veya bozulma senaryosunun her biri, her iki yaklaşım için en az üç farklı tohumla çalıştırılacak. Çalıştırma komutları, ilgili servisler ve deney akışı hazır olduğunda bu belgeye eklenecek.
