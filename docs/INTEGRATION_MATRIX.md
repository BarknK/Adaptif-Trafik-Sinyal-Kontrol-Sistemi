# Entegrasyon ve regresyon matrisi

**25 Aralık 2026 güncellemesi.** Sabit ve adaptif Docker Compose koşuları Grafana API kontrolünü geçti. İki koşu tarayıcıda incelendi ve konteynerler yeniden oluşturulduktan sonra tekrar görüntülendi. [Canlı test kayıtları ve sınırlar](FINAL_AUDIT.md#canlı-doğrulama)

Aşağıdaki önceki aşamalara ait test durumları, ilgili çalıştırmanın yapıldığı ortamı yansıtır.

WP21, normal senaryo ve seed 42 için kısa bir sabit zamanlı/adaptif çift çalıştırır. Her koşu 145 SUMO adımı, beş adımda bir telemetri, aynı ağ, aynı senaryo dosyası ve aynı rota kullanır. İki süreç aynı isteğe bağlı duvar saati temposunu kullanır. Her koşunun Kafka kayıtları ayrı UUID ile tanınır. Revizyonda Spark iki kolda da SUMO başlamadan canlı açılır. İki kol da beklenen kapanmış pencerelerin Kafka’da görülmesiyle tamamlanır. Sabit sorgu aynı checkpoint ile `available-now` modunda tekrar açılarak tekrar yayımı denetlenir. Bu düzen, veri sözleşmesi ve geri besleme doğrulaması içindir. Pencerelerin yayımlanma gecikmesi hakkında modlar arası deney sonucu üretmez.

## Bağımsız çalışma

Linux amd64 üzerinde daha önce doğrulanan Kafka 4.1.2, ClickHouse 25.8.33.6, SUMO/TraCI 1.26.0, PySpark 4.0.1 ve JDK 21’i kullan. Python ortamına proje bağımlılıklarını kur ve SUMO’yu `PATH` üzerinden erişilebilir yap. JAR dizini WP20’nin dört doğrulanmış bağlayıcısını içermelidir. Yoksa aşağıdaki komutla indirilebilir. [Bağlayıcılar ve sürümler](COMPOSE_STACK.md)

```bash
python -m infrastructure.compose.spark_jars .local/kafka-jars
python -m scripts.wp21_integration --output .local/wp21-new \
  --kafka-home "$kafka_home" --clickhouse-bin "$clickhouse_bin" \
  --spark-jars .local/kafka-jars --grafana-home "$grafana_home"
```

`--grafana-home` isteğe bağlıdır. Verildiğinde çalışan yerel Grafana’nın dashboard ve datasource provisioning API’leri sorgulanır. Eklenti arka ucu bu çalıştırmada yüklenmez. Uygun makinede eklenti sağlık ve veri sorgusu ayrı olarak aşağıdaki komutla sınanır.

Çıktı dizini yeni olmalıdır. Çalıştırıcı yalnız loopback portları açar, kendi Kafka ve ClickHouse veri dizinlerini oluşturur, ayrı Kafka grubu kullanır ve kendisinin başlattığı süreçleri kapatır. `--kafka-port`, `--controller-port`, `--clickhouse-port`, `--clickhouse-native-port`, `--grafana-port` ile portlar taşınabilir. Senaryo ve tohum, bu kontrol için sabittir. `--pace` iki moda ortak adım beklemesidir ve varsayılanı 0,50 saniyedir.

`matrix.json`, her kontrolün `PASS`, `FAIL` veya `SKIP` durumunu ve kısa kanıtı içerir. Komut günlükleri ve ham izler aynı yerel dizinde tutulur. Başarısızlıkta ilgili günlük ve kısmi matris kalır. Dosya ve süreç zaman aşımı, bir servis sonsuza kadar beklediğinde hatayı görünür kılar. WP22’nin deney çıktıları ayrı dizin ve isimlerle tutulmalıdır.

| Kontrol | Beklenen kanıt |
| --- | --- |
| Kafka | Üç konu hazır. Ayrı prob gönderilip okunur. |
| Sabit zamanlı koşu | Ham Kafka kayıtları JSONL ile eşleşir. Kavşak kayıtları `fixed_normal` gösterir. Kontrol olayı oluşmaz. |
| Adaptif koşu | Gerçek kapanmış pencerelerle en az bir program uygulanır. Kafka kontrol olayları yerel audit ile eşleşir. Her uygulamanın metrik kimliği, kaynak UTC zamanları ve faz izi kontrol edilir. |
| Güvenli geçiş | Faz izinde tam dört saniye sarı ve üç saniye tüm-kırmızı görülür. Program uygulaması aynı faz-0 sinyal dizisini korur. |
| WP19 | Her mod ve kavşakta 29/29 planlı ham örnek. Gecikme örnekleri yalnız doğrulanmış uygulamalarda. |
| Spark devamı | Sabit zamanlı sorgu aynı checkpoint ile açıldığında önceki koşunun metrik ofsetleri artmaz. |
| ClickHouse devamı | İlk aktarım normal sonlanır. Aynı grup yeniden açıldığında yalnız yeni kopya ve bozuk mesajı alır. Tekil görünümler değişmez ve bozuk veri bir kez kaydedilir. |
| Broker kapalı | Adaptif giriş noktası SUMO’yu başlatmadan sınırlı sürede hata verir. |
| Grafana | Gerçek provisioning API, sabit UID’yi ve altı paneli döndürür. |

## WP21 sırasında açık kalan Docker ve Grafana kontrolleri

WP20’de mevcut Docker CLI ve daemon bulunmadığı doğrulandı. WP21 bu blok için yeniden kontrol veya geçici bir çalışma ortamı kurmadı. Docker destekli makinede yeni proje adı, boş portlar ve yeni koşu UUID’siyle [WP20 kurulumunu](COMPOSE_STACK.md) yap. Orada tanımlanan `dc` yardımcı komutuyla temel adımlar:

```bash
dc config --quiet
dc up -d --build --wait --wait-timeout 180
dc run --rm kafka-init python -m infrastructure.kafka.smoke_test --internal
python -m infrastructure.kafka.smoke_test --bootstrap-servers "localhost:$kafka_host_port" --keep-probe
```

Host prob kimliğini `probe_id` olarak kaydet. Önce yeniden başlat, ardından aynı proje ve volume ile konteyneri yeniden oluştur. Bu kontrol için `down -v` kullanma.

```bash
dc restart kafka
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers "localhost:$kafka_host_port" --verify-probe "$probe_id"
dc down
dc up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers "localhost:$kafka_host_port" --verify-probe "$probe_id"
```

Yığını yeniden aç ve adaptif işi çalıştır. Uygulanmış kontrol olayı içeren UTC aralığını seç. Aşağıdaki komut veri kaynağı sağlık kontrolünü ve iki gerçek Grafana sorgusunu yapar. Grafana yönetici parolasını ortamdan ver.

```bash
dc up -d --build --wait --wait-timeout 180
dc run --build --rm adaptive
python -m infrastructure.grafana.smoke --url "http://127.0.0.1:$grafana_port" \
  --run-id "$run_id" --from "$from_utc" --to "$to_utc" \
  --intersection 1625834504 --intersection 5553356464 --intersection donanma_joined
```

## WP22 hazırlığı

Bağımsız doğrulama, aynı simülasyon girdileriyle gerçek telemetri, pencere verisi ve güvenli uygulama iş akışını destekler. Deney eşlerinde ağ, rota, senaryo, tohum, koşu süresi, başlangıç programı, telemetri aralığı, pencere/lateness ayarları ve adım temposu aynı tutulmalıdır. Her koşuya yeni UUID ve ayrı çıktı/checkpoint ver. Duvar saati akış ölçümlerini karşılaştıracaksan Spark’ı iki modda da aynı biçimde canlı başlat ve her koşunun kendi başlangıç/bitiş sınırını kaydet. Sinyal değişikliğini programın doğrulanmış uygulama kaydıyla belirle.

Docker derleme/başlangıç/ağ/volume ve Grafana eklenti sorguları ortam doğrulama açıklarıdır. Bunlar bağımsız SUMO, Kafka, Spark ve ClickHouse çalıştırmalarındaki veri akışını geçersiz kılmaz. WP21’in tek kısa çifti sonuç veya performans karşılaştırması olarak kullanılmamalıdır.

## Özgün WP21 çalıştırması

| Ölçüm | Sabit zamanlı | Adaptif |
| --- | ---: | ---: |
| Ham Kafka kaydı | 585 | 592 |
| Kapanmış kavşak penceresi | 42 | 42 |
| Her kavşakta planlı ham örnek | 29/29 | 29/29 |
| Doğrulanmış program uygulaması | 0 | 3 |

0,50 saniyelik ortak tempoyla çalışan iki koşuda 84 pencerenin örnek sayıları, kaynak UTC sınırları ve metrik değerleri ham gözlemlerden bağımsız hesapla eşleşti. İskele Yolu 91. saniyede `adaptive_medium`, Belediye Önü 91. saniyede `adaptive_low`, Donanma 107. saniyede `adaptive_low` uyguladı. Üç geçişin sarı ve tüm-kırmızı izleri doğrulandı. 38 kontrol olayı Kafka ile yerel denetim dosyasında eşleşti. [Çalıştırma matrisi ve olay kimlikleri](examples/wp21-matrix.json)

Spark aynı checkpoint ile eski pencereyi yeniden yayımlamadı. ClickHouse aktarımı aynı grupla ikinci başlatmada yalnız bir metrik kopyası ve bir bozuk olay aldı. Bağımsız ClickHouse süreç yeniden başlatmasından sonra 84 tekil pencere, 38 olay, bir karantina kaydı ve üç uygulamanın UTC/program/kimlik alanı korundu. Kafka kapalıyken adaptif komut SUMO başlatmadan sekiz saniyelik broker hazırlık süresinde hata verdi.

Grafana OSS 13.4.0 provisioning API’si altı panel ve `traffic-clickhouse` UID’sini döndürdü. Eklenti sorguları ve Docker çalışma zamanı matriste **SKIP** olarak kayıtlı. `python -m unittest discover -s tests -p test_matched_pacing.py -v` ile iki hedefli test, tam proje grubunda 74 test ve Kafka yönetiminde dört test geçti. Compose modeli resmî v2.40.3 ayrıştırıcısıyla `config --quiet` kontrolünden geçti.

## Revize WP21 çalıştırması

Aynı normal senaryo, seed 42, 145 adım ve 0,50 saniye ortak tempoyla her iki kolda canlı Spark çalıştı. Ağ, senaryo ve rota SHA-256 değerleri koşudan önce ve sonra eşleşti. [Koşu kimlikleri, girdiler ve kontrol matrisi](examples/wp21-revision/matrix.json)

| Ölçüm | Sabit zamanlı | Adaptif |
| --- | ---: | ---: |
| Ham Kafka kaydı | 585 | 592 |
| 10–140. saniyeler arasında kapanan pencere | 42 | 42 |
| Her kavşakta ham telemetri kapsamı | 29/29 | 29/29 |
| Doğrulanmış program uygulaması ve gecikme örneği | 0 | 3 |

84 pencere, ham kaynak örneklerinden bağımsız olarak yeniden hesaplandı. Denetim metrik değerlerini, örnek sayılarını ve kaynak UTC sınırlarını eşleştirdi. Sabit kolda üç kavşak `fixed_normal` programında kaldı ve kontrol olayı oluşmadı. Adaptif kolda Kafka ve yerel denetim izi 38 kontrol olayında eşleşti. İskele Yolu 91. saniyede `adaptive_medium`, Belediye Önü 91. saniyede `adaptive_low`, Donanma 107. saniyede `adaptive_low` uyguladı. Uygulama kaydı, pencere kimliği, UTC ve TraCI durum/zamanlayıcı okumaları birbiriyle eşleşti.

Faz denetimi her gözlenen durumun ve zamanlayıcının program XML’iyle eşleştiğini, üç uygulamanın doğal faz-0 sınırında yapıldığını ve geçişlerde dört saniye sarı ile üç saniye tüm-kırmızı korunduğunu doğruladı. Üç kavşakta tanımlı tüm yeşil fazlar görüldü. Gözlenen planlı yeşil süreleri sırasıyla 30–51, 24–52 ve 17–49 saniyeydi. Donanma yan yolunda iki kolda da 19 dolu gözlem vardı ve en yüksek anlık ortalama bekleme 27 saniyeydi. Bu kısa koşu, uzun süreli yan yol beklemesi ve kapasite için yeterli kapsam sağlamaz. [Faz ve bekleme denetimi](examples/wp21-revision/trace-audit.json)

Aynı Spark checkpoint’i eski pencereleri tekrar yayımlamadı. ClickHouse tüketici grubu yeniden açılınca sonradan gönderilen deneme amaçlı bir metrik kopyası ve bir bozuk olay aldı. Tekil kayıt sayıları değişmedi, bir karantina kaydı oluştu. Broker kapatılınca adaptif komut hazırlık süresinde hata verdi ve SUMO başlamadı. WP19 ölçüm çıktıları [sabit zamanlı](examples/wp21-revision/measurement-fixed_time.json) ve [adaptif](examples/wp21-revision/measurement-adaptive.json) olarak saklandı. Ölçüm komutunun iki kolu kapsayan ortak zaman aralığı, mod başına hız kıyası için kullanılmaz.

Grafana provisioning API’si altı paneli ve `traffic-clickhouse` veri kaynağını döndürdü. ClickHouse aynı veri diziniyle yeniden açıldı. Panel SQL’i, pano makroları her kolun UUID’si, üç kavşak ve ölçümün UTC sınırlarıyla açılarak salt okunur `grafana_reader` hesabıyla çalıştırıldı. Her kolda üç özet ve her zaman serisinde 42 pencere döndü. Kontrol paneli sabit kolda boştu ve adaptif kolda üç uygulama satırı içerdi. [Panel sorgusu satır sayıları](examples/wp21-revision/dashboard-sql.json)

**Ortam nedeniyle test edilemedi.** Docker Compose konteyner çalışma zamanı, ağ ve volume kalıcılığı, ayrıca Grafana eklentisi üzerinden sorgu ve tarayıcıda görüntüleme açık. Resmî Compose v2.40.3 ayrıştırıcısı, tüm profillerle `config --quiet` kontrolünü tamamladı.

Gerçek servisleri yeniden açmadan arşivdeki fazları, kaynak kayıtlarını ve pencere hesaplarını denetlemek için proje kökünden çalıştır:

```bash
evidence=docs/examples/wp21-revision
out=.local/wp21-evidence
mkdir -p "$out"
cp "$evidence/matrix.json" "$out/"
for file in source baseline control phases; do
  gzip -dc "$evidence/$file.jsonl.gz" > "$out/$file.jsonl"
done
python -m scripts.wp21_trace_audit "$out" > "$out/trace-audit.json"
diff -u "$evidence/trace-audit.json" "$out/trace-audit.json"
```

`python -m unittest discover -s tests` ile 81, `python -m unittest infrastructure.kafka.test_admin` ile dört test geçti. `python scripts/validate_traffic_lights.py --check-sumo` 12 programı ve SUMO’da dört programın 106 saniyelik faz/süre izlerini doğruladı.
