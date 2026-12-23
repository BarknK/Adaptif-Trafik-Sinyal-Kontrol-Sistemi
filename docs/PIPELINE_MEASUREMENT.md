# Uçtan uca gecikme ve akış ölçümü

WP19 seçilen bir koşuya ait üç Kafka akışını okur ve JSON raporu üretir. Koşu UUID’si ve kontrol modu zorunludur. Senaryo ve seed aynı UUID/mod içinde tutarlı olmalıdır. Üretici, Spark, TraCI, ClickHouse ve pano sözleşmeleri kullanılmaya devam eder. [Ham telemetri](TELEMETRY.md) · [Pencere zamanları](WINDOW_METRICS.md) · [Uygulama olayı](ADAPTIVE_ACTUATION.md) · [Analitik şema](CLICKHOUSE.md)

## Ölçüm saatleri

Yalnız WP15’in TraCI geri okumasını başarılı olarak kaydettiği `applied` olayları gecikme adayıdır. Kaynak pencere, `source_metric_id` ile bulunur. Koşu, kavşak, senaryo, seed, kontrol modu ve pencere sınırları eşleşmelidir. Olaydaki kaynak UTC zamanları pencerenin kaynak UTC zamanlarıyla karşılaştırılır. Her örnek raporda olay ID’sini, metrik ID’sini, kavşağı ve kullanılan zamanları taşır.

- **En eski örnekten gecikme** uygulama kaydının UTC zamanı eksi pencereye katkı veren ilk gözlemin `first_produced_at_utc` zamanıdır.
- **En yeni örnekten gecikme** aynı uygulama zamanı eksi `last_produced_at_utc` zamanıdır.
- Uygulama zamanı WP15’in faz/program geri okumasından hemen sonraki `recorded_at_utc` değeridir. WP16 aynı değeri `applied_at_utc` olarak saklar. Simülasyon saniyeleri ayrıca taşınır. Kontrolün simülasyon zamanı pencere bitişinden önceyse kayıt ölçüme girmez.
- UTC farkının içinde Spark pencere kapanışı, Kafka aktarımı, karar ve güvenli uygulama sınırına kadar geçen gerçek bekleme bulunur. WP12 watermark’ı simülasyon saatinde ilerler. Bu rapor söz konusu aşamaları ayrı ayrı süre olarak ölçmez. Aynı simülasyon penceresi, farklı duvar saati hızlarında farklı gecikme üretebilir.

Aynı makinedeki süreçler ortak duvar saatini kullanır. Ayrı makinelerde senkronize UTC saatleri gerekir. Saat sıçraması veya büyük sapma süreleri etkileyebilir. Eksik, ters veya uyumsuz zamanlar, kayıp metrik ve doğrulanmamış olaylar neden koduyla raporlanır. En eski kaynaktan süre `--max-latency-seconds` değerini aşarsa (varsayılan 120 s) ölçü **suspect_elapsed** olarak listelenir ve özetlerden çıkarılır. Bu sınır deneysel bir kabul eşiğidir. Uygulama zamanı çözülemeyen adaylar denetim için listelenir ve dönem içine atanmaz. Geçerli örnek yoksa özetin örnek sayısı 0, ölçüleri JSON `null` olur.

Özet birimi saniyedir. `p50` ve `p95` sıralı örneklerde `ceil(n × p)` konumunu kullanır (en yakın sıra yöntemi). Örnek sayısı, minimum, ortalama ve maksimum da verilir. Küçük örneklemlerde p95, maksimum örnek olabilir.

## Kayıt hızı ve süreklilik

UTC gözlem aralığı **[başlangıç, bitiş)** biçimindedir. Her hızın paydası aynı tam duvar saati aralığıdır. Paylar ayrı ayrı raporlanır.

| Akış | Pay ve kullanılan zaman |
| --- | --- |
| `raw` | Geçerli ve tekil WP10 ham kayıtları, kaynak `produced_at_utc`. |
| `metrics` | Geçerli ve tekil Spark çıktısı, Kafka mesaj zamanı. |
| `control` | Geçerli ve tekil kontrol çıktısı, Kafka mesaj zamanı. `control_by_status` uygulama dahil durumları ayrı sayar. |

