# Sistem mimarisi

Aşağıdaki adlar birleşik Compose yapılandırmasında kullanılır. SUMO ve TraCI aynı konteynerde çalışır. WP08 ile üretici katmanı, mevcut Python TraCI oturumundan yapılandırılabilir aralıklarla yerel telemetri kayıtları üretiyor. WP10 bu kayıtları isteğe bağlı olarak Kafka’ya yayımlar. WP11 Spark ile ham telemetriyi okur. WP12 simülasyon zamanına göre kavşak pencerelerini hesaplar. [Pencere sözleşmesi](WINDOW_METRICS.md)

## Bileşen sorumlulukları

| Bileşen | Compose servisi | Sorumluluk |
| --- | --- | --- |
| SUMO | `baseline` / `adaptive` | OpenStreetMap tabanlı yol ağında trafik ve sinyal durumlarını simüle eder. |
| Python veri üreticisi | `baseline` / `adaptive` | TraCI istemcisi SUMO oturumunu yönetir. WP08 toplayıcısı araç, şerit, kavşak ve simülasyon kayıtları üretir. WP10 isteğe bağlı Kafka yayını sağlar. |
| Kafka | `kafka` | Ham gözlemleri, pencere metriklerini ve kontrol olaylarını taşır. |
| Spark | `spark` | Structured Streaming işini yürütmek için kullanılacak işlem altyapısıdır. |
| Akış analizi | `spark` | Kuyruk uzunluğu, ortalama bekleme süresi, ortalama hız ve doluluğu kısa pencerelerde kavşak bazında hesaplar. |
| Karar ve kontrol | `adaptive` | Kavşak metriklerini eşiklerle değerlendirir. Yüksek yoğunluk belirlenen sayıda ardışık pencere boyunca sürerse uygun ön tanımlı planı seçer ve güvenli faz geçişiyle TraCI üzerinden uygular. |
| ClickHouse | `clickhouse` | Pencere metriklerini, kavşakların TraCI plan gözlemlerini ve kontrol olaylarını saklar. |
| Grafana | `grafana` | ClickHouse verileriyle kavşakların anlık durumunu, seçili planı, kuyruk ve bekleme göstergelerini ve kontrol değişikliklerinin zaman çizelgesini gösterir. |

## Yerel telemetri akışı

SUMO çalıştırıcısı simülasyonu ilerletir ve adım bilgilerini salt okunur WP08 toplayıcısına iletir. Toplayıcı yapılandırılmış aralıkta sürümlü kayıtlar üretir. Yerel gösterim komutu bunları sayar ve istendiğinde JSON Lines olarak yazar. [Kayıt sözleşmesi ve doğrulama](TELEMETRY.md)

## Yerel Kafka altyapısı

Kök Compose dosyası tek KRaft broker’ını ve kalıcı Kafka volume’unu tanımlar. Host istemcileri `localhost:9092`, Compose servisleri `kafka:29092` üzerinden bağlanır. Üç konu proje yapılandırmasından okunur, eksik olanlar başlangıç komutuyla oluşturulur. Altyapı testi proje konularından ayrı bir deneme konusu kullanır. [Konu ayarları, çalışma ve doğrulama](KAFKA.md)

## Uçtan uca veri akışı

1. Üretici SUMO’dan aldığı gözlemleri `traffic.telemetry.raw` topic’ine yayınlar.
2. Spark akış işi bu gözlemleri pencerelere alır, hesaplanan göstergeleri `traffic.intersection.metrics` topic’ine yayınlar. WP16 Kafka’dan kapanmış pencereleri okuyup ClickHouse’a aktarır. [Analitik depolama](CLICKHOUSE.md)
3. Ayrı karar servisi pencere metriklerini tüketir ve gerekli plan değişikliğini TraCI üzerinden SUMO’da uygular. Uygulama olayları `traffic.control.events` topic’i üzerinden ClickHouse’a aktarılır.
4. WP17 Grafana için tekil ClickHouse görünümlerine salt okunur veri kaynağı tanımlar. [Grafana veri kaynağı](GRAFANA_DATASOURCE.md) WP18 üç kavşağın gözlemlerini ve kontrol olaylarını panoda gösterir. [Trafik panosu](GRAFANA_DASHBOARD.md) WP19, kaynak SUMO gözlemi ile doğrulanmış TraCI uygulaması arasındaki duvar saati farkını ve akış çıktı hızlarını raporlar. [Ölçüm](PIPELINE_MEASUREMENT.md)

WP13 karar katmanında her kapanmış pencereyi düşük, orta veya yüksek yoğunluk olarak değerlendirir. [Eşikler ve sınıflandırma sözleşmesi](CONGESTION.md)

WP04’te temel ve alternatif sinyal programları hazırlandı. WP14 ardışık pencereler, toparlanma ve minimum aralık üzerinden program önerir. WP15 programı güvenli çevrim sınırında TraCI üzerinden doğrulayarak uygular. [Öneri motoru](DECISION_ENGINE.md) · [Uygulama ve olay kaydı](ADAPTIVE_ACTUATION.md) TraCI oturumunu WP07 istemcisi yönetir. Senaryo ayarları mevcut sabit zaman planını yükler ve istemci ilk adımdan önce doğrular. WP16, WP15 kontrol olaylarını ve kaynak zamanlarını ClickHouse’ta saklar. [Trafik ışığı programları](TRAFFIC_LIGHTS.md) · [TraCI entegrasyonu](TRACI_INTEGRATION.md)

## Entegre çalıştırma

WP20, Kafka-only Compose tabanını Spark, SUMO, ClickHouse ve Grafana ile genişletir. [Servis bağımlılıkları ve portlar](COMPOSE_STACK.md)

## Yapılandırma kuralları

- [`config/project.json`](../config/project.json) depoda sürümlenen ortak ayarları içerir. Servis ve Kafka topic adlarının kaynağı bu dosyadır. JSON’daki `null` bekleyen bir kararı gösterir. Dosya yolları depo köküne göre, süre anahtarları saniye cinsinden tanımlanır.
- [`.env.example`](../.env.example) ortama bağlı değişkenleri belgeler. Boş değerler ileride yerel ortama göre doldurulur. Gelecekteki yerel `.env` dosyası Git dışında tutulur. Kimlik bilgileri ve gizli anahtarlar sürümlenmez. Yerel çalıştırıcı `.local/compose.env` kullanır.
- Ağ, rota ve senaryo tanımları `simulation/` altında sürümlenebilir. Ham simülasyon çıktıları `simulation/output/`, ham deney çıktıları `results/raw/`, diğer yerel servis verileri `.local/` altında tutulur. Deney kanıtları `experiments/evidence/wp22/` altında saklanır.
