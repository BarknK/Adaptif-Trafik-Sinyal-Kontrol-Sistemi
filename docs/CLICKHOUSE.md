# ClickHouse analitik depolama

WP16, Kafka’daki kapanmış WP12 kavşak pencerelerini ve WP15 kontrol olaylarını ClickHouse’a aktarır. Varsayılan veritabanı `traffic_analytics`. Güncel tüketici ham telemetri konusunu da okur. Yalnız kavşak örneklerinin plan, kimlik ve zaman alanlarını `signal_observations` tablosuna ekler. `signal_history` görünümü bu gözlemleri doğrulanmış kontrol olaylarıyla birleştirir. Araç, şerit ve simülasyon kayıtları bu tabloya yazılmaz. Uygulama zamanını ve kaynak zamanını taşıyan alanlar sonraki gecikme ölçümlerine temel sağlar.

## Yerel başlatma

Doğrulanan sürüm ClickHouse **25.8.33.6 LTS** ve Kafka **4.1.2**. Aşağıdaki örnek Linux x86-64 içindir. Resmî arşivi proje dışında veya Git dışındaki `.local` altında indir. Python 3.12 sanal ortamı ve Kafka bağımlılıkları mevcut olmalıdır.

```bash
project_dir=$(pwd)
mkdir -p .local/clickhouse
cd .local/clickhouse
asset=clickhouse-common-static-25.8.33.6-amd64.tgz
origin=https://packages.clickhouse.com/tgz/lts
curl -fLO "$origin/$asset"
curl -fLO "$origin/$asset.sha512"
sha512sum -c "$asset.sha512"
tar -xzf "$asset" --wildcards '*/usr/bin/clickhouse'
./clickhouse-common-static-25.8.33.6/usr/bin/clickhouse server \
  --config-file "$project_dir/infrastructure/clickhouse/server-local.xml"
```