Kafka mesaj zamanı, konunun CreateTime veya LogAppendTime davranışına tabidir. Kaynağın veya brokerın saatini gözlem başlangıcı ve bitişiyle karşılaştırılabilir tut. Rapor bir Kafka çıktı hızıdır. ClickHouse yazım hızı veya Spark işlemci kapasitesi ayrı ölçüm gerektirir. Zaman damgası yoksa kayıt ilgili hızın payına girmez. Ham, metrik ve kontrol oranları akışın farklı aşamalarını temsil eder. Başlangıç, boş bekleme ve kapanış süreleri seçilen aralığa dahildir. `--step-delay`, Kafka birikimi ve watermark kapanışı gözlem sayılarını etkileyebilir.

Gözlem adımları için ilk ve son adımı ve gerçek örnekleme sıklığını kullan. Beklenen örnekler, bu adım sınırları içindeki `--sample-every-steps` katlarıdır. WP08 koşu sonunda ayrıca örnek alabilir. Bunu beklenen kümeye eklemek için `--include-final-step` kullan. Üç hedef kavşakta ham `intersection` kayıtları üzerinden beklenen, gözlenen ve eksik adımlar, ilk 50 boşluk ve ardışık en uzun eksik örnek dizisi raporlanır. Araçsız kavşak kaydı mevcut örnek olarak sayılır. Boş araç akışı tek başına kayıp örnek göstergesi değildir. Kapanmış metrik sayısı ayrıca verilir. Watermark yüzünden son pencere açık kalabilir.

`non_applied_control_records` öneri ve diğer kontrol kayıtlarını sayar. `published_metric_ids_without_matched_verified_application` gözlem döneminde yayımlanan ve aynı dönemde eşleşen doğrulanmış uygulaması bulunmayan metrik kimliklerini sayar. Bu sayı, her pencerenin program önerisi ürettiğini varsaymaz. Sabit zamanlı koşuda uygulama olayı yoksa gecikme ölçümü boş kalır.

## Çalıştırma

Proje kökünde Kafka istemci bağımlılığı ve saklanan üç proje konusu hazır olmalıdır. Aşağıdaki örnek, WP15’in 145 adımlık, adım başına 0,45 saniye beklemeli adaptif koşusunu yeniden hesaplar. Başka bir koşuda UUID, mod, UTC aralığı ve örnekleme adımlarını o koşunun değerleriyle değiştir.

```bash
python -m experiments.measure_pipeline \
  --run-id 00000000-0000-0000-0000-000000000150 --control-mode adaptive \
  --from-utc 2026-12-12T22:10:20Z --to-utc 2026-12-12T22:11:45Z \
  --first-step 1 --last-step 145 --sample-every-steps 5 --include-final-step \
  --save-snapshot capture.jsonl > measurement.json
```

Broker adresi için `KAFKA_BOOTSTRAP_SERVERS` veya `--bootstrap-servers` kullanılabilir. Komut konuların bölüm sınırlarını başta alır ve o sınırlara kadar okur. Grup ofseti kaydetmez. `--kafka-timeout` varsayılan 30 saniye, `--max-records` varsayılan 50.000 ofset sınırıdır. Saklanan aralık sınırı aşarsa işlem durur. `--save-snapshot` yeni dosya gerektirir. Aynı yakalamadan çevrimdışı hesaplamak için aynı komutta `--save-snapshot capture.jsonl` yerine `--snapshot capture.jsonl` kullan.

Kopyalar akış başına mantıksal kimlikle ayıklanır. Aynı JSON içeriğinin tekrarında saklanan en erken geçerli Kafka zamanı kullanılır. Aynı kimlikte farklı içerik çelişki olarak raporlanır ve o kimlik hesaplardan çıkarılır. Kafka saklama süresi ve sonradan yeniden yayımlama, elde kalan en erken mesaj zamanını değiştirebilir. Özgün hız karşılaştırması için koşunun özgün yakalamasını sakla. Kimliği veya run bilgisi bulunmayan bozuk mesajların bazıları hiçbir koşuya bağlanamaz. Yeni SUMO koşusu yeni UUID kullanmalıdır.

## Kaynak mutabakatı ve pencere yayım gecikmesi

