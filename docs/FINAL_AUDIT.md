# Teslim kontrol listesi ve canlı test kayıtları

Denetim, 2026–2027 güz dönemi Proje II yönergesini, arşivdeki 18 resmî koşuyu ve 25 Aralık 2026 tarihli iki kısa Docker koşusunu kapsar. Kısa koşuların sonuçları deney ortalamalarına katılmadı.

| Yönerge | Durum | Kanıt |
| --- | --- | --- |
| §1–3. Gerçek kentsel ağda en az üç bağlantılı sinyalize kavşak | Doğrulandı | Gölcük D-130 ağında İskele Yolu `1625834504`, Belediye Önü `5553356464`, Donanma `donanma_joined`. OSM XML, netconvert girdileri, Donanma yaması, SUMO ağ dosyası ve atıf arşivde. [Alan ve ODbL atfı](STUDY_AREA.md) · [Dönüşüm](SUMO_NETWORK.md) |
| §3, §7. Normal ve iki talep artışı, her tohuma iki mod | Doğrulandı | `normal`, `main_road_surge`, `side_road_surge` × 42/123/456 × iki mod. 18 × 1.800 adım ve 9 eşleşmiş çift. Manifest, rota/tohum/ağ karmalarını ve ayrı koşu UUID’lerini bağlar. Talep sentetiktir. [Manifest](../experiments/evidence/wp22/manifest.json) · [Protokol](MATCHED_EXPERIMENTS.md) |
| §4–6. Ayrı üretici, akış analizi ve kontrol | Doğrulandı | Python/TraCI → `traffic.telemetry.raw` → Spark → `traffic.intersection.metrics` → karar ve TraCI. `traffic.control.events` ile uygulama takibi. ClickHouse pencere ve kontrol olaylarını alır. Servisler ve konu adları yapılandırılmıştır. Yeni bir ağ için kavşak, rota ve faz eşlemesi yeniden doğrulanmalıdır. [Mimari](ARCHITECTURE.md) · [Yapılandırma](../config/project.json) |
| §5. Kısa pencereler, eşik ve ardışık yüksek yoğunluk | Doğrulandı | Kuyruk, bekleme, hız ve doluluk metrikleri. Üç ardışık yüksek pencere, iki toparlanma penceresi, 30 simülasyon saniyesi öneri aralığı. Önceden tanımlanmış planlar ve ayrı karar katmanı. [Eşikler](CONGESTION.md) · [Karar motoru](DECISION_ENGINE.md) |
| §4–5. Programa güvenli geçiş | Doğrulandı | Doğal tüm-kırmızı → faz 0 sınırı ve TraCI geri okuması. 214 doğrulanmış uygulamanın faz izi dört saniye sarı ve üç saniye tüm-kırmızı kontrolünden geçti. [Geçiş ve olay sözleşmesi](ADAPTIVE_ACTUATION.md) · [Uygulama kanıtı](wp23/latency-events.csv) |
| §5–6. Grafana panosu | Doğrulandı | Her iki modda Grafana API ve tarayıcı kontrolü tamamlandı. [Plan geçmişi ve kontrol olayları](#canlı-doğrulama) |
| §4, §6, §9. Docker Compose | Canlı demo doğrulandı | Windows üzerinde servisler başlatıldı. Yeniden oluşturma öncesi ve sonrası trafik kayıtları karşılaştırıldı. [Kalıcılık kontrolü](#kalıcılık-kontrolü) · [Çalıştırma](../README.md) |
| §7–9. Trafik ve sistem ölçümleri, karşılaştırma ve rapor | Doğrulandı | 18 koşunun mutlak ölçümleri, üç tohumlu eşleştirme, işaretli farklar, yüzde paydaları, 214 uygulama gecikmesi ve beş şekil. Sabit mod gecikmesi tanımsız. Üç senaryoda kuyruk artışı ve yan yol artışında olumsuz bekleme/varış farkları raporda korunur. [Akademik rapor](wp23/report.md) · [Çevrimdışı HTML](wp23/report.html) |
| §6, §9–11. Ortak Git deposu ve ekip teslimi | Ekip işlemi | Aynı depoda her öğrencinin gerçek ve düzenli katkısı, tek proje ve ortak sunum gerekir. Kayıt, gönderim ve sunum saati ekipçe teyit edilir. [Ekibe teslim devri](#ekibe-teslim-devri) |

## Canlı doğrulama

25 Aralık 2026’da Windows PowerShell 5.1, Python 3.12.10, Docker Desktop (WSL 2, Linux x86-64), Docker Engine 29.10.1 ve Compose v5.8.1 kullanıldı. Test, mevcut yerel Docker birimleri ve bunlara ait ayarlarla yürütüldü. Ortam dosyası ve parolalar pakete eklenmedi.

### Çalışan sistemde iki koşu

`python -m scripts.demo verify` ile normal trafik senaryosu, tohum 42 ve 145 adım kullanıldı. Her koşuda üç kavşağın ölçümleri, planları ve kontrol geçmişi Grafana API’sinden sorgulandı.

| Koşu | Kimlik | Pencere | Uygulanan değişiklik |
| --- | --- | ---: | ---: |
| Sabit | `e96fd4da-83d8-475b-8f66-65a6be6731d5` | 42 | 0 |
| Adaptif | `477523bf-ff36-403c-b933-2c4529938e78` | 42 | 3 |

![Sabit koşu boyunca üç kavşak da fixed_normal planında kaldı.](live/fixed.webp)

![Adaptif koşuda İskele Yolu adaptive_medium, diğer iki kavşak adaptive_low planına geçti.](live/adaptive.webp)

Kontrol olaylarındaki “Önerildi”, “Yenilendi” ve “Reddedildi” satırlarında doğrulanmış uygulama zamanı bulunmaz. Uygulama sayısı, TraCI faz kaydı ve Grafana sorgusuyla doğrulanan değişiklikleri kapsar.

<details>
<summary>PowerShell çıktısından seçilen satırlar ve uyarılar</summary>

```text
Python 3.12.10
Docker Compose version v5.8.1
pj_obj_create: Cannot find proj.db
pj_obj_create: Cannot find proj.db
pj_obj_create: Cannot find proj.db
%4|1798184380.670|GETPID|rdkafka#producer-1| [thrd:main]: Failed to acquire idempotence PID from broker kafka:29092/1: Broker: Coordinator load in progress: retrying
Run ID: e96fd4da-83d8-475b-8f66-65a6be6731d5
Simulation time: 0 -> 145 s (145 steps)
Target signal programs: 1625834504=fixed_normal, 5553356464=fixed_normal, donanma_joined=fixed_normal
Status: step limit reached
SUMO kaydı doğrulandı. Uygulama sayısı 0. Grafana sorgulanıyor.
Grafana API doğrulandı. 3 kavşak, 42 pencere, 0 uygulama.
Docker Compose version v5.8.1
pj_obj_create: Cannot find proj.db
pj_obj_create: Cannot find proj.db
pj_obj_create: Cannot find proj.db
Run ID: 477523bf-ff36-403c-b933-2c4529938e78
SUMO: SUMO 1.26.0
Simulation time: 0 -> 145 s
Eligible metrics: 39
Target programs: 1625834504=adaptive_medium, 5553356464=adaptive_low, donanma_joined=adaptive_low
Status: step_limit_reached
SUMO kaydı doğrulandı. Uygulama sayısı 3. Grafana sorgulanıyor.
Grafana API doğrulandı. 3 kavşak, 42 pencere, 3 uygulama.
İki koşu da Grafana API kontrolünü geçti.
```

Her iki çalıştırmada da `proj.db` uyarısı görüldü. Sabit koşuda Kafka istemcisi yeniden deneme bildirdi. İki koşu da hedeflenen 145. adımda sonlandı ve API denetiminden geçti. Bu test, coğrafi koordinat dönüşümünü ayrıca doğrulamadı.

</details>

### Kalıcılık kontrolü

Önce Kafka bölüm sonları ve Spark dizinleri kaydedildi. Ardından aşağıdaki komutlarla `traffic-local` projesindeki yedi konteyner ve ağ kaldırılıp yeniden oluşturuldu. Docker birimleri korundu.

```powershell
python -m scripts.demo down
docker compose --env-file .local/compose.env -p traffic-local -f compose.yaml -f compose.stack.yaml up -d --wait --wait-timeout 180
```

[Önceki Kafka değerleri](live/kafka-before.webp) · [Önceki Spark dizinleri](live/spark-before.webp) · [Konteynerlerin kaldırılması](live/down.webp)

![Yeniden oluşturulan servislerin durumu, Kafka bölüm sonları ve Spark dizinleri](live/up.webp)

| Kontrol | Önce | Yeniden oluşturma sonrası |
| --- | --- | --- |
| Kafka `traffic.telemetry.raw` bölümleri 0, 1, 2 | 952 / 1279 / 1300 | 952 / 1279 / 1300 |
| Kafka `traffic.intersection.metrics` bölümleri 0, 1, 2 | 84 / 42 / 126 | 84 / 42 / 126 |
| Kafka `traffic.control.events` bölümü 0 | 114 | 114 |
| Spark `/checkpoints` | Altı dizin, iki demo kimliği mevcut | Aynı altı dizin |
| Grafana üzerinden ClickHouse | İki koşu, üçer kavşak | Aynı kimlikler ve son planlar, son pencere 140 sn |

Kafka değerleri bölüm sonu konumlarıdır. Dahili `__consumer_offsets` konusunun 3. bölümünde değer 394’ten 395’e çıktı. Trafik konularının değerleri değişmedi. Tüm Kafka mesajlarının içeriği, harici istemciden test mesajını tekrar okuma, Spark’ın kesildiği noktadan devam etmesi ve Grafana kullanıcı ayarlarının bağımsız kalıcılığı bu kontrolde sınanmadı. Pano tanımı başlangıçta dosyadan yüklenir.

[Önceki sabit koşu](live/fixed-after.webp) ve [önceki adaptif koşu](live/adaptive-after.webp) yeni bir simülasyon çalıştırılmadan Grafana’da tekrar açıldı. İki koşunun ölçümleri de ClickHouse üzerinden okunabildi.

## Arşiv ve yapılandırma denetimi

- Arşivdeki 18 koşudan 19.440 kavşak gözlemi okundu. Grafana zaman makrolarının yerine deney aralığı konularak pano SQL sorguları gömülü ClickHouse üzerinde çalıştırıldı (chDB 4.6.0, motor 26.12.1.1). Dokuz sabit koşuda başlangıç planı korundu. Adaptif geçmişte 214 geçişin tamamı doğrulanmış olaylarla sayı bakımından eşleşti. Bu test Docker imajındaki ClickHouse ve Grafana eklentisinin birlikte çalıştığını kanıtlamaz.
- Her iki profil Compose v2.40.3 ile ayrıştırıldı. Koşu kimliğinin Spark ile eşleştiği ve çıktı dizininin bind mount olarak bağlandığı kontrol edildi. Canlı sınama için [README](../README.md) içindeki `scripts.demo verify` komutunu kullanın. Tarayıcıdaki görünümü ayrıca kontrol edin.
- Deney dosyaları ve WP23 raporu arşivdeki özgün sonuçları korur. Yeni SQL sorgularının denetimi geçmiş deneylerin tekrar çalıştırılması anlamına gelmez.

## Önceki revizyon denetimi

Linux üzerinde 96 proje testi ve dört Kafka yönetim testi geçti. 35 adımlık SUMO denemesinde üç kavşaktan 105 ölçüm alındı. Docker komutu bu ortamda bulunmadığı için canlı Compose denemesi başlatılamadı.

- Düzeltilmiş WP21 sürümündeki hız ve gecikme denetimi, faz kontrolü, `CLICKHOUSE_DB` ayarı, Windows kontrol betiği ve Grafana’nın sabit koşu sınaması korundu. İlk beş koşunun protokolü ve ilgili manifest kayıtları tam matrisle örtüşür. İlave 13 deney özgün WP23 paketinden gelir.
- Özgün deneylerin zamanları, ölçümleri ve SHA-256 değerleri korunur. Standart Python ile açılan kopya özgün WP22 deney diziniyle karşılaştırılır. [Arşiv doğrulaması](MATCHED_EXPERIMENTS.md)
- Çevrimdışı denetim 18 koşu, 9 çift ve 214 plan değişimini kapsar. Girdi ve çıktı karmaları, sinyal durumları, geçiş zamanları ve uygulama olayları denetlenir. Raporun beş CSV dosyası, analiz JSON’u ve beş şekli kaynak sürümle aynıdır. Türkçe metin ve kaynakça güncellendi.
- Yeni `scripts.demo` komutunun yerel denetimleri WP21’in kayıtlı sabit ve adaptif örnekleriyle sınandı. Gerçek Docker başlangıcı, konteyner ağ ve volume testleri, Windows PowerShell ve Grafana eklentisi ile tarayıcı kontrolü için çalışan bir Docker ortamı gerekir. [Hızlı kontrol](../README.md)
- Testleri yeniden çalıştırmak için Python 3.12 sanal ortamında, Java 21 kurulu Linux üzerinde aşağıdaki komutları kullanın.

```bash
python -m pip install -r services/producer/requirements.txt -r infrastructure/kafka/requirements.txt -r services/streaming/requirements.txt eclipse-sumo==1.26.0
SPARK_LOCAL_IP=127.0.0.1 python -m unittest discover -s tests
python -m unittest infrastructure.kafka.test_admin
```

## Önceki sürümün doğrulama kayıtları

- `SPARK_LOCAL_IP=127.0.0.1 python -m unittest discover -s tests` ile 84 proje testi, `python -m unittest infrastructure.kafka.test_admin` ile dört Kafka yönetim testi geçti.
- `python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 35` Linux’ta 35 adım ve üç kavşakta 105 kavşak kaydı üretti. Üç program `fixed_normal` kaldı. Bu demo 18 resmî koşuya eklenmedi.
- `python -m experiments.verify_matrix experiments/evidence/wp22` 18/18 koşu ve 9/9 eşleşme döndürdü. 13 WP23 çıktı dosyası temiz kopyada `python -m experiments.build_report` ile bayt düzeyinde yeniden üretildi. Bu kayıt revizyon öncesindeki paket içindir.
- Compose v2.40.3 `config --quiet` ve `config --format json` kontrolleri geçti. README’deki iki Bash bloğu `bash -n` ile ayrıştırıldı. PowerShell blokları komut/parametre açısından incelendi. PowerShell ve Docker daemon bu bilgisayarda yoktu. Grafana eklentisinin eski Unix soketi engeli tekrar denenmedi.
- `python -m infrastructure.compose.local_env init` yerel sırları üretir. `new-run` sadece UUID’yi yeniler. Git ayarları yalnız kanıta dahil WP22 loglarının eklenmesine izin verir ve manifestin bağladığı dosyalarda satır sonu dönüşümünü kapatır. `.local` altında üretilen sır ve servis verisi arşive alınmaz.

## Ek kontroller

Aşağıdaki isteğe bağlı protokol ayrı bir proje adıyla Kafka bağlantılarını ve tekil bir test mesajını sınar. Yukarıdaki kısa Windows koşularının kapsamı dışında kalır.

README’deki Compose komutlarını desteklenen ve boş portları olan makinede önce izole bir proje adına uyarla. Örneğin `-p traffic-wp24-audit` kullan, `.local/audit.env` dosyasını `python -m infrastructure.compose.local_env init --file .local/audit.env` ile üret ve `KAFKA_HOST_PORT=19092`, `GRAFANA_HOST_PORT=13000`, `TRAFFIC_RUNS_DIR=./.local/audit-runs` ayarla. `dc` işlevinde bu dosyayı kullan. PowerShell karşılığı [README](../README.md) içindedir.

```bash
mkdir -p .local/audit-runs
dc config --quiet
dc up -d --build --wait --wait-timeout 180
dc ps -a
dc run --rm kafka-init python -m infrastructure.kafka.smoke_test --internal
python -m pip install -r infrastructure/kafka/requirements.txt
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --keep-probe
```

Son komuttaki UUID’yi `probe_id` kabuk değişkenine ata. Aynı izole proje adıyla Kafka yeniden başladıktan ve konteyner yeniden oluşturulduktan sonra kalıcılığı sınamak için:

```bash
dc restart kafka
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --verify-probe "$probe_id"
dc down
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --verify-probe "$probe_id"
```

Sonra tüm yığını yeniden başlatıp yeni UUID ile adaptif demoyu çalıştır.

```bash
python -m infrastructure.compose.local_env new-run --file .local/audit.env
dc up -d --build --wait --wait-timeout 180
dc --profile adaptive run --build --rm adaptive
```

`control.jsonl` içindeki `applied` kaydını kontrol et. `run_id` değişkenine koşu UUID’sini, `from_utc` ve `to_utc` değişkenlerine pencere ve uygulamayı kapsayan ISO 8601 UTC aralığını ata. Grafana yönetici parolasını `GF_SECURITY_ADMIN_PASSWORD` olarak yalnız yerel süreç ortamına ver.

```bash
python -m infrastructure.grafana.smoke --url http://127.0.0.1:13000 \
  --run-id "$run_id" --from "$from_utc" --to "$to_utc" \
  --intersection 1625834504 --intersection 5553356464 --intersection donanma_joined
```

Grafana tarayıcısında aynı koşuyu ve zamanı seç. Üç kavşağın ölçüm ve plan durumunu, kuyruk/bekleme panellerini ve bir `applied` olayını gör. Aynı proje adı ve UUID ile `dc down` ardından `dc up -d --wait --wait-timeout 180` yapıp önceki ClickHouse satırlarını ve panoyu tekrar kontrol et. Güvenli kapatma için `dc down` kullan ve `-v` ekleme. [Bağımlılıklar ve açık çalışma testleri](COMPOSE_STACK.md)

## Ekibe teslim devri

1. Her iki öğrenci, kendi gerçek çalışmalarını tek ortak depoda düzenli commit’lerle göstermeli. Öğrenci adı ve numarası depo dosyalarına eklenmemeli. Sunum da tek ortak proje üzerinden yapılmalı.
2. Sunumda [çevrimdışı rapor](wp23/report.html) ve WP22 kanıtı hazır olsun. Canlı demo için README’deki adaptif profili ve Grafana panosunu kullan.
3. Ekip kaydını, dersin gönderim kanalını ve duyurulan sunum saatini teyit et. Yönergede son teslim 25 Aralık 2026 saat 17.00, sunum aralığı 28 Aralık 2026–8 Ocak 2027 olarak belirtiliyor. Ders sistemine gruptan bir kişi yalnızca kaynak kodlarını ve GitHub bağlantısını içeren iki ayrı TXT dosyasını yükler. Akademik rapor proje deposunda bulunur.
