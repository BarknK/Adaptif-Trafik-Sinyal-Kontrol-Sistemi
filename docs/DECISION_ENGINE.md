# Sinyal programı öneri motoru

WP14, kapanmış [WP13 sınıflandırmalarından](CONGESTION.md) mevcut sabit süreli SUMO programları için öneri üretir. Çevrimdışı çalıştırıcı JSON Lines okur ve JSON Lines yazar. Her öneri, sonraki kararın referans durumunu ilerletir. Bu durum, SUMO’dan okunmuş veya SUMO’ya uygulanmış aktif programı temsil etmez.

## Kurallar ve yapılandırma

| Ayar | Varsayılan | Anlamı |
| --- | ---: | --- |
| `control.consecutive_high_windows` | 3 | Yüksek programı önermek için gerekli ardışık yüksek pencere sayısı |
| `control.recovery_windows` | 2 | Yüksek program referansından çıkmak için gerekli aynı seviyedeki ardışık düşük veya orta pencere sayısı |
| `control.min_control_interval_seconds` | 30 | İki değişiklik önerisinin pencere sonları arasında gereken en az simülasyon süresi |

Varsayılanlar deneysel olarak optimize edilmemiş başlangıç seçimleridir. Pencere sayıları pozitif tam sayı olmalıdır. En az kontrol aralığı sıfır veya pozitif tam sayı olabilir. Sıfır aralık bekleme kısıtını kaldırır. `TRAFFIC_CONFIG_PATH` ile alternatif proje yapılandırması kullanılabilir. WP13 ve WP14 eşik politikaları aynı olmalıdır.

Her koşu ve kavşak `fixed_normal` referansıyla başlar. Motor ilk değişiklik önerisi için bekleme aralığı uygulamaz. Düşük ve orta pencereler kendi programına adaydır. Yüksek pencereler, önce ardışık yüksek pencere eşiğini karşılar. Referans program yüksek olduğunda, bir düşük-orta geçişi toparlanma sayacını yeni seviyede birden başlatır. Yeni yüksek pencere toparlanma sayacını siler. Aday zaten referans program ise yeni öneri çıkmaz. Aday farklıysa bekleme süresi önceki değişiklik önerisinin pencere sonundan ölçülür. Tam sınırda yeni öneri verilebilir. Bekleme nedeniyle ertelenen aday, sonraki pencerenin güncel kanıtıyla yeniden değerlendirilir.

`control.signal_plans.alternative_programs` listesindeki sıra düşük, orta, yüksektir. Motor, temel programı ve üç alternatifi `control.signal_plans.file` kataloğunda her yapılandırılmış TLS kimliği için arar. Bir program eksikse, birden fazla kez varsa ya da statik program olarak tanımlanmamışsa başlatma hata verir. Mevcut katalogdaki `adaptive_low`, `adaptive_medium` ve `adaptive_high` üç hedef kavşak için kullanılabilir. [WP04 programları](TRAFFIC_LIGHTS.md)

## Veri sırası ve yeniden başlatma

Motor, her koşunun senaryo, seed, kontrol modu ve pencere genişliğini ilk tanımlanabilir pencereden bağlar. Koşu ve kavşak durumu ayrıdır. Bitişi bir sonraki pencerenin başlangıcına eşit olan pencereler ardışıktır. Aradaki boşluk her iki sayacı sıfırlar. Daha sonra gelen geçerli pencere yeni bir seri başlatabilir. Geçersiz veya yetersiz olarak sınıflandırılmış fakat güvenilir pencere kimliği taşıyan bir kayıt, pencereyi ilerletip her iki sayacı sıfırlar. Bu durumda referans program korunur. Kimliği bozuk, bilinmeyen kavşağa ait veya koşu bilgileriyle çelişen kayıt durumu ilerletmez.

Motorun `decide` çağrısı son pencerenin kopyasını ve önceki veya örtüşen pencereleri durum değişikliği olmadan raporlar. Daha eski kopyalar sıra dışı kayıt gibi işlenir. Çevrimdışı CLI kayıtları önce koşu, kavşak ve simülasyon başlangıcına göre sıralar. Aynı pencere için dosyadaki ilk kayıt önceliklidir. Kaynak, aynı `source_metric_id` için eşdeğer kopyalar sağlamalıdır.