Sabit koşuyu üretici JSONL dosyasıyla birlikte çalıştır. `--expected-raw-jsonl` ile aynı dosyayı ve koşunun gerçek UUID/UTC aralığını ölçüm komutuna ver. Uygun kayıtlar kimlik ve içerikle karşılaştırılır. Kayıp, beklenmeyen ve içeriği farklı kimlikler sayılır. Aynı içeriğin yeniden teslimi tek kayıttır. Çelişkili kimlikler denetimde görünür. Mutabakat sağlanmazsa komut JSON raporu yazar ve çıkış kodu 2 döndürür. Kafka tutma süresi, yanlış zaman aralığı veya eksik kaynak dosyası da uyuşmazlık oluşturabilir. Boş veya yanlış koşuya ait kaynak dosyası hata verir. Bu kontrol, üreticinin kaydettiği ham olayların seçilen Kafka yakalamasına ulaşıp ulaşmadığını sınar.

`--window-publication-latency`, Kafka pencere mesaj zamanı ile o pencereye katkı veren en yeni kaynak UTC örneği arasındaki farkı ölçer. Özet saniye cinsindendir. Spark su işareti beklemesi, Spark başlangıç/işleme süresi ve mesaj yayımlama zamanlaması bu farka dahildir. Kafka CreateTime ve LogAppendTime ayarları zamanın anlamını etkiler. Eksik veya ters saatler ölçümden ayrı sayılır. SUMO’ya uygulama gecikmesi önceki rapor alanlarında kalır. İki seçenek de canlı Kafka veya `--snapshot` ile kullanılabilir. Seçenekler verilmediğinde özgün WP19 JSON sözleşmesi kullanılır.

Sınırı tamamlanan Kafka bölümleri duraklatılır. Böylece çalışmaya devam eden üreticilerin anlık görüntüye ait olmayan yeni kayıtları, bitmemiş bölümlerin okunmasıyla yarışmaz. Okuyucu grup ofseti yazmaz.

## Özgün WP19 doğrulaması

- `python -m unittest discover -s tests -p test_pipeline_measurement.py -v` ile beş hedefli test geçti. Tam proje testlerinde 70, Kafka yönetiminde 4 test geçti.
- WP15’te canlı üretilmiş verinin bağımsız Kafka 4.1.2 kopyası, 85 saniyelik UTC aralığıyla okundu. 592 ham kayıt, 39 kapanmış pencere ve 38 kontrol olayı ölçüldü. Hızlar sırasıyla 6,965, 0,459 ve 0,447 kayıt/s. Üç kavşakta da 29/29 ham kavşak örneği bulundu. Üç uygulama, 35 diğer kontrol olayı ve eşleşen uygulaması olmayan 36 yayımlanmış pencere vardı.
- Üç uygulama için en eski/en yeni katkıdan ortalama süre sırasıyla 10,436 s ve 8,170 s. Nearest-rank p95 sırasıyla 12,253 s ve 9,989 s. Ham pencere kaynak zamanları, yerel TraCI olayı ve bağımsız ClickHouse mikrosaniye sorgusu her üç uygulamada eşleşti. Kaydedilen yakalamadan tekrar hesaplanan rapor bayt düzeyinde aynıydı. Bu sonuç tempolu bir önceki canlı koşunun ölçümüdür. [Doğrulama raporu](examples/wp19-paced-measurement.json)
- WP09 Docker başlatma, ağ ve named-volume testleri açık. Grafana eklentisi üzerinden uçtan uca pano kontrolü, Unix soketi destekleyen ortamda açık. [Kafka takibi](KAFKA.md) · [Grafana pano takibi](GRAFANA_DASHBOARD.md)

## WP19 revizyon denetimi

