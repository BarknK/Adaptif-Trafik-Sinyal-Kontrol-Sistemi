# SUMO’da güvenli program uygulama

`services.controller.run_adaptive` tek bir SUMO sürecine ve tek bir TraCI bağlantısına sahiptir. Aynı adım döngüsü WP10 telemetrisini yayımlar, Kafka’daki kapanmış WP12 pencere kayıtlarını alır, WP13 sınıfını ve WP14 önerisini hesaplar ve uygun anda programı doğrulayarak uygular. Spark, ölçü hesaplayan katmandır. Varsayılan [sabit zamanlı çalıştırıcı](TRACI_INTEGRATION.md) kendi giriş noktasından kullanılır.

## Canlı çalıştırma

Python 3.12 ortamına üretici, Kafka ve Spark bağımlılıklarını kur. SUMO 1.26.0 ve broker hazırken proje kökünden konuları oluştur. [Kafka kurulumu](KAFKA.md) · [Spark kurulumu](SPARK_INGESTION.md)

```bash
python -m infrastructure.kafka.init_topics
run_id=$(python -c 'from uuid import uuid4; print(uuid4())')
export WP15_RUN_ID="$run_id"
export PYSPARK_SUBMIT_ARGS="--master local[2] --conf spark.sql.shuffle.partitions=3 pyspark-shell"
checkpoint=$(mktemp -d)
python -m services.streaming.window_metrics --run-id "$WP15_RUN_ID" \
  --checkpoint "$checkpoint" --lateness-seconds 5
```

Spark’ı çalışır durumda bırak. İkinci terminalde aynı UUID’yi `WP15_RUN_ID` olarak ayarla ve aşağıdaki komutu çalıştır. Her koşuda yeni UUID ve yeni yerel dosyalar kullan.

```bash
python -m services.controller.run_adaptive --run-id "$WP15_RUN_ID" \
  --scenario normal --seed 42 --sample-interval 5 --max-steps 145 --step-delay 0.45 \
  --events control.jsonl --phase-trace phases.jsonl
```

`--step-delay` her devam eden adımdan sonraki isteğe bağlı duvar saati beklemesidir. Spark’ın mikro partileri işleyebilmesi için canlı gözlemde 0,45 s kullanıldı. Varsayılan 0 ile SUMO olabildiğince hızlı ilerler; Spark yetişemezse uygun öneri çıkmayabilir. Broker adresini mevcut `KAFKA_BOOTSTRAP_SERVERS`, `--bootstrap-servers` veya `--internal` seçenekleriyle ver. Spark ve çalıştırıcı aynı konu yapılandırmasını kullanmalıdır.

## Zaman, bekleme ve veri kapsamı

Yalnız aynı koşu UUID’si, senaryo, seed, adaptif mod ve doğrulanmış TLS kimliğine sahip kayıtlar değerlendirilir. Gelecekte biten veya bitişi varsayılan olarak 45 simülasyon saniyesinden eski olan pencere reddedilir. Kafka her adımda bloklamadan ve en çok 256 mesajla taranır. Aynı adımda gelen uygun kayıtlar pencere bitişine göre sıralanır. Sonraki adımda ulaşan daha eski pencere WP14 tarafından atlanır. Birikmiş Kafka kayıtları bütçe içinde okunur, yaş sınırını aşanlar uygulamaya katılmaz.

Her kavşağın en çok bir bekleyen önerisi vardır. Yeni pencere aynı hedefi destekliyorsa öneriyi tazeleyebilir. Yeni kanıt hedefi desteklemiyorsa önceki öneri iptal edilir. Güvenli sınır varsayılan olarak son teklif veya yenilemeden sonraki 120 simülasyon saniyesi içinde gözlenmelidir. Süresi dolan öneri kapanır. Daha sonraki uygun pencere yeni bir öneri oluşturabilir. Yüksek program için güncel ardışık yüksek sayısı korunur. Uygulamalar arasındaki minimum aralık, WP14 öneri saatinden bağımsız olarak son doğrulanmış uygulama üzerinden de ölçülür. Yaş, süre ve okuma bütçesi `control.actuation` altında ayarlanabilir.

Metrik yoksa mevcut SUMO programı devam eder. Başlangıç broker hazırlığı için 8 saniye ayrılır. Tüketicide broker kaybı, TraCI hatası veya yazım hatası görünür olduğunda çalışma başarısız durur. Telemetri ve kontrol olayları WP10’un sınırlı asenkron kuyruğunu kullanır. Dolu kuyruk en fazla 5 saniye bekletir ve kapanışta her yayıncı en fazla 12 saniye onay bekler. Son adımda veya süresi dolmuş öneriyle program uygulanmaz.

## Güvenli sınır

Adaptif başlatma, senaryonun orijinal ek dosya listesinde yalnız sabit program dosyasının yerine doğrulanmış WP04 kataloğunu verir. Varsayılan açılış yine `fixed_normal` olur. Çalıştırıcı katalogdaki temel diziyi orijinal temel dizinin faz ve süreleriyle karşılaştırır. Alternatiflerin sinyal durum sırası temel programla aynı olmalıdır. Her döngü sıralı yeşil, sarı ve tüm-kırmızı faz gruplarından oluşur. Başlangıçta TraCI’dan okunan statik programlar ve faz süreleri katalogla bire bir karşılaştırılır.

