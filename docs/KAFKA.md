# Yerel Kafka altyapısı

WP09, tek düğümlü Kafka altyapısını, konu başlatma ve doğrulama komutlarını ve yalıtılmış mesaj testini ekler. **Durum kısmen tamamlandı.** Kafka 4.1.2 JVM broker’ı Linux’ta doğrudan çalıştırıldı. Docker yürütücüsü bulunmadığı için konteyner açılışı, Compose ağı ve Docker named volume üzerinde çalışma doğrulaması bekliyor.

## Broker ve ağ

Kök `compose.yaml` dosyası yalnızca `kafka` servisini içerir. Resmî JVM imajı `apache/kafka:4.1.2` sürümüne sabitlendi. Tek KRaft düğümü hem broker hem controller rolündedir. `kafka_data` adlı volume, logların ve KRaft metadata’sının bulunduğu `/var/lib/kafka/data` dizinine bağlanır. Başlangıçtaki sağlık kontrolü broker’dan iç listener üzerinden Kafka API sürümlerini ister. [Kafka 4.1 Docker kılavuzu](https://kafka.apache.org/41/getting-started/docker/) · [Apache tek düğüm örneği](https://github.com/apache/kafka/blob/trunk/docker/examples/docker-compose-files/single-node/plaintext/docker-compose.yml) · [İmaj dizinleri](https://hub.docker.com/layers/apache/kafka/4.1.2/images/sha256-4a07b91bf81b35fcc2aaabf3ab6e72aba68d3bb782bce95baba826270c3648da)

| Kullanım | Varsayılan adres | Ayar |
| --- | --- | --- |
| Windows veya Linux üzerindeki istemci | `localhost:9092` | `KAFKA_HOST_PORT`. Docker port eşlemesi `127.0.0.1` ile sınırlı. |
| Aynı Compose ağındaki servis | `kafka:29092` | `KAFKA_INTERNAL_PORT`. İç listener’ın host port eşlemesi yok. |
| KRaft controller | `kafka:29093` | `KAFKA_CONTROLLER_PORT`. Controller adresi istemci metadata’sında duyurulmaz. |

Listener portları birbirinden farklı olmalıdır. Varsayılan yapılandırma yerel geliştirme için PLAINTEXT kullanır. Tek broker, RF=1 ile çalışır. Yüksek erişilebilirlik, erişim doğrulaması ve taşıma şifrelemesi bu yerel dağıtımın kapsamı dışındadır. Broker diskindeki veriler, container yeniden başlasa veya aynı volume ile yeniden oluşturulsa da saklanacak şekilde yapılandırılmıştır. Mevcut volume kullanılırken KRaft küme kimliğini değiştirme.

Docker Compose `.env` dosyasını ve kabuk ortamını kendi değişkenleri için okur. Python komutları kabuk ortamını okur. İstemci için `--bootstrap-servers` seçeneği en yüksek önceliğe sahiptir. Ana makine için `KAFKA_BOOTSTRAP_SERVERS`, `--internal` seçilirse `KAFKA_INTERNAL_BOOTSTRAP_SERVERS` adresi geçerli olur. Bu değerler boş bırakılırsa adres ilgili porttan türetilir. Portu yalnız `.env` dosyasında değiştirirsen Python komutlarına `--bootstrap-servers` ile aynı adresi ver. `KAFKA_READY_TIMEOUT_SECONDS` veya `--timeout` hazır olma bekleme sınırını ayarlar. Varsayılan **45 sn**. Ayrı bir proje yapılandırması için `--config` veya `TRAFFIC_CONFIG_PATH` kullanılabilir. [Compose ortam değişkenleri](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

## Konular

Konu adlarının tek kaynağı `config/project.json` içindeki `kafka_topics` alanıdır. Aynı dosyadaki `kafka.topic_settings` bölümünde bölüm sayısı ve saklama süresi konu anahtarına göre tanımlanır. Otomatik konu oluşturma kapalıdır.

| Konu | Kullanım | Bölüm | RF | Saklama |
| --- | --- | ---: | ---: | --- |
| `traffic.telemetry.raw` | Araç, şerit, kavşak ve simülasyon kayıtları | 3 | 1 | 24 sa / 86.400.000 ms |
| `traffic.intersection.metrics` | Gelecekteki Spark pencere metrikleri | 3 | 1 | 72 sa / 259.200.000 ms |
| `traffic.control.events` | Gelecekteki sinyal kontrol olayları | 1 | 1 | 7 gün / 604.800.000 ms |

Üç bölüm, telemetri ve metrik iş yüklerine erken aşamada sınırlı paralellik sağlar. Daha seyrek kontrol olayları için tek bölüm yeterlidir. En fazla kaydı üreten ham telemetrinin saklama süresi daha kısadır. Kafka, süre dolduğunda eski log segmentlerini `cleanup.policy=delete` ile kaldırır. Yerel tüketici denemelerinde ilk yeniden dengeleme gecikmesi sıfır, ofset konusu beş bölümdür. Altyapı testi tüketici grubuna ofset yazmadan probe bölümünü en başından okur.

`init_topics.py` broker ve controller metadata’sını bekler, eksik konuları oluşturur ve tüm proje konularının bölüm sayısını, replikalarını, saklama süresini ve temizleme politikasını doğrular. Aynı komut yeniden çalıştırılabilir. Ayar uyuşmazlıklarını mevcut konuları değiştirmeden bildirir.

## Yerel çalıştırma

Gerekenler Docker Engine ve Compose v2 ya da Docker Desktop ile Python 3.12. Proje kökünden çalıştır. Linux’ta sanal ortam kurulumu aşağıdaki gibidir.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r infrastructure/kafka/requirements.txt
```

Windows PowerShell’de sanal ortamı ve istemci bağımlılığını şu şekilde hazırla.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r infrastructure/kafka/requirements.txt
```

PowerShell aktivasyonu kısıtlıysa `python` yerine `.\.venv\Scripts\python.exe` kullanabilirsin. Kafka yönetim ve mesaj testlerinin bağımlılığı `confluent-kafka==2.12.2`. SUMO çalıştırıcısının bağımlılıkları ayrı dosyada kalır. [Python istemci sürümü](https://pypi.org/project/confluent-kafka/2.12.2/)

Sanal ortam hazırken aşağıdaki komutlar iki işletim sisteminde de aynıdır.

```bash
docker compose config --quiet
docker compose up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.init_topics
python -m infrastructure.kafka.init_topics
python -m infrastructure.kafka.smoke_test
docker compose exec -T kafka /opt/kafka/bin/kafka-broker-api-versions.sh --bootstrap-server kafka:29092
```

İkinci `init_topics` çağrısı üç konunun da mevcut ve doğrulanmış olduğunu bildirmeli. Son komut iç listener’ı Docker ağı üzerinden dener. İç port ayarını değiştirdiysen belgede geçen 29092 yerine seçtiğin portu kullan. İstersen broker durumunu `docker compose ps kafka` ve `docker compose logs --tail 50 kafka` ile kontrol edebilirsin.

Test, her çalıştırmaya özel `traffic.dev.smoke.<uuid>` konusunda tek bir işaretli mesaj gönderir. Kafka teslim onayındaki bölüm ve ofset ile tüketicinin okuduğu bölüm ve ofset karşılaştırılır, anahtar ve mesaj baytları doğrulanır. Gönderme ve tüketme bekleme sınırı ayrı ayrı 10 saniyedir. Üretici teslimi bekler ve kesilen gönderimleri temizler. Tüketici her çıkış yolunda kapanır. Test konusu normal çalıştırmada silinir. Üç proje konusuna test mesajı yazılmaz.

Rutin yeniden başlatma ve durdurma komutları aşağıdadır. `down` komutunun varsayılanı adlandırılmış veri volume’unu korur.

```bash
docker compose restart kafka
docker compose stop kafka
docker compose down
```

## Docker volume doğrulaması

Kalıcılık denemesi için farklı Compose proje adı ve boş bir host portu kullan. Aşağıdaki örnekte Bash’te `export KAFKA_HOST_PORT=19092`, PowerShell’de `$env:KAFKA_HOST_PORT = "19092"` çalıştır. İkinci Python komutunun yazdırdığı probe UUID’sini sakla.

```bash
docker compose -p yazlab-wp09-check up -d --wait --wait-timeout 150 kafka
python -m infrastructure.kafka.init_topics --bootstrap-servers localhost:19092
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --keep-probe
docker compose -p yazlab-wp09-check restart kafka
python -m infrastructure.kafka.smoke_test --bootstrap-servers localhost:19092 --verify-probe PROBE_UUID
```

`PROBE_UUID` yerine yazdırılan kimliği gir. Named volume bağını ayrıca doğrulamak için aynı test projesinde container’ı `docker compose -p yazlab-wp09-check down` ile kaldır, aynı `up` komutuyla yeniden oluştur ve probe doğrulamasını tekrarla. `--verify-probe` mevcut mesajı yeniden okur. Saklanan test mesajının retention süresi bir saattir. Testi bitirirken yalnızca çıktıda adı verilen probe konusunu istersen aşağıdaki komutla temizleyebilirsin.

```bash
docker compose -p yazlab-wp09-check exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:29092 --delete --topic PROBE_TOPIC
docker compose -p yazlab-wp09-check down
```

## WP10 telemetri üreticisi

Konuları yukarıdaki komutlarla hazırladıktan sonra proje kökünde çalıştır:

```bash
python -m pip install -r services/producer/requirements.txt -r infrastructure/kafka/requirements.txt
python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 120 --sample-interval 5 --kafka --jsonl run.jsonl
```

WP10 yalnızca proje yapılandırmasındaki `kafka_topics.raw_telemetry` hedefine (`traffic.telemetry.raw`) yazar. `--kafka` verilmediğinde yerel kullanım sürer. `--jsonl` yeni bir dosya gerektirir. Host için `--bootstrap-servers` veya `KAFKA_BOOTSTRAP_SERVERS`, Compose ağı için `--internal` ve gerekirse `KAFKA_INTERNAL_BOOTSTRAP_SERVERS` kullanılır. Açıkça verilen adres önceliklidir. Kafka proje ayar dosyası `TRAFFIC_CONFIG_PATH` ile seçilebilir.

Her mesajın değeri UTF-8 JSON biçiminde tek bir doğrulanmış [v1 telemetri kaydıdır](TELEMETRY.md). Nullable ölçüler JSON null olarak kalır. Üretici kaynak zamanını yenilemez. WP19 duvar saati gecikmesi için senkronize UTC saatleriyle `produced_at_utc` kullanabilir. `simulation_time_s` simülasyon saniyesidir. Yeniden gönderilen aynı kayıt aynı `event_id` taşır.

UTF-8 anahtarları sırasıyla `vehicle:<vehicle_id>`, `lane:<lane_id>`, `intersection:<intersection_id>` ve `simulation:<run_id>` biçimindedir. Sabit bölüm sayısında aynı anahtar aynı bölüme gider. Kavşak kayıtları koşular arasında da aynı anahtarı kullanır. Eşzamanlı koşuları `run_id` ile ayır. Kafka sıra garantisi bölüm içindedir.

İstemci idempotent gönderim ve tüm eşzamanlı replikaların onayıyla çalışır. Geçici hatalarda teslim süresi mesaj başına 10 saniyedir. Kuyruk en fazla 10.000 mesaj veya 8 MiB tutar. Dolu kuyruğa yer açılması için en fazla 5 saniye beklenir. Kapanışta tek flush için 12 saniye ayrılır. Teslim hatası veya bekleyen mesaj varsa komut başarısız çıkar. Kesilmiş bir koşuda JSONL, brokerın onaylamadığı gözlemleri de içerebilir.

WP10 doğrulamasında Kafka 4.1.2 ve SUMO 1.26.0 ile yukarıdaki koşunun 448 canlı kaydı bağımsız tüketicide JSONL değerleri ve anahtarlarıyla eşleşti (112 araç, 240 şerit, 72 kavşak, 24 simülasyon). Ayrıca dört WP08 örneği yeniden yayımlanıp ayrı ayrı doğrulandı. WP09 Docker kontrolleri açıktır. `command -v docker` sonuç vermedi. En geç WP20 entegrasyonunda Docker bulunan ortamda yukarıdaki host, iç listener ve named volume adımlarını çalıştır.

## Doğrulama sonuçları

| Kontrol | Gerçek sonuç |
| --- | --- |
| Compose yapısı ve değişkenler | Resmî Compose Specification JSON şemasıyla varsayılan değerler ve üç portun değiştirildiği bir yapılandırma doğrulandı. Tek servis, loopback eşlemesi, sağlık kontrolü ve volume bağlantısı kontrol edildi. |
| `docker compose version` | Komut bulunamadı. Container başlangıcı, Docker ağı ve named volume bu ortamda yürütülemedi. |
| Apache Kafka JVM ve KRaft | Maven Central’dan alınan 4.1.2 Kafka JAR’ları, OpenJDK 21 ile yalıtılmış bir veri dizininde başlatıldı. Broker ve controller metadata’sı okundu. Compose’den alınan Kafka ayarları kullanıldı. Testte iki listener için ayrı yerel portlar ve loopback adresleri seçildi. |
| `python -m infrastructure.kafka.init_topics` | Gerçek Kafka üç konuyu oluşturdu. İkinci çağrı üç konunun da mevcut olduğunu doğruladı. Bilerek yanlış saklama süresi verilen deneme, mevcut ayarı değiştirmeden farkı bildirdi. |
| `python -m infrastructure.kafka.smoke_test` | Test konusu bölüm 0 ve ofset 0’da mesaj gönderildi, aynı anahtar ve içerik okundu. Varsayılan çağrı test konusunu sildi. |
| `--keep-probe` ve `--verify-probe` | JVM broker durdurulup aynı veri diziniyle yeniden başlatıldı. Üç proje konusu ve önceden yazılmış mesaj yeniden okundu. |
| Broker yokken `init_topics --timeout 1` | Sınırlı süre içinde hata döndürdü. |
| `python -m unittest discover -s infrastructure/kafka -p "test_*.py" -v` | 4 birim testi geçti. Broker yanıtları taklit edildi. |
| `python -m unittest discover -s tests -v` | 23 test geçti. WP07 ve WP08 gerçek SUMO testleri ile dört nullable alan regresyon testi bu sayıya dahil. |
| `python scripts/validate_sumo_network.py` | Ağ ve üç denetleyici doğrulandı. |
| `python scripts/validate_traffic_lights.py --check-sumo` | 12 sinyal programı doğrulandı. |
| `python scripts/validate_traffic_scenarios.py --smoke` | Dokuz senaryo-tohum bileşimi geçti. |
| `python scripts/validate_donanma_probe.py --check-alternatives` | Altı Donanma tanısı geçti. |

Doğrudan JVM doğrulamasında Kafka, `kafka.tools.StorageTool format` ve `kafka.Kafka` ana sınıflarıyla çalıştırıldı. Docker katmanındaki açık doğrulama adımları yukarıdaki yerel kalıcılık prosedüründe yer alıyor. Windows Python istemcisi bu ortamda çalıştırılmadı.

WP20 kapısında Docker CLI ve daemon uç noktası bulunamadı. Gerçek Compose v2.40.3 ile model doğrulandı. Konteyner başlatma, iki listener ve named-volume çalışma testleri desteklenen makinede açıktır. [WP20 çalışma zamanı komutları](COMPOSE_STACK.md)