| Katman | Gözlenen sonuç |
| --- | --- |
| Kafka | Gerçek Kafka 4.1.2 üzerinde üç proje konusu, bölüm sayısı, RF ve tutma politikası doğrulandı. İkinci başlangıç konuları yeniden yaratmadan geçti. Geçici konu üzerinde anahtar ve değer baytları eşleşti. Aynı veri diziniyle bağımsız broker yeniden başlatıldığında 585 ham kayıt ve 42 pencere yeniden okundu. Kafka-only Compose modeli statik ayrıştırmada iç ve dış listener adreslerini, loopback eşlemesini ve `kafka_data` volume’unu doğruladı. |
| Spark | Resmî Spark 4.0.1 Kafka bağlayıcısı ile yeni UUID ve checkpoint kullanan Structured Streaming sorgusu, 145 adımlık sabit koşunun Kafka kayıtlarını okuyup 42 pencere yayımladı. Mevcut UTC, pencere, geç veri ve şema hata politikası korundu. |
| ClickHouse | Gerçek ClickHouse 25.8.33.6 üzerinde şema başlangıcı ve Kafka pencere aktarımı geçti. Salt okunur hesapla pano SQL’leri üç kavşakta sonuç verdi. |
| Grafana | Altı panelin JSON ve veri kaynağı bağları sınandı. Milisaniyeli makroların eşdeğerleriyle gerçek ClickHouse SQL’i özet için 3, dört zaman serisinin her biri için 42 ve sabit koşu kontrol tablosu için 0 satır verdi. Bu işlem Grafana eklenti çağrısının yerine geçmez. [Yerel Grafana kontrolleri](GRAFANA_DATASOURCE.md) |
| Ölçüm | Gerçek üretici dosyası ve broker yakalamasında 585/585 tam kimlik/içerik eşleşmesi. Üç kavşakta da 29/29 örnek. Canlı brokerdan ve kaydedilmiş yakalamadan rapor bayt düzeyinde eşleşti. Denetim kaynağından tek kayıt çıkarılan negatif kontrolde bir beklenmeyen kayıt ve çıkış kodu 2 gözlendi. |

Bu kısa sabit koşuda 36,34 saniyelik gözlem aralığında 16,097 ham kayıt/s ve 1,156 pencere/s ölçüldü. Spark sorgusu üretici bittikten sonra başlatıldı. 42 pencerenin en yeni kaynak örneğinden Kafka mesaj zamanına p95 süresi **19,054 saniye** ve sorgu başlangıcı bu sürenin içindedir. Sabit koşuda kontrol uygulaması bulunmadığı için uçtan uca uygulama gecikmesi tanımsızdır. Bir çevrimdışı negatif kontrol çağrısı 0,210 sn duvar saati, 0,209 sn CPU ve 18.004 KiB tepe RSS kullandı. Bu örnek tüm yığının kaynak tüketimini göstermez. Özgün adaptif ölçüm arşivlenen canlı yakalamadan yeniden üretildi ve varsayılan raporun baytları eşleşti.

Gerçek deneme kanıtları [JSON raporu](examples/wp19-revision-fixed-measurement.json), [Kafka yakalaması](examples/wp19-revision-fixed-kafka.jsonl.gz) ve [üretici çıktısı](examples/wp19-revision-fixed-producer.jsonl.gz) dosyalarındadır. Proje kökünden aşağıdaki komutlar raporu yeniden üretir. Grafana, ClickHouse, Spark veya Docker çalıştırmak gerekmez.

```bash
mkdir -p .local/wp19
gzip -dc docs/examples/wp19-revision-fixed-kafka.jsonl.gz > .local/wp19/kafka.jsonl
gzip -dc docs/examples/wp19-revision-fixed-producer.jsonl.gz > .local/wp19/producer.jsonl
python - <<'PY'
import json
from pathlib import Path
import subprocess
import sys

reference = Path("docs/examples/wp19-revision-fixed-measurement.json")
expected = json.loads(reference.read_text(encoding="utf-8"))
period = expected["observation"]
result = subprocess.check_output([
    sys.executable, "-m", "experiments.measure_pipeline",
    "--run-id", expected["run_id"], "--control-mode", expected["control_mode"],
    "--from-utc", period["from_utc"], "--to-utc", period["to_utc"],
    "--first-step", "1", "--last-step", "145", "--sample-every-steps", "5",
    "--include-final-step", "--snapshot", ".local/wp19/kafka.jsonl",
    "--expected-raw-jsonl", ".local/wp19/producer.jsonl", "--window-publication-latency",
])
assert json.loads(result) == expected
PY
```

73 proje testi, dört Kafka yönetim testi ve Grafana başlatıcısının Bash sözdizimi kontrolü geçti. Docker CLI ve daemon soketi mevcut değildi. Windows komutları, Docker konteyner açılışı ve ağ/volume devamlılığı ile Grafana veri kaynağı sağlık, sorgu ve tarayıcı testleri açık. Önceki Unix soketi reddi tekrar denenmedi. [Kafka Docker doğrulaması](KAFKA.md#docker-volume-doğrulaması) · [Grafana pano akışı](GRAFANA_DASHBOARD.md)