Çalıştırıcı her bir saniyelik adımda aynı programın doğal faz dizisini ve sonraki geçiş zamanını doğrular. Program değişikliği yalnız son tüm-kırmızı fazdan 0. faza doğal geçiş gözlendiğinde yapılır. `setProgram` çağrısından hemen sonra TraCI’dan program kimliği, faz 0, değişmeyen sinyal dizisi ve hedef programın yeşil bitiş zamanı doğrulanır. Uygulama yalnız program kimliğini değiştirir. Doğrulama başarısızsa uygulama belirsiz olarak kaydedilir ve simülasyon ilerletilmez. [SUMO TraCI program komutu](https://sumo.dlr.de/docs/TraCI/Change_Traffic_Lights_State.html#command-0xc2-change-traffic-light-state)

SUMO 1.26.0’da doğal geçişin ilk gözlendiği adım, raporlanan faz zamanından bir adım sonra gelir. Örneğin ilk kavşakta tüm-kırmızı faz zamanlayıcıda 90. saniyede biter. Çalıştırıcı bu sınırı 91. saniye örneğinde görür. Çağrı faz 0’ı korur ve yeşil bitiş zamanını hedef programın süresine göre aynı faz başlangıcından hesaplar.

## Denetim olayları

`--events` her koşu için yeni bir yerel JSON Lines dosyası gerektirir. Canlı mod aynı v1 olayları `traffic.control.events` konusuna `<run_id>:<intersection_id>` anahtarıyla yazar. Son koşu olayı kavşak kimliği taşımadığı için anahtarın kavşak kısmı boştur. Sıra numarası ve koşu UUID’si olay kimliğini belirler. Öneri olayının kimliği, `proposal_id` alanında sonraki olayları bağlar. Uygulama en son destekleyen pencerenin `source_metric_id`, `decision_id` ve kaynak UTC zamanlarını taşır. Önerinin ilk kaynağı kendi olayında kalır.

Olaylar `proposed`, `refreshed`, `deferred`, `declined`, `expired`, `applying`, `applied`, `failed` ve `finished` durumlarını kullanır. `applying` komuttan önce yerelde tutulur. `applied` TraCI geri okumasından sonra kaydedilir. Yerel kayıt, Kafka yayımından önce yazılır. Kafka onayı ve TraCI uygulaması tek işlem oluşturmaz. Kesinti veya yeniden teslim halinde yerel dosya ve `event_id` ile kayıtlar karşılaştırılabilir. Uygulama sonucu belirsizse otomatik yeniden komut gönderilmez.

## Tekrarlanabilir SUMO geçiş kontrolü

Aşağıdaki komut kontrollü WP12 biçimli girdiyi, pencerelerin simülasyon bitiş zamanında oynatır. Yerel olay ve faz dosyalarını üretir. [Kontrollü metrik girdisi](examples/adaptive-metrics-replay.jsonl)

```bash
python -m services.controller.run_adaptive --run-id 00000000-0000-0000-0000-000000000015 \
  --replay-metrics docs/examples/adaptive-metrics-replay.jsonl --max-steps 220 \
  --events replay-control.jsonl --phase-trace replay-phases.jsonl
```

| Kavşak | Gözlenen sarı | Gözlenen tüm-kırmızı | Faz 0 ve doğrulanan uygulama |
| --- | --- | --- | --- |
| `1625834504` | 84 s `rrryy` | 88 s `rrrrr` | 91 s `GGGrr` · `adaptive_high` |
| `5553356464` | 84 s `yrrr` | 88 s `rrrr` | 91 s `rGGG` · `adaptive_high` |
| `donanma_joined` | 100 s `rrrrrryy` | 104 s `rrrrrrrr` | 107 s `rrGGGGrr` · `adaptive_high` |
| `1625834504` | 174 s `rrryy` | 178 s `rrrrr` | 181 s `GGGrr` · `adaptive_low` |
| `5553356464` | 174 s `yrrr` | 178 s `rrrr` | 181 s `rGGG` · `adaptive_low` |
| `donanma_joined` | 206 s `rrrrrryy` | 210 s `rrrrrrrr` | 213 s `rrGGGGrr` · `adaptive_low` |

Canlı testte SUMO 1.26.0, Kafka 4.1.2 ve Spark 4.0.1 kullanıldı. Bağımsız tüketici 592 ham gözlem, 39 pencere metriği ve yerel dosyayla eşleşen 38 kontrol olayı okudu. Gerçek pencereler bir orta ve iki düşük program değişikliğine yol açtı. Bu üç uygulama kaynak metrik kimliği ve kaynak UTC zamanlarıyla eşleşti.

Sabit zamanlı kontrol için `python -m services.producer.run_simulation --scenario normal --seed 42 --max-steps 145` çalıştırıldı. Üç kavşak koşu sonunda `fixed_normal` kaldı. WP09 Docker Compose ve named-volume kontrolleri açıktır. [Kafka takibi](KAFKA.md)

`python -m unittest discover -s tests -p test_actuation.py -v` ile 7 hedefli test, tam proje testlerinde 53 test ve Kafka yönetim testlerinde 4 test geçti. Kapalı brokerla çalıştırma 8 saniyelik hazırlık sınırında hata verdi ve uygulama olayı üretmedi.