Bu süreç yerel çalışma dizininde `data/` kullanır ve yalnız loopback üzerinde HTTP 8123 ile native 9000 portlarını açar. Yeniden başlatırken aynı çalışma dizinini kullan. Yerel örnek, loopback üzerinde parolasız varsayılan kullanıcıyla çalışır. Harici kurulumda `CLICKHOUSE_URL`, `CLICKHOUSE_DATABASE`, `CLICKHOUSE_USER` ve `CLICKHOUSE_PASSWORD` ortamdan verilir. Uzak uç nokta HTTPS kullanabilir. Kimlik bilgilerini URL’ye ekleme. [ClickHouse HTTP arayüzü](https://clickhouse.com/docs/interfaces/http)

Kafka ve konular hazırken proje kökünden:

```bash
python -m pip install -r infrastructure/kafka/requirements.txt
python -m infrastructure.clickhouse.ingest --init-only
python -m infrastructure.clickhouse.ingest --batch-size 200
```

İkinci komut şemayı tek başına kurar ve tekrar çalıştırılabilir. Aktarım da açılışta aynı şema kurulumunu çalıştırır. Sınırlı yerel deneme için `--idle-exit-seconds 10` veya `--max-batches N` kullanılabilir. Boşta çıkış sayacı Kafka bölümleri atandıktan sonra başlar. `--poll-seconds` en fazla 5, `--request-timeout` varsayılanı 8 saniyedir. Kafka bağlantısı `--bootstrap-servers`, `--internal` ve mevcut Kafka ortam değişkenlerini kullanır. Konu adları `TRAFFIC_CONFIG_PATH` ile seçilen proje JSON dosyasından alınır.

## Sözleşmeler ve sorgu yüzeyi

| Görünüm | Kimlik ve zaman | Kullanım |
| --- | --- | --- |
| `intersection_metrics_unique` | Koşu UUID’si, kavşak, simülasyon pencere bitişi ve metrik kimliği | Örnek sayıları ve WP12 ölçüleri. Araçsız pencerede hız ve bekleme SQL `NULL` kalır. |
| `control_events_unique` | Koşu UUID’si, olay sırası ve olay UUID’si | Öneri, erteleme, ret ve doğrulanmış uygulama. `applied_at_utc` yalnız `applied` olayında WP15’in geri okuma sonrası kaydettiği UTC zamanıdır. |
| `ingestion_rejections_unique` | Kafka konusu, bölümü ve ofseti | Hatalı veri nedeni, yük boyutu ve varsa SHA-256. |

Ölçüler WP12’nin metre, saniye, m/s ve yüzde birimlerini kullanır. Simülasyon pencere alanları simülasyon saniyesidir. Kaynak üretim zamanları ve kontrol olayı saatleri mikro saniyeli UTC `DateTime64` sütunlarında tutulur. Kafka mesaj zamanı ayrı milisaniyeli UTC sütunudur. Öneriler de eski ve yeni program, kaynak pencere, karar ve öneri kimlikleriyle saklanır. [WP12 sözleşmesi](WINDOW_METRICS.md) · [WP15 olayları](ADAPTIVE_ACTUATION.md)

Tablolar `ReplacingMergeTree` kullanır. Sıralama anahtarları tablodaki kimlik sırasını izler. Arka plan birleştirmelerinden önce fiziksel kopyalar bulunabilir. Önerilen görünümler `FINAL` ile aynı kimliğin yeniden teslimlerini sorgu anında birleştirir. Kopyalar aynı kaynak içeriğini taşımalıdır. Kafka ofseti ve Kafka zaman damgası yeniden yayımda değişebilir. Birleştirilen satır bu taşıma kopyalarından birini gösterir. Sorgular ve deney toplamları için `_unique` görünümlerini kullan. Kaynak arşivleri kendiliğinden silen bir TTL tanımlı değildir. [ReplacingMergeTree](https://clickhouse.com/docs/engines/table-engines/mergetree-family/replacingmergetree)

[Örnek SQL](../infrastructure/clickhouse/example_queries.sql) koşu UUID’siyle en son doğrulanmış programı ve son pencere ölçülerini getirir. Native istemciyle `clickhouse client --param_run_id "$run_id" --queries-file infrastructure/clickhouse/example_queries.sql` çalıştırılabilir. Dosya varsayılan veritabanı adını kullanır. Uygulama olayı olmayan kavşak, son uygulama sorgusunda görünmez.

## Ofsetler ve hata davranışı

Varsayılan Kafka grubu `traffic-clickhouse-wp16-v1`. `CLICKHOUSE_KAFKA_GROUP` veya `--group` ile değiştirilebilir. Yeniden başlatmada aynı broker, konu ve veritabanıyla aynı grubu kullan. Yeni grup saklanan en eski ofsetten başlar. Mevcut grup, commit edilmiş ofsetten devam eder. Commit edilmiş ofset saklanan aralığın dışındaysa aktarım hata verir. Bir konu silinip yeniden oluşturulduğunda veya başka bir brokera geçildiğinde yeni veritabanı ve grup kullan.

Her mikro parti iki veri tablosuna ve gerekirse hata tablosuna yanıtı beklenen ClickHouse INSERT işlemleriyle yazılır. Tüm yazımlar HTTP yanıtıyla doğrulandıktan sonra her bölümün işlenen son ofsetinden bir sonraki ofset Kafka’ya eşzamanlı olarak commit edilir. Bozuk mesaj kabul edilirse hata tablosuna yazılır ve konu, bölüm, ofseti stderr’de bildirilir. Hatalı mesajın içeriği orijinal Kafka kaydından erişilebilir. Başarısız INSERT veya commit işlemi aktarımı durdurur ve sonraki başlatmada kopya oluşabilir. Yazım ve Kafka commit’i farklı işlemlerdir. Teslim garantisi en az bir kezdir.

WP09 Docker Compose ve named-volume kontrolleri açık. Bu paket ClickHouse’u bağımsız resmî Linux ikilisiyle çalıştırdı. [Kafka kontrolleri](KAFKA.md)

## Doğrulama sonuçları

- `python -m unittest discover -s tests -p test_clickhouse_ingestion.py -v` ile 6 hedefli test geçti. Proje regresyonları 59, Kafka yönetimi 4 başarılı test verdi.
- ClickHouse 25.8.33.6 ve Kafka 4.1.2 gerçek servisleriyle, WP15 canlı koşusunun Kafka verisi yalıtılmış broker kopyasında okundu. Bağımsız SQL sorguları 39 kapanmış pencereyi, 18 null hız/bekleme çiftini ve 38 kontrol olayını doğruladı. Üç uygulama olayının program, metrik kimliği, kaynak ve uygulama zamanı doğrulandı.
- ClickHouse yeniden başlatılınca 39 pencere ve 38 olay kaldı. Aynı Kafka grubu ilk veriyi yeniden almadı. Bir pencere ve bir olay tekrar yayınlandığında fiziksel tablolarda kopya görüldü. Yeni bir grupla saklanan girdinin tamamı yeniden okunduğunda da tekil görünümler 39 ve 38 sayısını korudu. Bozuk JSON karantinada aynı konu/bölüm/ofset için bir tekil satır olarak kaldı.
- Boş veritabanında şema iki kez başarıyla kuruldu. Örnek sorgular üç son program, 30 yakın pencere ve bir hata tanısı döndürdü.
