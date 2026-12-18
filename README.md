# Gerçek Zamanlı Büyük Veri Tabanlı Adaptif Trafik Sinyal Kontrol Sistemi

Proje, gerçek bir kentsel yol ağında birbirini etkileyen en az üç sinyalize kavşağı simüle etmeyi ve trafik yoğunluğuna göre önceden tanımlı sinyal planları arasında geçiş yapmayı amaçlar. Eşik tabanlı adaptif kontrol, aynı senaryolarda sabit zamanlı kontrolle karşılaştırılacaktır. Makine öğrenmesi ve pekiştirmeli öğrenme kapsam dışıdır.

**Durum.** WP01 ile depo yapısı, yapılandırma şablonları ve ön mimari hazırlandı. WP02’de Kocaeli’nin Gölcük ilçesindeki D-130 kent geçişi seçildi ve ham OpenStreetMap verisi eklendi. WP03’te SUMO ağı ve üç kavşağın araç bağlantıları doğrulandı. WP04’te sabit zamanlı `fixed_normal` programı ve üç alternatif program her kavşak için doğrulandı. WP05’te üç sentetik trafik senaryosu ve üç tohum için dokuz rota veri kümesi ile taşınabilir SUMO ayarları hazırlandı.

Kavşaklar, yol bağlantıları, sınır kutusu ve harita atfı [çalışma alanı belgesinde](docs/STUDY_AREA.md) yer alır.

Ağı yeniden üretme, doğrulama ve SUMO-GUI ile açma adımları [SUMO ağı belgesinde](docs/SUMO_NETWORK.md) yer alır.

Gölcük’teki kavşakların fazları, programların yüklenmesi ve doğrulama komutları [trafik ışıkları belgesinde](docs/TRAFFIC_LIGHTS.md) yer alır.

Talep oranları, rota üretimi ve kısa SUMO doğrulaması [trafik senaryoları belgesinde](docs/TRAFFIC_SCENARIOS.md) yer alır.

WP06 tamamlandı. R1’de Donanma’daki iki araçlı blokaj giderildi. Üç sabit zamanlı senaryo seed 42 ile 1.800 saniye boyunca tekrar doğrulandı. [Tanı, ölçümler ve komutlar](docs/SIMULATION_VALIDATION.md)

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

## Planlanan çalıştırma

Temel servisler Docker Compose ile birlikte başlatılacak. Her deneyde aynı yol ağı, talep, rota dosyası, simülasyon süresi ve başlangıç koşullarıyla sabit zamanlı ve adaptif kontrol karşılaştırılacak. En az bir normal ve iki yoğunluk veya bozulma senaryosunun her biri, her iki yaklaşım için en az üç farklı tohumla çalıştırılacak. Çalıştırma komutları, ilgili servisler ve deney akışı hazır olduğunda bu belgeye eklenecek.
