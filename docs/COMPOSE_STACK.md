# Entegre Docker Compose çalıştırması

**25 Aralık 2026 güncellemesi.** Sabit ve adaptif Docker Compose koşuları Grafana API kontrolünü geçti. İki koşu tarayıcıda incelendi ve konteynerler yeniden oluşturulduktan sonra tekrar görüntülendi. [Canlı test kayıtları ve sınırlar](FINAL_AUDIT.md#canlı-doğrulama)

Aşağıdaki önceki aşamalara ait test durumları, ilgili çalıştırmanın yapıldığı ortamı yansıtır.

WP20, Kafka-only `compose.yaml` dosyasını `compose.stack.yaml` ile genişletir. İlk dosya tek başına WP09 iş akışına hizmet eder. Entegre model Linux amd64 konteynerleri, Docker Engine ve Compose v2 destekli bir ortam hedefler. Statik doğrulama resmî Compose v2.40.3 ile yapıldı. Docker Desktop’ta Linux konteyner modu gerekir. ARM ana makinelerde amd64 emülasyonu ve Linux wheel’leri çalıştırmaya elverişli bir kurulum gerekir. [Compose başlangıç ve bağımlılık koşulları](https://docs.docker.com/compose/how-tos/startup-order/)

| Servis | Çalıştırma ve hazır olma koşulu |
| --- | --- |
| `kafka` | Apache Kafka 4.1.2 KRaft. Sağlık denetimi dahili listener’dan broker API sürümlerini okur. |
| `kafka-init` | Sağlıklı brokerda üç proje konusunu kuran ve ayarlarını doğrulayan tek seferlik WP09 komutu. |
| `clickhouse` | ClickHouse 25.8.33.6, özel ağda HTTP 8123 ve native 9000. Sağlık denetimi `/ping` kullanır. |
| `clickhouse-init` ve `ingest` | Başarılı şema/konu başlangıcından sonra WP16, iç Kafka listener’ından okur. Commit edilmiş ofsetlerden devam eder. |
| `spark` | PySpark 4.0.1, Scala 2.13 Kafka bağlayıcısı ve JRE 21.0.9. Konular hazır olunca seçili koşunun sorgusunu başlatır. Sağlık işaretini sorgu başladıktan sonra yazar. |
| `grafana` | Grafana OSS 13.4.0, sabitlenmiş resmî 4.25.0 eklentisi, WP17 veri kaynağı ve WP18 panosu. `/api/health` servis durumunu gösterir. Veri kaynağı ayrı sınanır. |
| `baseline`, `adaptive` | Python 3.12.12, SUMO ve TraCI 1.26.0 ile sonlu koşu. Her ikisi Spark’ın hazırlığını bekler. Adaptif komut SUMO’ya sahip tek TraCI işlemini yönetir. |

Spark’ın dört Kafka JAR’ı imaj derlemesinde sabit sürüm ve SHA-256 kontrolüyle indiriliyor. Grafana eklentisi ilk açılışta resmî katalogdan belirli sürümle kuruluyor. Derleme sırasında imaj kayıt defteri, PyPI, Debian paket deposu ve Maven Central erişimi gerekir. Grafana ilk açılış için eklenti kataloğuna erişir. [Grafana eklenti başlangıcı](https://grafana.com/docs/grafana/latest/setup-grafana/configure-grafana/#preinstall_sync)

## İlk yerel başlangıç

Proje kökünde yerel ortamı bir kez oluştur. Başlatıcı yalnız koşu UUID’sini yazdırır.

```bash
python -m infrastructure.compose.local_env init
mkdir -p .local/compose-runs
```

Bu dosyada ayrıca `TRAFFIC_SCENARIO`, `TRAFFIC_SEED`, `TRAFFIC_MAX_STEPS`, `TRAFFIC_SAMPLE_SECONDS`, `TRAFFIC_STEP_DELAY` ve `TRAFFIC_LATENESS_SECONDS` seçilebilir. Varsayılan koşu normal senaryo, seed 42, 145 adım ve beş saniyede bir örnektir. Varsayılan Spark lateness beş simülasyon saniyesi, her iki koşunun adım aralığı duvar saatinde 0,45 saniyedir. Bağımsız WP10 ve WP15 komutları varsayılan olarak bekleme eklemeden ilerler.

```bash
dc() {
  docker compose --env-file .local/compose.env -p traffic-local \
    -f compose.yaml -f compose.stack.yaml "$@"
}
dc up -d --build --wait --wait-timeout 180
```

Bu komut broker, başlangıç işleri, Spark, ClickHouse, aktarım ve Grafana’yı başlatır. Sonlu SUMO koşusunu hazır yığına açıkça teslim et:

```bash
dc run --build --rm adaptive
# Alternatif bir yeni koşu için aynı UUID ile tekrar kullanmadan:
dc run --build --rm baseline
```

Bir UUID için bu iki komuttan birini seç. Ayrı koşu komutu, bir `up` veya servis yeniden başlatmasının simülasyonu kendiliğinden tekrar üretmesini önler. Bir sonraki koşuda `python -m infrastructure.compose.local_env new-run` ile yalnız koşu UUID’sini yenile ve `dc up -d --build --wait --wait-timeout 180` çağrısını tekrarla. Spark yeni UUID için ayrı checkpoint kullanır. Aynı UUID ile Spark yeniden başlatıldığında aynı checkpoint’ten devam eder. Koşu artefakt dizini var ise SUMO işi yeniden başlatmayı reddeder.

`.local/compose-runs/<UUID>/` altında sabit koşu ham JSONL, adaptif koşu kontrol ve faz izleri üretir. `TRAFFIC_RUNS_DIR` bind mount yolu gerekirse değiştirilebilir. Yerel dosyalar imaj bağlamına ve Git’e girmez. Ortam dosyası sır içerir. Docker yönetici erişimi olan kullanıcılar konteyner ortamını görebileceğinden `config --quiet` veya `config --services` kullan. Dosyayı paylaşma. ClickHouse yazım hesabı `traffic_ingest`, Grafana okuyucusu `grafana_reader` ve Grafana oturum hesabı ayrıdır. Okuyucu WP17’nin salt okunur izinlerini üç görünüme ve ilgili temel tablolara uygular. Ingestion’ın yerel WP16 yapılandırması ayrı kalır.

Grafana hostta `127.0.0.1:3000` adresine açılır (`GRAFANA_HOST_PORT` değiştirilebilir). ClickHouse, Spark ve TraCI hosta port açmaz. Kafka host istemcileri `localhost:9092`, konteynerler `kafka:29092` kullanır. İlgili portlar `KAFKA_HOST_PORT` ve `KAFKA_INTERNAL_PORT` ile taşınabilir. `kafka_data`, `clickhouse_data`, `spark_checkpoints` ve `grafana_data` Compose proje adıyla ayrılır ve disk üzerinde kalır. `dc down` konteynerleri ve ağını durdurup kaldırır. Verileri korumak için `-v` kullanma. [Compose ağları](https://docs.docker.com/compose/how-tos/networking/) · [Grafana panosu](GRAFANA_DASHBOARD.md)

## Desteklenen makinede çalışma zamanı kontrolü

İzole bir proje ve boş host portları seç. Aynı `dc` işlevini farklı bir `-p` adıyla tanımla, yerel ortam dosyasındaki Kafka/Grafana host portlarını ayarla, yeni koşu UUID’si ve ayrı `TRAFFIC_RUNS_DIR` kullan. Örnekte Kafka host portu 19092’dir. Compose ağındaki şu komutlar iç listener’ı kullanır:

```bash
dc config --quiet
dc up -d --build --wait --wait-timeout 180
dc ps -a
dc run --rm kafka-init python -m infrastructure.kafka.smoke_test --internal
```

Host Python ortamında `infrastructure/kafka/requirements.txt` kurulu olmalıdır. Host listener’da mesajı yayımla ve komutun yazdırdığı probe UUID’sini kaydet:

```bash
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --keep-probe
dc restart kafka
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --verify-probe "$probe_id"
dc down
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --verify-probe "$probe_id"
```

Son komut aynı named volume ile konteyner yeniden oluşturulduğunda saklanan mesajı sınar. `probe_id` değerini ilk host komutunun yazdırdığı UUID’ye ayarla. ClickHouse ve Grafana yapılandırma verisi için de aynı proje adında `dc down` ve `dc up -d --wait` sonrasında önceki koşu kayıtlarını ve provision edilmiş panoyu tekrar kontrol et.

Grafana ve aktarım için yığını tekrar başlatıp **adaptif** bir koşu çalıştır. Kafka ve süre ayarları nedeniyle ilk koşuda uygulama olayı bulunmazsa veri kaynağı sağlık kontrolü ile uygulama kaydının gerçekten oluşup oluşmadığını ayrı incele. Kaydedilen aralıkta uygulanmış olay varsa aşağıdaki komut her iki sorguyu sınar. Yönetici parolasını `GF_SECURITY_ADMIN_PASSWORD` olarak ortamdan güvenli biçimde ver.

```bash
python -m infrastructure.grafana.smoke --url "http://127.0.0.1:$grafana_port" \
  --run-id "$run_id" --from "$from_utc" --to "$to_utc" \
  --intersection 1625834504 --intersection 5553356464 --intersection donanma_joined
```

Aynı UUID ve UTC aralığıyla Grafana’da `golcuk-d130-traffic` panosunu aç. Grafana beklenen ölçüm ve uygulama satırlarını döndürdüğünde kaynak bağlantısı doğrulanmış olur. [WP09 ayrıntılı Kafka kontrolleri](KAFKA.md) · [WP17 sağlık ve sorgu kontrolü](GRAFANA_DATASOURCE.md)

## WP20 doğrulama durumu

- `command -v docker` ve `command -v docker-compose` çalıştırılabilir dosya bulmadı. `/var/run/docker.sock` yoktu ve alternatif `DOCKER_HOST` tanımlı değildi. Resmî Compose v2.40.3 bağımsız ikilisiyle `config --quiet` ve `config --format json` çalıştırıldı. Kafka-only model, entegre model, iki koşu profili ve değiştirilen portlar doğrulandı.
- Sabitlenmiş beş kayıt defteri imajının Linux amd64 manifesti erişilebilirdi. Dört Maven bağlayıcı JAR’ı SHA-256 kontrolünü geçti. Bunlar Docker imaj derleme veya başlatma testi sayılmaz.
- Ayrı Kafka 4.1.2, Spark 4.0.1, SUMO 1.26.0 ve ClickHouse 25.8.33.6 süreçleriyle yeni giriş parametreleri çalıştırıldı. PySpark çözümlenen JAR’larla başladı ve hazır işaretini yazdı. Sabit zamanlı SUMO koşusu verilen UUID ile 35 adımda 102 ham kayıt yayımladı. Spark’ın üç kavşak için ürettiği dokuz pencere aynı UUID ile salt okunur ClickHouse hesabından sorgulandı. Üç kavşak `fixed_normal` kaldı.
- İki hedefli komut testi, 72 proje testi ve dört Kafka yönetim testi geçti. Bu koşuda konteyner build/startup, host ve Compose ağı listener sınamaları, Docker named-volume kalıcılığı ve Grafana eklentisinin veri kaynağı sağlık/sorgu testi yürütülemedi. WP17’deki Unix soketi engeli için Grafana eklentisi tekrar çalıştırılmadı. Yukarıdaki yerel komutlar bu kontroller için bırakıldı.

## WP20 revizyonu ve Windows doğrulaması

ClickHouse sunucusu başlangıç veritabanını imajın desteklediği `CLICKHOUSE_DB` ile alır. Python istemcileri `CLICKHOUSE_DATABASE` kullanmaya devam eder. Yazıcı ve Grafana okuyucusu ayrı kalır. [ClickHouse Docker başlangıç değişkenleri](https://clickhouse.com/docs/get-started/setup/self-managed/docker)

Windows’ta Docker Desktop’ı Linux konteyner modunda aç. PowerShell 7 ve Python 3.12 ile, proje kökünden çalıştır. 19092 ve 13000 portları boş olmalı. Gerekirse `-KafkaPort` ve `-GrafanaPort` değerlerini değiştir.

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r infrastructure/kafka/requirements.txt
.\scripts\validate_compose.ps1 -Python .\.venv\Scripts\python.exe
```

Betik yeni Compose proje adı üretir. Önkoşulları, yapılandırmayı, imaj derlemesini, iki Kafka listener’ını ve mesajın restart ile konteyner yeniden oluşturma sonrasında kalmasını sınar. Sabit SUMO koşusundan sonra üç kavşağın kapanmış pencerelerini doğrudan ClickHouse’tan sorgular. Grafana API’sinde pencere satırları ve sıfır uygulama olayı bekler. Tarayıcı satırı elle doğrulanır. Adaptif demo ve uygulanmış olay sorgusu için önceki bölümü kullan.

`.local/traffic-wp20-*/results.json` başarılı, başarısız ve çalıştırılmayan adımları gösterir. `commands.log` ve `runs` aynı dizindedir. `compose.env` yerel parolaları içerir. Tanı dosyalarını paylaşmadan önce incele. Betik yalnız kendi yığınını kapatır ve named volume’larını saklar.

Revizyonun yürütüldüğü bulut bilgisayarda Docker CLI/daemon ve PowerShell bulunmadı. Resmî Compose ayrıştırıcısıyla model sınanabilir. PowerShell ve konteyner işlemleri desteklenen makinede yürütülmelidir. WP19’un gerçek bağımsız Kafka, Spark ve ClickHouse kanıtı arşivde korunur. [WP19 kanıtı](PIPELINE_MEASUREMENT.md#wp19-revizyon-denetimi)


Revizyon testinde Compose v2.40.3 ile Kafka-only ve birleşik modeller, iki profil, ortak UUID, port değişiklikleri ve dört volume doğrulandı. Dört Spark bağlayıcı karması eşleşti. 77 proje testi ve dört Kafka yönetim testi geçti. Bağımsız Kafka, Spark, SUMO ve ClickHouse süreçleriyle 35 adımlık sabit koşu 102 ham olay üretti. Spark hazır işareti gözlendi. Aynı UUID için üç kavşakta dokuz pencere salt okunur ClickHouse hesabıyla okundu. Bu sonuç bağımsız servis doğrulamasıdır.
