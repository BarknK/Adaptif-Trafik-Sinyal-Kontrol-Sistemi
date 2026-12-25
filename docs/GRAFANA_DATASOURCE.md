# Grafana ClickHouse veri kaynağı

**25 Aralık 2026 güncellemesi.** Sabit ve adaptif Docker Compose koşuları Grafana API kontrolünü geçti. İki koşu tarayıcıda incelendi ve konteynerler yeniden oluşturulduktan sonra tekrar görüntülendi. [Canlı test kayıtları ve sınırlar](FINAL_AUDIT.md#canlı-doğrulama)

Aşağıdaki önceki aşamalara ait test durumları, ilgili çalıştırmanın yapıldığı ortamı yansıtır.

WP17, ClickHouse’taki WP16 raporlama görünümlerini Grafana’ya bağlar. Veri kaynağının adı **Traffic ClickHouse**, sabit UID’si `traffic-clickhouse`. Kurulum Grafana OSS **13.4.0**, resmî `grafana-clickhouse-datasource` **4.25.0** ve ClickHouse **25.8.33.6 LTS** kullanır. Grafana loopback üzerinde HTTP 3000, ClickHouse yerelde native TCP 9000 ve WP16 için HTTP 8123 kullanır. Grafana arayüzü oturum açmayı gerektirir. [Grafana OSS indirmesi](https://grafana.com/grafana/download/13.4.0?edition=oss&platform=linux) · [Eklenti ve uyumluluk](https://grafana.com/grafana/plugins/grafana-clickhouse-datasource/)

## ClickHouse okuma hesabı

[WP16 ClickHouse kurulumundaki](CLICKHOUSE.md) Linux ikilisini hazırla. Aşağıdaki adımları proje kökünde çalıştır. Üretim ya da paylaşılan sunucu yerine yerel WP16 örneğinin aynı veri dizinini kullan. Mevcut yerel ClickHouse işlemini durdurup yeni yapılandırmayla tek örnek başlat.

```bash
project_dir=$PWD
clickhouse_dir="$project_dir/.local/clickhouse"
umask 077
mkdir -p "$clickhouse_dir/config.d"
cp infrastructure/clickhouse/server-local.xml "$clickhouse_dir/config.xml"
cp infrastructure/grafana/clickhouse-reader.xml "$clickhouse_dir/config.d/grafana-reader.xml"
read -rsp "ClickHouse Grafana okuyucu parolası: " GRAFANA_CLICKHOUSE_PASSWORD
printf '\n'
export GRAFANA_CLICKHOUSE_PASSWORD_SHA256=$(printf %s "$GRAFANA_CLICKHOUSE_PASSWORD" | sha256sum | cut -d ' ' -f1)
unset GRAFANA_CLICKHOUSE_PASSWORD
(cd "$clickhouse_dir" &&
  ./clickhouse-common-static-25.8.33.6/usr/bin/clickhouse server --config-file config.xml)
```

Başka terminalde WP16 şemasını ve gerekirse aktarımı çalıştır. Mevcut aktarım kullanıcısı aynı kalır.

```bash
python -m infrastructure.clickhouse.ingest --init-only
python -m infrastructure.clickhouse.ingest --idle-exit-seconds 10
```

`grafana_reader` hesabı sadece loopback bağlantılarını kabul eder. `readonly=1` ile iki tekil görünüme ve bu görünümlerin ihtiyaç duyduğu iki kaynak tabloya SELECT hakkı verilir. WP16 görünümleri sorguyu çağıranın yetkileriyle yürütür. Okuma hesabı karantina tablosuna veya yazım işlemlerine erişemez. Sorgu süresi için gereken `max_execution_time` ayarı salt okunur profilde 1–30 saniye aralığında değiştirilebilir. `CLICKHOUSE_DATABASE` için farklı bir ad kullanıyorsan yerel XML kopyasındaki dört izni ve Grafana’nın `GRAFANA_CLICKHOUSE_DATABASE` değerini aynı veritabanına yönelt. [ClickHouse görünüm yetkileri](https://clickhouse.com/docs/sql-reference/statements/create/view) · [Eklentinin salt okunur yapılandırması](https://grafana.com/docs/plugins/grafana-clickhouse-datasource/latest/configure/)

## Grafana’yı başlatma

Linux x86-64 için proje kökünde Grafana ve imzalı eklentiyi yerel dizine indir.

```bash
umask 077
grafana_dir="$PWD/.local/grafana"
mkdir -p "$grafana_dir/data/plugins"
asset=grafana_13.4.0_47910217634_linux_amd64.tar.gz
curl -fL "https://dl.grafana.com/grafana/release/13.4.0/$asset" -o "$grafana_dir/$asset"
printf '%s  %s\n' 536489fe267a1679697abd4b389223e0ed3a58a94837590ca4cf422ffe8c8d23 "$grafana_dir/$asset" | sha256sum -c -
tar -xzf "$grafana_dir/$asset" -C "$grafana_dir"
plugin_archive="$grafana_dir/clickhouse-plugin-4.25.0.zip"
curl -fL https://grafana.com/api/plugins/grafana-clickhouse-datasource/versions/4.25.0/download -o "$plugin_archive"
printf '%s  %s\n' 7adf7c3bdecc1e9ff81dec38a01ce7afebb3ed290cd75f024566d18e8ee7e5df "$plugin_archive" | sha256sum -c -
unzip "$plugin_archive" -d "$grafana_dir/data/plugins"
export GRAFANA_HOME="$grafana_dir/grafana-13.4.0"
read -rsp "ClickHouse Grafana okuyucu parolası: " GRAFANA_CLICKHOUSE_PASSWORD
printf '\n'
read -rsp "Grafana yönetici parolası: " GF_SECURITY_ADMIN_PASSWORD
printf '\n'
read -rsp "Grafana kalıcı şifreleme anahtarı: " GF_SECURITY_SECRET_KEY
printf '\n'
export GRAFANA_CLICKHOUSE_PASSWORD GF_SECURITY_ADMIN_PASSWORD GF_SECURITY_SECRET_KEY
bash infrastructure/grafana/start-local.sh
```

ClickHouse okuyucu parolası ilk bölümde kullandığın parolayla aynı olmalıdır. Grafana yönetici parolası yeni yerel SQLite veritabanının ilk açılışında uygulanır. Yerel Grafana veritabanı ile aynı şifreleme anahtarını sonraki açılışlarda koru. Provisioning parolayı `secureJsonData` üzerinden alır. `GRAFANA_CLICKHOUSE_HOST`, `GRAFANA_CLICKHOUSE_PORT` ve `GRAFANA_CLICKHOUSE_DATABASE` veri kaynağı ayarlarını ortamdan değiştirir. [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)

## Sorgu kontrolü

Grafana Explore’da **Traffic ClickHouse**, **SQL Editor** ve **Table** seç. [Pencere sorgusu](../infrastructure/grafana/queries/window_metrics.sql) ve [uygulama sorgusu](../infrastructure/grafana/queries/applied_events.sql) dosyalarında `__RUN_ID__` yerine koşunun UUID’sini yaz. `__INTERSECTIONS__` yerine aynı koşudaki kavşakların SQL listesini gir. Üç doğrulanmış kavşak için liste `'1625834504', '5553356464', 'donanma_joined'`. Grafana zaman aralığı, kaydedilmiş koşunun UTC zamanlarını kapsamalı. [ClickHouse sorgu düzenleyicisi ve zaman makroları](https://grafana.com/docs/plugins/grafana-clickhouse-datasource/latest/query-editor/)

Pencere sorgusu `last_produced_at_utc`, uygulama sorgusu `applied_at_utc` alanını `time` olarak kullanır. Simülasyon saniyesi ayrı bir sütundur. Her sorgu tekil WP16 görünümünü okur. Hız ve bekleme alanlarındaki null değerler korunur. Kontrol sorgusu yalnız `applied` olaylarını döndürür.

Aynı iki sorgu ve veri kaynağı sağlık kontrolü Grafana HTTP API üzerinden de çağrılabilir. Grafana oturumu için başlatmada kullanılan yönetici parolasını ortamdan ver. Aşağıdaki UUID ve tarih aralığı, doğrulamada kullanılan WP15 koşusuna aittir. Kendi koşun için değiştir. Kontrol her iki sorguda da en az bir satır bekler, kimlik kopyalarını hata sayar ve null hız/bekleme çiftlerini ayrıca sayar.

```bash
python -m infrastructure.grafana.smoke \
  --run-id 00000000-0000-0000-0000-000000000150 \
  --from 2026-12-12T22:00:00Z --to 2026-12-12T22:20:00Z \
  --intersection 1625834504 --intersection 5553356464 --intersection donanma_joined
```

Sabit veya uygulama olayı oluşmayan bir koşuyu sınarken aynı komuta `--expect-no-applied` ekle. Veri kaynağı sağlığı ve pencere sorgusu bu modda da zorunludur. Uygulanmış olay sorgusu çalıştırılır ve sıfır satır beklenir. Varsayılan kontrol adaptif örnekte en az bir uygulama satırı bekler.

## Doğrulama sonuçları

- Grafana OSS 13.4.0 ve resmî ClickHouse eklentisi 4.25.0 bağımsız Linux paketlerinden başlatıldı. Grafana `/api/health` yanıt verdi. Veri kaynağı sorgu API’sinden ayrı olarak provisioning API’sinde UID, native port, veritabanı adı, düzenleme kilidi ve şifreli parola alanı doğrulandı.
- Gerçek ClickHouse 25.8.33.6 üzerinde WP16 verilerinin yalıtılmış kopyası kullanıldı. Örnek SQL’in zaman makrosu eşdeğer UTC sınırlarına çevrilerek `grafana_reader` ile çalıştırıldı. Fiziksel tablolara test kopyaları eklenerek 40 pencere ve 39 olay tutuldu. Okuma sorguları 39 tekil pencere, 18 null hız/bekleme çifti ve üç `applied` olay döndürdü. Yanlış koşu ve zaman aralıkları sonuç döndürmedi. Yazım, salt okunur ayarı kaldırma, karantina okuma ve yanlış parola reddedildi.
- Bulut ortamı eklenti işleminin Unix soketi açmasına izin vermedi. Grafana eklenti sağlık uç noktası `plugin.notRegistered` döndürdü. Grafana üzerinden veri kaynağı sağlık kontrolü ve iki sorgunun uçtan uca çalıştırılması Unix soketi destekleyen bir ortamda açık.
- `bash -n infrastructure/grafana/start-local.sh` geçti. Grafana sonuç işleyicisinin üç hedefli testi, 62 proje testi ve 4 Kafka yönetim testi geçti. WP09 Docker başlatma, ağ ve named-volume kontrolleri açık. [Kafka takibi](KAFKA.md)
