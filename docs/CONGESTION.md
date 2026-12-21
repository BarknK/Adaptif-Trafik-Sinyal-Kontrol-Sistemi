# Kavşak yoğunluk sınıflandırması

WP13 kapanmış [WP12 kavşak pencerelerini](WINDOW_METRICS.md) yapılandırılabilir eşiklerle değerlendirir. WP14, Kafka veya dosya bağımlılığı olmadan `services.controller.congestion` modülündeki `load_policy(project_config)` ve `classify_window(metric_record, policy)` işlevlerini çağırabilir. Her çağrı bir pencereye karşılık gelir. Çağrı sırası sonucu değiştirmez.

## Başlangıç eşikleri

Eşikler `config/project.json` içindeki `control.thresholds` alanındadır. Varsayılanlar saha ölçümüyle kalibre edilmemiş başlangıç değerleridir. Kuyruk değerleri WP12’deki kavşak toplamını temsil eder. Bekleme ve hız araç gözlemi ağırlıklı ortalamalardır. Doluluk şerit uzunluğu ağırlıklı gözlemlerin ortalamasıdır.

| Gösterge | Orta eşiği | Yüksek eşiği | Yoğunluk yönü |
| --- | ---: | ---: | --- |
| `mean_queue_length_m` | 35 m | 80 m | Artış |
| `mean_waiting_time_s` | 15 s | 35 s | Artış |
| `mean_speed_mps` | 8 m/s | 4 m/s | Azalış |
| `mean_occupancy_pct` | %20 | %40 | Artış |

Kuyruk, bekleme ve doluluk için değer yüksek eşiğine eşit veya büyükse gösterge yüksek sayılır. Orta eşiğine eşit veya büyük olan kalan değerler orta sayılır. Hız için yüksek ve orta eşiklerinde karşılaştırma ters yönde ve yine eşitlik dahil yapılır. Her göstergenin kalan değerleri düşüktür.

En az iki yüksek gösterge varsa sonuç `high` olur. Aksi durumda en az bir orta veya yüksek gösterge `medium` sonucu verir. Tüm uygulanabilir göstergeler düşükse sonuç `low` olur. Bir gösterge kötüleştikçe diğer göstergeler sabitken sınıf düşmez.

`TRAFFIC_CONFIG_PATH` ile proje JSON’unun alternatif bir kopyası seçilebilir. Dört göstergenin her biri için `medium` ve `high` eşikleri gerekir. Eşikler sonlu ve negatif olmayan sayılardır. Yüksek eşik, hızda orta eşikten kesin olarak küçük, diğer göstergelerde kesin olarak büyük olmalıdır. Doluluk eşikleri 0–100 arasındadır. `min_samples` pozitif tam sayı olmalıdır ve varsayılanı 2’dir. Bu sayı asgari gözlem kanıtıdır. WP12 örnekleme sıklığı ve adım aralığı, bir pencerenin eksiksizliğini tek başına belirlemez.

## Boş, eksik ve geçersiz veri

Geçerli bir araçsız pencerede araç sayısı sıfır, kuyruk sıfır, hız ve bekleme açıkça JSON `null` olur. Hız ve bekleme bu durumda oy kullanmaz. Sayısal kuyruk ve doluluk değerlendirilir. `reason.empty_window` bu durumu belirtir. Hiç kavşak gözlemi gelmeyen pencere, WP12 tarafından üretilmez.

Gerekli bir gösterge yoksa veya araç bulunan bir pencerede `null` ise sonuç `insufficient_data` olur. Asgari örnek sayısına ulaşmayan pencere aynı durumla ve `too_few_samples` nedeniyle döner. Yanlış sürüm veya kimlik, tutarsız sayaçlar ve zamanlar, sonlu olmayan veya birim aralığı dışındaki değerler `invalid` sonucunu verir. Her iki durumda da `congestion_level` JSON `null` olur.

## Çıktı v1

- `schema_version` 1, `source_metric_id` ise WP12 `metric_id` alanıdır. Koşu, senaryo, seed, kontrol modu, kavşak, pencere başlangıç/bitişi, üç örnek sayacı ve kaynak UTC sınırları taşıma sırasında korunur.
- `indicators` dört gözlenen göstergeyi içerir. Eksik veya sayıya çevrilemeyen değerler `null` olarak görünür.
- `disposition` alanı `classified`, `insufficient_data` veya `invalid` olur. `reason.code` makinece okunabilir nedeni taşır. Eşik değerlendirmesinde gerekçe gösterge sınıflarını ve araçsızlık işaretini de içerir.
- `policy` uygulanan eşikleri ve asgari örnek sayısını taşır. Aynı girdi ve politika aynı sonucu üretir. WP12 yeniden teslimleri `source_metric_id` ile tanınabilir. Farklı politikalarla yapılan incelemeler kayıttaki politika üzerinden ayırt edilir.

## Kafka verisiyle doğrulama

`infrastructure/kafka/requirements.txt` bağımlılığını kurduktan ve WP12 sonuçları Kafka’ya yazıldıktan sonra proje kökünden çalıştır:

```bash
python -m services.controller.classify_metrics
python -m services.controller.classify_metrics --run-id "$run_id" --timeout 60
```

Komut `traffic.intersection.metrics` konusunun eldeki bölüm ofset aralıklarını başlangıçta belirler ve JSON Lines çıktısını stdout’a yazar. Her satırda Kafka konu, bölüm ve ofseti bulunur. Her çağrı eldeki veriyi yeniden okur. Ofset commit etmez ve Kafka’ya yazmaz. `--run-id` diğer koşuların kayıtlarını filtreler. Koşu kimliği okunamayan bozuk kayıtlar da tanı amaçlı çıktı verir. Bölümler arasında pencere sırası garanti edilmez. Broker adresi için `--bootstrap-servers`, `KAFKA_BOOTSTRAP_SERVERS` veya `--internal` kullanılabilir. Süre veya Kafka hatası, kısmi çıktı oluşmuş olsa bile sıfırdan farklı çıkış koduyla bildirilir.

## Test sonuçları

- `python -m unittest discover -s tests -p test_congestion.py -v` ile 5 sınıflandırma testi geçti. Proje testlerinin tamamı 39, Kafka yönetim testleri 4 başarılı sonuç verdi.

- Gerçek Kafka 4.1.2 üzerinde WP12’den kalan 38 pencere okundu. Canlı SUMO kökenli 33 pencerenin 22’si düşük, 8’i orta, 3’ü yetersiz örnek çıktı. Aynı 33 pencere yeniden okunduğunda sonuçlar bölüm/ofset bazında bire bir eşleşti. Bu dağılım kalibrasyon ölçümü değildir.
- İzole test brokerına WP12 biçiminde yayımlanan üç kontrollü kayıt düşük, orta ve yüksek çıktı. Bozuk JSON, kaynak ofsetiyle `invalid` olarak raporlandı.
- Docker Compose ve named-volume çalıştırma kontrolleri WP09 takibinde açıktır. [Kafka takibi](KAFKA.md)
