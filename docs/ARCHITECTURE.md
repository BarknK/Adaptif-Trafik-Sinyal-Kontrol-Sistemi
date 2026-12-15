# Ön mimari

Bu belge WP01’de önerilen bileşenleri ve veri akışını tanımlar. Servisler ve Kafka topic’leri henüz oluşturulmadı.

## Bileşen sorumlulukları

| Bileşen | Önerilen ad | Sorumluluk |
| --- | --- | --- |
| SUMO | `sumo` | OpenStreetMap tabanlı yol ağında trafik ve sinyal durumlarını simüle eder. |
| Python veri üreticisi | `traffic-producer` | Araç ve kavşak gözlemlerini TraCI ile okuyup zaman damgasıyla Kafka’ya yayınlar. |
| Kafka | `kafka` | Ham gözlemleri, pencere metriklerini ve kontrol olaylarını taşır. |
| Spark | `spark` | Structured Streaming işini yürütmek için kullanılacak işlem altyapısıdır. |
| Akış analizi | `traffic-streaming` | Kuyruk uzunluğu, ortalama bekleme süresi, ortalama hız ve doluluğu kısa pencerelerde kavşak bazında hesaplar. |
| Karar ve kontrol | `traffic-controller` | Kavşak metriklerini eşiklerle değerlendirir. Yüksek yoğunluk belirlenen sayıda ardışık pencere boyunca sürerse uygun ön tanımlı planı seçer ve güvenli faz geçişiyle TraCI üzerinden uygular. |
| ClickHouse | `clickhouse` | Pencere metriklerini ve kontrol olaylarını saklar. |
| Grafana | `grafana` | ClickHouse verileriyle kavşakların anlık durumunu, seçili planı, kuyruk ve bekleme göstergelerini ve kontrol değişikliklerinin zaman çizelgesini gösterir. |

## Veri akışı

1. Üretici SUMO’dan aldığı gözlemleri `traffic.telemetry.raw` topic’ine yayınlar.
2. Spark akış işi bu gözlemleri pencerelere alır, hesaplanan göstergeleri `traffic.intersection.metrics` topic’ine yayınlar ve ClickHouse’a kaydeder.
3. Ayrı karar servisi pencere metriklerini tüketir ve gerekli plan değişikliğini TraCI üzerinden SUMO’da uygular. Uygulama olayları `traffic.control.events` topic’i üzerinden ClickHouse’a aktarılır.
4. Grafana pencere metriklerini ve kontrol olaylarını ClickHouse’tan okur. Uçtan uca gecikme, SUMO gözleminin üretilmesi ile o gözleme dayanan kararın fiilen uygulanması arasında ölçülür.

Planlanan kontrol kuralları düşük, orta ve yüksek yoğunluğu ayırt eder. WP04’te temel ve alternatif sinyal programları hazırlandı. Eşikler, ardışık pencere sayısı, histerezis, minimum kontrol aralığı ve çalışma anında program değiştirme mantığı bekliyor. TraCI oturum yönetimi, olay şemaları ve ClickHouse’a olay yazan bileşen ilgili iş paketlerinde kararlaştırılacak. [Trafik ışığı programları](TRAFFIC_LIGHTS.md)

## Yapılandırma kuralları

- [`config/project.json`](../config/project.json) depoda sürümlenen ortak ayarları içerir. Servis ve Kafka topic adlarının kaynağı bu dosyadır. JSON’daki `null` bekleyen bir kararı gösterir. Dosya yolları depo köküne göre, süre anahtarları saniye cinsinden tanımlanır.
- [`.env.example`](../.env.example) ortama bağlı değişkenleri belgeler. Boş değerler ileride yerel ortama göre doldurulur. Gelecekteki yerel `.env` dosyası Git dışında tutulur. Kimlik bilgileri ve gizli anahtarlar sürümlenmez. WP01’de bu ayarları okuyan bir servis mevcut değildir.
- Ağ, rota ve senaryo tanımları `simulation/` altında sürümlenebilir. Ham simülasyon çıktıları `simulation/output/`, ham deney çıktıları `results/raw/`, diğer yerel servis verileri `.local/` altında tutulur. Sürümlenecek nihai deney sonuçlarına `results/` altında yer verilir.
