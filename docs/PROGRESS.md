# İş paketi takibi

**25 Aralık 2026 güncellemesi.** Sabit ve adaptif Docker Compose koşuları Grafana API kontrolünü geçti. İki koşu tarayıcıda incelendi ve konteynerler yeniden oluşturulduktan sonra tekrar görüntülendi. [Canlı test kayıtları ve sınırlar](FINAL_AUDIT.md#canlı-doğrulama)

Aşağıdaki önceki aşamalara ait test durumları, ilgili çalıştırmanın yapıldığı ortamı yansıtır.

WP00’da resmî şartname incelendi. Aşağıdaki liste yalnızca tamamlanan iş paketlerini işaretler.

- [x] WP01 — Depo yapısı, yapılandırma temeli ve belgeler tamamlandı.
- [x] WP02 — Gölcük D-130 koridorunda üç ayrı sinyalize kavşak ve araç bağlantıları doğrulandı. Ham OSM verisi eklendi (02-R1).
- [x] WP03 — Gölcük D-130 SUMO ağı üretildi, üç kavşak eşleştirildi, yönlü taşıt bağlantıları ve OSM dönüş kısıtı doğrulandı.
- [x] WP04 — Üç kavşakta toplam 12 sabit süreli sinyal programı, çakışma kuralları ve araçsız SUMO yüklemesi doğrulandı.
- [x] WP05 — Üç sentetik trafik senaryosu ve üç tohum için dokuz rota, taşınabilir SUMO ayarları ve sabit zamanlı başlangıç doğrulandı.
- [x] WP06 — Donanma blokajı R1’de giderildi. Altı tanı, 12 sinyal programı ve üç seed 42 tam süreli sabit zamanlı koşu doğrulandı.
- [x] WP07 — Python TraCI istemcisi ve komut satırı çalıştırıcısı hazır. Üç seed 42 kısa koşusu, WP06-R1 ile eşleşen 1.800 sn normal koşu ve TraCI bağlantı kapanışı doğrulandı. [Kurulum ve testler](TRACI_INTEGRATION.md)
- [x] WP08 — Araç, şerit, kavşak ve simülasyon telemetrisi doğrulandı. Üç 120 sn koşusu, iki 960 sn artış senaryosu ve telemetri açık/kapalı eşdeğerliği geçti. [Kayıt sözleşmesi ve testler](TELEMETRY.md)
- [ ] WP09 — Kısmen tamamlandı. Telemetri nullable alanları düzeltildi. Doğrudan Kafka 4.1.2 üzerinde üç konu, mesaj gidiş-dönüşü ve yeniden başlatma sonrası okuma doğrulandı. Compose container, ağı ve named volume çalışma doğrulaması bekliyor. [Kafka doğrulaması](KAFKA.md)
- [x] WP10 — İsteğe bağlı Python→Kafka yayını tamamlandı. Gerçek brokerdan 448 canlı kayıt ve dört yeniden yayımlanan örnek doğrulandı. [Komutlar ve açık WP09 Docker kontrolleri](KAFKA.md)
- [x] WP11 — Spark Structured Streaming Kafka kaynağı doğrulandı. Canlı 82 kayıt, checkpoint ile dört yeni kayıt ve bozuk JSON hatası sınandı. [Kurulum ve testler](SPARK_INGESTION.md)
- [x] WP12 — Spark kavşak pencere metriklerini Kafka’ya yazıyor. Beş deterministik ve 33 canlı pencere, geç veri ve checkpoint devamı doğrulandı. [Metrik sözleşmesi ve testler](WINDOW_METRICS.md)
- [x] WP13 — Yapılandırılabilir yoğunluk sınıflandırması tamamlandı. Gerçek Kafka pencereleri, üç sınıf, eksik ve bozuk veri doğrulandı. [Sınıflandırma sözleşmesi](CONGESTION.md)
- [x] WP14 — Ardışık pencerelere dayalı program öneri motoru tamamlandı. Gerçek WP13 çıktısı, kontrollü toparlanma ve bekleme süresi doğrulandı. [Kurallar ve WP15 arayüzü](DECISION_ENGINE.md)
- [x] WP15 — TraCI program uygulaması tamamlandı. Altı kontrollü ve üç canlı program değişikliği, Kafka olayları ve sabit zamanlı koşu doğrulandı. [Kurulum ve faz izleri](ADAPTIVE_ACTUATION.md)
- [x] WP16 — Kafka pencere metrikleri ve kontrol olayları ClickHouse’a aktarılıyor. 39 pencere, 38 olay, null alanlar, yeniden başlatma ve yeniden teslim doğrulandı. [Kurulum ve SQL](CLICKHOUSE.md)
- [x] WP17 — Grafana veri kaynağı kuruldu. Provisioning API ve gerçek ClickHouse sorguları doğrulandı. Eklenti sağlık/sorgu kontrolü Unix soketi destekleyen ortamda açık. [Kurulum ve kontrol](GRAFANA_DATASOURCE.md)
- [x] WP18 — Üç kavşak için altı Grafana paneli eklendi. Pano provisioning’i ve gerçek ClickHouse SQL’i doğrulandı. Grafana eklentisi üzerinden görsel kontrol açık. [Pano ve testler](GRAFANA_DASHBOARD.md)
- [x] WP19 — Özgün gecikme raporu korundu. Ham olay mutabakatı, pencere yayım gecikmesi ve sabit koşu pano denetimi eklendi. Docker ve Grafana eklenti çalıştırması açık. [Ölçüm ve kanıt](PIPELINE_MEASUREMENT.md)
- [x] WP20 — Entegre Compose modeli hazırlandı. Resmî ayrıştırıcı ve bağımsız Kafka/SUMO/Spark/ClickHouse doğrulaması geçti. Docker build, konteyner ağı/kalıcılığı ve Grafana eklenti çalışma testleri açık. [Başlatma ve açık kontroller](COMPOSE_STACK.md)
- [x] WP21 — İki kolda da canlı Spark ile sabit/adaptif eşleştirme, üç güvenli uygulama, faz denetimi, tekrar ve hata kontrolleri geçti. Altı pano sorgusu salt okunur ClickHouse kullanıcısıyla doğrulandı. Docker ve Grafana eklenti çalışma testleri açık. [Kontrol matrisi ve WP22 hazırlığı](INTEGRATION_MATRIX.md)
- [x] WP22 — Resmî matris 18/18 ve doğrulanmış çift 9/9. [Deney protokolü](MATCHED_EXPERIMENTS.md)
- [x] WP23 — Dokuz eşleştirilmiş deney çiftinin analizi, beş şekil ve Türkçe akademik rapor tamamlandı. [Rapor](wp23/report.md)
- [x] WP24 — Son paket, README ve ders gereksinimleri denetimi tamamlandı. Windows üzerinde iki kısa Compose koşusu, Grafana API ve tarayıcı doğrulaması ile örnek kalıcılık kontrolü tamamlandı. [Teslim kontrol listesi](FINAL_AUDIT.md)
