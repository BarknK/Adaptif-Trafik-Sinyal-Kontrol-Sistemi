# Gölcük D-130 adaptif trafik sinyal kontrolü

Kocaeli’nin Gölcük ilçesindeki D-130 kent geçişinde İskele Yolu (`1625834504`), Belediye Önü (`5553356464`) ve Donanma (`donanma_joined`) SUMO ile modellenir. Python/TraCI telemetrisi Kafka’ya, Spark pencere metrikleri ayrı karar katmanına ve ClickHouse’a gider. Adaptif denetleyici, önceden belirlenmiş programı güvenli faz sınırında TraCI üzerinden uygular. Grafana kavşak ölçümlerini ve doğrulanmış uygulamaları gösteren bir pano içerir.

[Akademik rapor](docs/wp23/report.md) · [Çevrimdışı HTML raporu](docs/wp23/report.html) · [Teslim kontrol listesi](docs/FINAL_AUDIT.md) · [Deney manifesti](experiments/evidence/wp22/manifest.json)

**Deney sonuçları.** Bağımsız SUMO, Kafka, Spark ve ClickHouse süreçleriyle üç senaryo, üç tohum ve iki kontrol modu için 18 tam koşu yürütüldü. Arşivdeki dokuz eşleşme doğrulandı.

**25 Aralık 2026 tarihli canlı kontrol.** Windows ve Docker Desktop üzerinde `python -m scripts.demo verify` ile 145 adımlık iki koşu tamamlandı. Grafana API’si her koşuda üç kavşak ve 42 pencere döndürdü. Sabit koşuda planlar korundu, adaptif koşuda üç değişiklik uygulandı. Her iki koşu tarayıcıda incelendi. Konteynerler yeniden oluşturulduktan sonra aynı iki koşunun ölçümleri tekrar görüntülendi. [Ekran görüntüleri ve kontrol kapsamı](docs/FINAL_AUDIT.md#canlı-doğrulama)

## Windows’ta hızlı kontrol

ZIP’i kısa bir dizine çıkarın. Örneğin `C:\Trafik` altında `compose.yaml` ve `README.md` dosyalarının birlikte bulunduğu klasörü açın. **File Explorer** adres çubuğuna `powershell` yazıp **Enter** tuşuna basın.

Aşağıdaki komutlar için `python --version` çıktısı `Python 3.12.x` olmalıdır. Birden fazla sürüm kuruluysa ve Windows Python başlatıcısı varsa `python` yerine `py -3.12` kullanabilirsiniz.

### Arşiv kontrolü

Bu işlem yalnızca Python 3.12 kullanır. Komut 18 kayıtlı koşunun dosyalarını doğrular ve dokuz eşleştirmeyi yeniden hesaplar. [Kayıpsız saklama ve ham dosyaları açma](docs/MATCHED_EXPERIMENTS.md)

```powershell
python -m experiments.verify_matrix experiments/evidence/wp22
```

Sonuçta `verified_pairs` değeri 9, `pending_cases` listesi boş olmalıdır. Raporu okumak için `docs/wp23/report.html` dosyasını tarayıcıda açın.

### Canlı demo

Docker Desktop’ı **Linux containers** modunda başlatın. İlk derlemede internet gerekir. Proje kökünde tek komutla sabit ve adaptif koşuları sırayla çalıştırın.

```powershell
python -m scripts.demo verify
```

Linux üzerinde `python3.12 -m scripts.demo verify` kullanın. Daha önce aynı Docker projesini kullandıysanız mevcut `.local/compose.env` dosyanızı koruyun. Kalıcı Grafana verisi ilk kurulumdaki yönetici parolasını kullanır. Bu dosyayı Git’e eklemeyin.

- Komut iki koşuya ayrı UUID verir. Önce sabit koşuyu ve pano sorgularını doğrular, ardından adaptif koşuya geçer. Başarılı olan her koşu için `.local/compose-runs/<UUID>/verified.json` oluşturur. Tek bir mod için `verify` yerine `baseline` veya `adaptive` kullanabilirsiniz.
- Varsayılan 145 adımlık demoda her koşu için 87 TraCI kavşak gözlemi ve 42 kapanmış Spark penceresi beklenir. Sabit koşu sıfır, adaptif koşu en az bir doğrulanmış plan değişikliği gerektirir. Grafana API kontrolü gözlem sayısını, ilk planı, son etkin planı ve zaman çizelgesindeki geçiş sayısını denetler. API kontrolü tarayıcı görünümünü kapsamaz.
- [Grafana panosunda](http://127.0.0.1:3000/d/golcuk-d130-traffic) kullanıcı adı `admin`, parola `.local/compose.env` içindeki `GF_SECURITY_ADMIN_PASSWORD` değeridir. Bu dosyayı paylaşmayın. **Last 15 minutes** veya koşuyu kapsayan daha geniş bir aralık seçin. **Koşu** alanında ekrana yazılan UUID’yi, **Kavşak** alanında **All** seçin. Üç kavşağın kuyruğunu, bekleme sürelerini, etkin planlarını ve adaptif geçişleri kontrol edin.
- Demo başarısız olursa yeni koşudan önce **Docker Desktop → Containers → traffic-local** altında `spark`, `ingest` ve `grafana` günlüklerini inceleyin. `.local/compose-runs/<UUID>` dizininde simülasyon çıktıları kalır.
- İlk kurulumda `config/demo.json` normal senaryo, seed 42 ve 145 adım seçer. Daha sonra `.local/compose.env` içindeki değerler kullanılır. Kavşak listesi, Kafka konu adları, başlangıç planı ve pencere genişliği `config/project.json` üzerinden okunur. Demo pano dosyasını bu eşlemeden üretir. Elle Compose çalıştırırken eşlemeyi değiştirdiyseniz önce `python -m infrastructure.grafana.render` çalıştırın. Aynı anda tek demo çalıştırın. Özel parametreler için aşağıdaki elle çalıştırma adımlarını kullanın. Linux’ta aynı komutlar `python3.12` ile başlar.

İşiniz bittiğinde bu komutla servisleri kapatın. Verilerin tutulduğu Docker volume’ları korunur.

```powershell
python -m scripts.demo down
```

## Gereksinimler

- Entegre demo için Docker Engine, Compose v2 veya üzeri, Python 3.12 ve Linux amd64 konteyner desteği gerekir. Windows’ta Docker Desktop’ı Linux konteyner modunda kullan. ARM ana makineler amd64 emülasyonu gerektirebilir. Windows PowerShell 5.1, Python 3.12.10 ve Docker Compose v5.8.1 ile hızlı demo doğrulandı.
- İmaj derlemesi sırasında imaj kayıt defteri, Debian, PyPI ve Maven Central erişimi gerekir. Grafana ilk açılışta sürümü sabitlenmiş ClickHouse eklentisini katalogdan alır. Konteynerler kendi SUMO ve Java bağımlılıklarını sağlar.
- Yerel demo ve arşiv doğrulama için Python 3.12 gerekir. Windows’ta SUMO kurulumu için x86-64 Python kullan. [SUMO 1.26.0 platform paketleri](https://pypi.org/project/eclipse-sumo/1.26.0/#files) Rapor yeniden üretimi ayrıca `dot` (Graphviz) ve `pandoc` kullanır. [Sabitlenmiş bileşenler](docs/COMPOSE_STACK.md)

## Docker Compose komutlarını elle çalıştırma

Bu bölüm hızlı demoya alternatiftir. Ortam dosyası zaten varsa ilk `init` yerine `new-run` kullanın. Komutları proje kökünde çalıştır ve bir sonraki adıma önceki komut başarıyla bittikten sonra geç. Ortam dosyası ilk çağrıda rastgele UUID, üç ayrı parola ve Grafana şifreleme anahtarıyla oluşturulur. Bir sonraki koşu için `new-run` yalnız UUID’yi değiştirir. Aynı Grafana volume’u kullanılırken anahtar ve parolalar korunur. Ortam dosyası `.local/compose.env` altında kalmalı. Windows’ta kullanıcıya özel bir dizin seç. Dosyayı, ayrıntılı Compose çıktısını ve sır içeren teşhis çıktılarını paylaşma. `config --quiet` değerleri ekrana yazmadan modeli doğrular.

### Unix kabuğu

```bash
python3.12 -m infrastructure.compose.local_env init
mkdir -p .local/compose-runs
dc() {
  docker compose --env-file .local/compose.env -p traffic-local \
    -f compose.yaml -f compose.stack.yaml "$@"
}
dc config --quiet
dc up -d --build --wait --wait-timeout 180
dc --profile baseline run --build --rm baseline

python3.12 -m infrastructure.compose.local_env new-run
dc up -d --build --wait --wait-timeout 180
dc --profile adaptive run --build --rm adaptive
```

### Windows PowerShell

```powershell
python -m infrastructure.compose.local_env init
New-Item -ItemType Directory -Force .local/compose-runs | Out-Null
function Invoke-TrafficCompose {
    docker compose --env-file .local/compose.env -p traffic-local -f compose.yaml -f compose.stack.yaml @args
}
Invoke-TrafficCompose config --quiet
Invoke-TrafficCompose up -d --build --wait --wait-timeout 180
Invoke-TrafficCompose --profile baseline run --build --rm baseline

python -m infrastructure.compose.local_env new-run
Invoke-TrafficCompose up -d --build --wait --wait-timeout 180
Invoke-TrafficCompose --profile adaptive run --build --rm adaptive
```

`up` Kafka, başlangıç işleri, Spark, ClickHouse, aktarım ve Grafana’yı başlatır. `run` seçilen sonlu SUMO görevini hazır yığına gönderir. Komutların yazdırdığı UUID’leri sakla. Her UUID bir koşu ve bir Spark checkpoint içindir. Varsayılan demo normal senaryo, seed 42, 145 simülasyon adımı, beş saniyelik örnekleme ve her adımda 0,45 saniye duvar saati beklemesi kullanır. Bu kısa demo resmî deney matrisinden ayrı tutulur.

Ayar dosyasında gereken değerleri düzenle. Kabuktaki aynı adlı değişkenler dosya değerinin önüne geçebilir. Yol değerlerinde Docker Desktop’ın erişebildiği bir dizin kullan. Diğer yerel servis ayarları [ortam şablonunda](.env.example) açıklanır.

```dotenv
TRAFFIC_SCENARIO=normal
TRAFFIC_SEED=42
TRAFFIC_MAX_STEPS=145
TRAFFIC_SAMPLE_SECONDS=5
TRAFFIC_STEP_DELAY=0.45
TRAFFIC_LATENESS_SECONDS=5
TRAFFIC_RUNS_DIR=./.local/compose-runs
KAFKA_HOST_PORT=9092
KAFKA_INTERNAL_PORT=29092
KAFKA_CONTROLLER_PORT=29093
GRAFANA_HOST_PORT=3000
```

| Bağlantı | Varsayılan |
| --- | --- |
| Kafka host istemcileri | `localhost:9092` |
| Kafka Compose istemcileri | `kafka:29092` |
| ClickHouse Compose ağı | `http://clickhouse:8123`, native `clickhouse:9000` |
| Grafana tarayıcı | [127.0.0.1:3000](http://127.0.0.1:3000) |
| Grafana pano | [Gölcük D-130 trafik panosu](http://127.0.0.1:3000/d/golcuk-d130-traffic) |

Grafana’da kullanıcı adı `admin`. İlk kurulum parolası `.local/compose.env` içindeki `GF_SECURITY_ADMIN_PASSWORD` değeridir. ClickHouse yazıcı hesabı `traffic_ingest`, pano hesabı `grafana_reader` olarak ayrıdır. Panoda koşu UUID’sini, kavşakları ve koşuyu kapsayan zaman aralığını seç. Sabit iş `.local/compose-runs/<UUID>/raw.jsonl`, adaptif iş `control.jsonl` ve `phases.jsonl` üretir. Adaptif logda program değişikliği için `status=applied` kaydını ara. [Pano filtreleri ve durum etiketleri](docs/GRAFANA_DASHBOARD.md)

### Kontrol ve güvenli kapatma

Unix’te `dc ps -a` ve `dc logs --tail 100 kafka spark ingest grafana` komutlarını çalıştır. PowerShell’de aynı alt komutları `Invoke-TrafficCompose` ile kullan. Port çakışmasında ayar dosyasındaki host portunu değiştir. Kafka iç adresi, host adresi ve Spark hazır işareti ayrı denetlenir. Başlangıç işi bir hata verirse ilgili servisin logunu ve imaj/katalog erişimini kontrol et. Panoda veri yoksa önce UUID/time filtresini ve aktarım logunu, sonra veri kaynağının sağlığını incele.

Unix’te `dc down`, PowerShell’de `Invoke-TrafficCompose down` konteynerleri ve ağı kaldırır. `kafka_data`, `clickhouse_data`, `spark_checkpoints` ve `grafana_data` volume’ları proje adıyla ayrılır ve korunur. Kapatırken `-v` ekleme. [Ek ağ ve kalıcılık kontrolleri](docs/FINAL_AUDIT.md#ek-kontroller)

## Docker olmadan yerel SUMO demosu ve rapor üretimi

Unix kabuğu:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r services/producer/requirements.txt eclipse-sumo==1.26.0
.venv/bin/python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 35
.venv/bin/python -m experiments.verify_matrix experiments/evidence/wp22
.venv/bin/python -m pip install -r experiments/wp23-requirements.txt
.venv/bin/python -m experiments.build_report --output .local/wp23-report
```

PowerShell:

```powershell
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r services/producer/requirements.txt eclipse-sumo==1.26.0
& .\.venv\Scripts\python.exe -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 35
& .\.venv\Scripts\python.exe -m experiments.verify_matrix experiments/evidence/wp22
& .\.venv\Scripts\python.exe -m pip install -r experiments/wp23-requirements.txt
& .\.venv\Scripts\python.exe -m experiments.build_report --output .local/wp23-report
```

Yerel 35 adımlık demo sabit programla telemetri üretir. Arşiv doğrulama komutu canlı servis gerektirmeden 18 UUID, dokuz çift, kaynak dosya karmaları ve doğrudan kanıtı kontrol eder. Rapor komutu CSV, JSON, beş şekil, Markdown ve gömülü şekilli HTML üretir. Canlı bağımsız yığın komutları [entegrasyon matrisi](docs/INTEGRATION_MATRIX.md) ve [deney protokolünde](docs/MATCHED_EXPERIMENTS.md) bulunur.

## Proje haritası ve teslim

- [Harita ve üç kavşak](docs/STUDY_AREA.md) · [Ağ üretimi](docs/SUMO_NETWORK.md) · [Senaryolar](docs/TRAFFIC_SCENARIOS.md)
- [Servis mimarisi ve Kafka konuları](docs/ARCHITECTURE.md) · [Güvenli TraCI uygulaması](docs/ADAPTIVE_ACTUATION.md)
- [Akademik rapor](docs/wp23/report.md) · [Koşu ve ölçüm defteri](docs/wp23/run-ledger.csv) · [İş paketi takibi](docs/PROGRESS.md)

Harita verisi © OpenStreetMap contributors, ODbL 1.0. [OpenStreetMap atıf ve lisansı](https://www.openstreetmap.org/copyright)

[Entegrasyon ve teslim kontrol listesi](docs/FINAL_AUDIT.md)