Durum süreç belleğindedir. Yeniden başlatmada aynı yapılandırmayı ve aynı sıradaki giriş önekini baştan çalıştırmak durumu yeniden kurar. Yarım bir geçmişten başlatmak sayaçları başlangıç değerlerine getirir. Yeniden oynatılan öneriler, aynı `decision_id` ile tanınır. WP14 ofset veya öneri teslim durumu saklamaz.

## Çalıştırma ve WP15 arayüzü

Kafka’daki WP12 pencerelerini WP13 ile JSON Lines olarak al ve dışa aktarılan dosyayı yeniden oynat:

```bash
python -m services.controller.classify_metrics --run-id "$run_id" > classifications.jsonl
python -m services.controller.replay_decisions --input classifications.jsonl > recommendations.jsonl
```

`--input` olmadan standart girdi okunur. API için proje yapılandırmasını ve proje kökünü `load_rules(config, root)` çağrısına ver. Dönen kurallarla `DecisionEngine(rules)` örneği oluştur ve her sınıflandırma için `decide(record)` çağır. Bir motor örneğine pencere kayıtları sıra ile teslim edilmelidir.

V1 çıktı, kaynak koşu ve pencere kimliğini, `source_metric_id`, üç örnek sayacı, WP13 sınıfını, göstergeleri ve özgün UTC zaman sınırlarını içerir. `rules` uygulanan WP13 eşiklerini, zaman ayarlarını ve program eşlemesini taşır. `rule_id` sürüm ve kuralların SHA-256 özetidir. Karara kabul edilen her pencerenin `decision_id` alanı sürüm, kural özeti ve kaynak metrik kimliğinden türetilir. Her iki özet UTF-8 kodlu, anahtarları sıralanmış kompakt JSON üzerinde hesaplanır.

| `outcome` | Anlamı |
| --- | --- |
| `recommend` | `recommended_program` geçerli program önerisidir |
| `hold` | Pencere işlendi ve yeni program önerisi çıkmadı |
| `ignored` | Pencere durum makinesine alınmadı |

`reason`, sonucu açıklayan makinece okunabilir bir koddur. `state_before` ve `state_after` referans programı, sayaçları, son pencereyi ve son önerinin simülasyon saniyesini gösterir. `gap` önceki pencereyle süreklilik olmadığını belirtir. WP15, `recommend` sonucundaki kavşak kimliği ve programı güvenli uygulama katmanına bağlayabilir. Aktif programın doğrulanması, geçişin güvenli zamanı ve uygulama sonucu TraCI katmanının sorumluluğudur. [WP07 TraCI sınırı](TRACI_INTEGRATION.md)

## Doğrulama

- `python -m unittest discover -s tests -p test_decision.py -v` ile 7 hedefli test geçti. Tam proje testlerinde 46, Kafka yönetim testlerinde 4 test geçti.
- `python scripts/validate_traffic_lights.py --check-sumo` üç hedef kavşaktaki 12 programı doğruladı. SUMO her başlangıç programının faz dizisini sınadı.
- `python -m services.controller.replay_decisions --input classifications.jsonl` gerçek Kafka’dan alınmış 33 WP13 canlı SUMO penceresini okudu. 8 öneri ve 25 bekletme sonucu oluştu. Üç yetersiz pencere program önerisi üretmedi. İki çalıştırmanın JSON Lines çıktıları bayt düzeyinde eşleşti.
- Sırası karıştırılmış 12 kontrollü kayıtta aynı komut, 30, 60 ve 90. simülasyon saniyelerinde sırasıyla yüksek, düşük ve orta programı önerdi. Bir kopyayı atladı ve üç değişikliği bekleme aralığı nedeniyle erteledi.
- WP09 Docker Compose ve named-volume kontrolleri açık. [Kafka doğrulaması](KAFKA.md)
