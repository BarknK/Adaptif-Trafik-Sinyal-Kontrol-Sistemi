# Araç ve kavşak telemetrisi

WP08, mevcut sabit zamanlı SUMO oturumundan araç, şerit, kavşak ve simülasyon kayıtları üretir. Her örnek anlık bir gözlemdir. Kafka yayını, Spark pencere analizi ve adaptif kontrol sonraki iş paketlerindedir.

| Dosya | Sorumluluk |
| --- | --- |
| `services/producer/sumo_client.py` | Mevcut TraCI oturumunu yönetir ve araç, şerit, sinyal ve adım olayları için salt okunur yöntemler sunar. |
| `services/producer/run_simulation.py` | `run_steps()` ile tek simülasyon döngüsünü yürütür. Her adımdan sonra istenirse gözlemciyi çağırır. |
| `services/producer/telemetry_collector.py` | Şeritleri doğrular, adım olaylarını biriktirir ve örnek anında metrikleri hesaplar. |
| `services/producer/telemetry_schema.py` | Sürüm 1 kayıtlarını oluşturur, doğrular ve tekrar kullanılabilir kayıt kimlikleri verir. |
| `services/producer/run_telemetry.py` | Senaryoyu seçer, toplayıcıyı bağlar, kısa bir özet ve istenirse yerel JSON Lines dosyası üretir. |

Gelecekte Kafka yayıncısı doğrulanmış kayıtları toplayıcının çıktısından alabilir. Spark, şerit ve araç düzeyindeki örnekleri zamana göre gruplayarak pencere metrikleri hesaplayabilir. Kafka konu yönlendirmesi ve Spark şemaları ilgili iş paketlerine bırakıldı.

## Yerel kurulum ve çalıştırma

Python **3.12** ve SUMO **1.26.0** kullan. Proje kökünde sanal ortamı etkinleştir. Mevcut SUMO kurulumunu ve Windows PowerShell komutlarını önceki belgeden kullanabilirsin. [Linux ve Windows kurulumu](TRACI_INTEGRATION.md#kurulum)

```bash
python -m pip install -r services/producer/requirements.txt
python -m pip install eclipse-sumo==1.26.0
python -m services.producer.run_telemetry --scenario normal --seed 42 --max-steps 120
python -m services.producer.run_telemetry --scenario side_road_surge --seed 42 --max-steps 960 --sample-interval 10
mkdir simulation/output
python -m services.producer.run_telemetry --max-steps 30 --sample-interval 5 --types lane intersection --jsonl simulation/output/telemetry-demo.jsonl
```

Bağımlılıklar WP07 ile aynı. Linux'ta Python **3.12.16**, `traci==1.26.0`, `sumolib==1.26.0` ve SUMO **1.26.0** kullanıldı. Çalıştırıcı varsayılan olarak ilk yapılandırılmış senaryoyu ve tohumu, azami 120 adımı ve grafik arayüzsüz SUMO'yu seçer. Özet, koşu kimliğini, senaryoyu ve tohumu, adım ve örnek sayılarını, tür başına kayıt sayısını, gözlenen kavşakları ve yürütme durumunu gösterir. `--jsonl` verilirse UTF-8 ile her satıra tek JSON kaydı yazar. Dosya önceden mevcutsa hata verir. Varsayılan çalıştırmada dosya üretilmez.

| Ayar | Kullanım |
| --- | --- |
| `enabled` | Varsayılan `true`. `--telemetry` ve `--no-telemetry` ile değiştirilebilir. |
| `sample_interval_s` | Varsayılan **1 simülasyon saniyesi**. `--sample-interval SECONDS` ile değiştirilebilir. Süre pozitif, sonlu ve adım uzunluğunun tam katı olmalı. |
| `event_types` | Dört tür ayrı ayrı açılabilir. Varsayılan olarak hepsi etkin. `--types vehicle lane intersection simulation` listeyi geçici olarak değiştirir. |
| `vehicle_scope` | `controlled_lanes` varsayılanında hedef giriş şeritlerindeki aktif araçlar kaydedilir. `network` ağdaki tüm konumlandırılmış aktif araçları kapsar. Şerit ve kavşak kapsamı iki ayarda da aynı kalır. |
| `approaches` | SUMO kenar kimliğini doğrulanmış yaklaşım grubu ve yönüyle eşler. |

Ayarlar `config/telemetry.json` içindedir. Adım süresi, ağ yolu ve hedef TLS kimlikleri `config/project.json` içinden alınır. İlk normal örnek bir aralık dolduğunda üretilir. Koşu aralık sınırından önce biterse son adımda da örnek alınır. Örneğin 7 sn aralıkla 125 adım, 7–119 sn arasında 17 düzenli örnek ve 125. sn'de bir son örnek verir. Toplayıcı adım atlanır, yinelenir veya simülasyon zamanı ilerlemezse hata verir. Ölçüm sıklığını simülasyon saati belirler.

## Denetlenen giriş şeritleri

Başlangıçta TraCI bağlantıları, SUMO ağ XML'indeki sinyal indeksi, giriş şeridi, çıkış şeridi ve iç bağlantı şeridiyle birebir karşılaştırılır. Her kavşak için benzersiz giriş şeritleri kullanılır. Yaklaşım sınıfları, ağ geometrisindeki giriş yönü, yol sınıfı ve izinli hareketlerle teyit edilip kenar kimliğine göre yapılandırılmıştır. Batıya ilerleyen D-130 şeritleri Yalova yönüne, Donanma'daki doğuya yönelen kontrollü dönüş şeridi İzmit yönüne aittir. [Sinyal indeksleri ve hareket listesi](TRAFFIC_LIGHTS.md#denetlenen-hareketler)

| Kavşak ve TLS | Yaklaşım | Giriş şeritleri |
| --- | --- | --- |
| İskele Yolu `1625834504` | D-130 Yalova yönü | `1348687013_0`, `1348687013_1` |
| İskele Yolu `1625834504` | Güney yan kolu | `1348494724_0` |
| Belediye Önü `5553356464` | D-130 Yalova yönü | `579827755#1_0`, `579827755#1_1` |
| Belediye Önü `5553356464` | Kuzey yan kolu | `-579970635#0_0` |
| Donanma `donanma_joined` | D-130 Yalova yönü | `579827755#10_0`, `579827755#10_1` |
| Donanma `donanma_joined` | Kuzey yan kolu | `149630492#9_0` |
| Donanma `donanma_joined` | D-130 İzmit yönünde kontrollü dönüşler | `579861508#4_1` |

Canlı TraCI doğrulamasında **5/4/8 sinyal indeksi** ve **3/3/4 benzersiz giriş şeridi** bulundu. Donanma'daki İzmit yönü düz geçişleri sinyalsiz olduğu için kontrollü hareket kapsamının dışındadır. Şerit ölçümü, kontrollü bağlantıya sahip şeritte bulunan tüm araçları kapsar. Belediye Önü kuzey kolunda izlenen şerit kısa bir bağlantıdır. Arkasındaki sinyalsiz yaklaşım ve oraya taşan kuyruk ölçüm kapsamının dışındadır.

## Kayıt sözleşmesi

Tüm alanlar zorunludur. Tablolarda `null` belirtilen alanlar, ilgili ölçüm tanımsızsa `null` alır. Ölçülebilen ve doğru değeri sıfır olan alanlar 0 olarak kaydedilir. Sonlu olmayan veya geçersiz sayılar kayıt doğrulamasında reddedilir. Geçici olarak konumsuz ya da örnekten önce simülasyondan ayrılan araçlar atlanır. Araç kimlikleri sentetik SUMO araçlarına aittir.

### Ortak alanlar

| Alan | Tip ve birim | Anlam ve kaynak |
| --- | --- | --- |
| `schema_version` | Tam sayı | Yerel sözleşme sürümü, `1`. |
| `event_id` | UUID dizesi | Koşu kimliği UUIDv5 ad alanıdır. Adım, kayıt türü ve varlık anahtarı UTF-8 kompakt bir JSON dizisine geçirilir. |
| `event_type` | Dize | `vehicle`, `lane`, `intersection` veya `simulation`. |
| `run_id` | UUID dizesi | Her komut çalıştırmasında yeni UUIDv4. |
| `scenario_id` | Dize | Seçilen dış yapılandırma senaryosu. |
| `seed` | Tam sayı | Seçilen SUMO rastgele tohumu. |
| `control_mode` | Dize | Sabit zamanlı koşu için `fixed_time`. |
| `simulation_time_s` | Sayı, sn | SUMO simülasyon saati, `getTime()`. |
| `simulation_step` | Tam sayı, adım | Koşu başladığından beri yürütülen adım sayısı. |
| `produced_at_utc` | ISO 8601 dizesi, UTC | Örneğin üretilmeye başlandığı duvar saati. Aynı örnekte paylaşılır ve ileride gecikme ölçümünde kullanılabilir. |

Varlık anahtarı araçta araç kimliği, şeritte kavşak ve şerit kimlikleri, kavşakta kavşak kimliğidir. Simülasyon kaydı için adım ve tür yeterlidir. Aynı koşu, adım, tür ve varlık için yeniden üretilen kimlik aynıdır. Yeniden gönderimde orijinal kayıt ve UTC alanı korunabilir.

### Araç kaydı `vehicle`

| Alan | Tip ve birim | Anlam ve kaynak |
| --- | --- | --- |
| `vehicle_id` | Dize | Etkin SUMO araç kimliği. |
| `vehicle_type_id` | Dize | `getTypeID()` ile okunan araç türü. |
| `edge_id`, `lane_id` | Dize | Aracın güncel kenar ve şerit kimlikleri. |
| `lane_position_m` | Sayı, m | Şerit başlangıcından aracın önüne olan konum, `getLanePosition()`. |
| `speed_mps` | Sayı, m/sn | `getSpeed()` ile okunan anlık hız. |
| `acceleration_mps2` | Sayı veya `null`, m/sn² | `getAcceleration()` ile okunan son adım ivmesi. Ölçüm yoksa `null`. |
| `waiting_time_s` | Sayı, sn | SUMO'nun mevcut kesintisiz bekleme süresi, `getWaitingTime()`. |
| `accumulated_waiting_time_s` | Sayı veya `null`, sn | `getAccumulatedWaitingTime()` ile okunan son bellek aralığındaki bekleme toplamı. Ölçüm mevcut değilse `null`. |
| `distance_traveled_m` | Sayı, m | `getDistance()` ile okunan kat edilen mesafe. |
| `position_x_m`, `position_y_m` | Sayı veya `null`, m | `getPosition()` ile okunan SUMO ağ koordinatları. Bir eksenin ölçümü yoksa o alan `null`. |

WP09, bu üç alan için toplayıcı ile doğrulayıcıyı uyumlu hale getirdi. Alan anahtarları zorunlu, ölçüm yoksa değer `null`. Sonlu sayısal WP08 kayıtları ve `schema_version=1` geçerliliğini korur. `event_id` ve `run_id` hesabı değişmedi. İvme veya koordinatların her zaman sayı olacağını varsayan tüketiciler `null` değerini ele almalı. `NaN`, sonsuzluk, yanlış tip ve eksik anahtar reddedilir.

Güncel bekleme, hız 0,1 m/sn'nin altında kaldıkça artar ve araç tekrar hareket edince sıfırlanır. Planlı duruşlar bekleme süresine eklenmez. Birikimli bekleme, `--waiting-time-memory` ile ayarlanan son zaman aralığını kullanır. Mevcut senaryolar SUMO'nun **100 sn** varsayılanını kullanır. [SUMO araç verileri](https://eclipse.dev/sumo/docs/TraCI/Vehicle_Value_Retrieval.html) · [SUMO çalışma ayarları](https://eclipse.dev/sumo/docs/sumo.html)

### Şerit kaydı `lane`

| Alan | Tip ve birim | Anlam ve kaynak |
| --- | --- | --- |
| `lane_id`, `edge_id` | Dize | Trafik ışığının denetimli giriş şeridi ve ait olduğu kenar. |
| `intersection_id` | Dize | WP08 kavşak anahtarı, güncel SUMO TLS kimliği. |
| `approach_group`, `approach_direction` | Dize | Yapılandırmadaki yol grubu ve yön. |
| `lane_length_m` | Sayı, m | TraCI'nin bildirdiği şerit uzunluğu. |
| `vehicle_count` | Tam sayı, araç | Şerit listesinde yer alan ve güncel şeridi bu şerit olan benzersiz araçlar. |
| `halting_vehicle_count` | Tam sayı, araç | Bu grubun hızı **0,1 m/sn'den düşük** olan araçları. |
| `mean_speed_mps` | Sayı veya `null`, m/sn | Araç hızlarının aritmetik ortalaması. Araç yoksa `null`. |
| `mean_waiting_time_s` | Sayı veya `null`, sn | Güncel araç beklemelerinin aritmetik ortalaması. Araç yoksa `null`. |
| `occupancy_pct` | Sayı, % | TraCI şerit doluluk oranı × 100, üst sınır 100. |
| `queue_length_estimate_m` | Sayı, m | Aşağıdaki yöntemle hesaplanan yaklaşık kuyruk uzunluğu. |

Kuyruk tahmini, şerit bitiminden en geride duran aracın arkasına kadar olan mesafedir. Aracın arkası, ön konumu eksi araç uzunluğudur. Tahmin 0 ile şerit uzunluğu arasındadır ve duran araç yoksa 0'dır. Ölçüm şerit dışına taşan kuyruğu kapsamaz. Araçlar arasındaki boşlukları ve duruş çizgisine kadar olan mesafeyi kapsayabilir.

Doluluk dönüşümü gerçek SUMO 1.26.0 ölçümüyle sınandı. 450,46 m şeritteki tek 5 m araç için TraCI oranı yaklaşık 0,01110, kaydedilen doluluk %1,11 oldu. Kısa bağlantıda araç gövdesi şerit uzunluğunu aşabildiğinden değer %100'de sınırlandırılır. Şeritte hiçbir aracın ön konumu bulunmasa bile SUMO, kısmen şeritte kalan araç gövdesi için pozitif doluluk bildirebilir. Bu durumda sayım sıfır, ortalamalar `null` ve kuyruk tahmini sıfır kalır. [SUMO şerit verileri](https://eclipse.dev/sumo/docs/TraCI/Lane_Value_Retrieval.html)

### Kavşak kaydı `intersection`

| Alan | Tip ve birim | Anlam ve kaynak |
| --- | --- | --- |
| `intersection_id`, `traffic_light_id` | Dize | WP08'de kavşak ve denetleyici için güncel TLS kimliği. |
| `program_id`, `signal_state` | Dize | TraCI aktif programı ve sinyal sırasındaki renk durumları. |
| `phase_index` | Tam sayı | Geçerli fazın sıfır tabanlı indeksi. |
| `remaining_phase_duration_s` | Sayı veya `null`, sn | Sonraki geçişin simülasyon zamanı eksi örnek zamanı, alt sınır 0. Geçiş zamanı yoksa `null`. |
| `lane_count` | Tam sayı, şerit | Benzersiz kontrollü giriş şeritleri. |
| `vehicle_count`, `halting_vehicle_count` | Tam sayı, araç | Bu şeritlerdeki benzersiz araçlar ve duran araçlar. |
| `mean_speed_mps`, `mean_waiting_time_s` | Sayı veya `null`, m/sn ve sn | Araç-ağırlıklı anlık ortalamalar. Her araç bir kez hesaba katılır. Araç yoksa `null`. |
| `occupancy_pct` | Sayı, % | Şerit doluluklarının şerit uzunluğuyla ağırlıklı ortalaması. |
| `queue_length_estimate_m` | Sayı, m | Her eşsiz giriş şeridindeki yaklaşık kuyruk uzunluğunun toplamı. |
| `approaches` | Nesne dizisi | Her nesnede `approach_group`, `approach_direction`, `lane_count` ve yukarıdaki altı trafik ölçümü bulunur. Aynı birimler ve hesaplar yalnızca o gruba uygulanır. |

[Faz geçişinin TraCI zamanlaması](https://eclipse.dev/sumo/docs/TraCI/Traffic_Lights_Value_Retrieval.html)

### Simülasyon kaydı `simulation`

| Alan | Tip ve birim | Anlam ve kaynak |
| --- | --- | --- |
| `active_vehicle_count` | Tam sayı, araç | Örnek anındaki ağ geneli aktif araç sayısı. |
| `departed_since_sample`, `arrived_since_sample` | Tam sayı, araç | Önceki örnekten bu yana adım başına SUMO kalkış ve varış sayılarının toplamı. |
| `cumulative_departed`, `cumulative_arrived` | Tam sayı, araç | İlk adımdan bu örneğe kadar kalkış ve varış toplamları. |
| `teleport_starts_since_sample`, `teleport_ends_since_sample` | Tam sayı, olay | Aralıkta TraCI'nin bildirdiği teleport başlangıç ve bitişlerinin ayrı toplamı. |
| `collisions_since_sample` | Tam sayı, olay | Aralıkta `getCollisions()` listesindeki çarpışma kayıtlarının toplamı. |
| `execution_status` | Dize | `running`, `completed` veya `step_limit_reached`. |

### Gerçek JSON örnekleri

Dosya normal senaryo, seed 42, 58. saniyeden alınan dört gerçek SUMO kaydını içerir. Araç örneğinin güncel bekleme süresi 0 sn, birikimli beklemesi 7 sn. Her kayıt aynı örnek zamanını taşır. [telemetry-sumo-seed42.json](examples/telemetry-sumo-seed42.json)

## Doğrulama

Seed 42, grafik arayüzsüz SUMO ve varsayılan araç kapsamı kullanıldı. Kısa koşular `python -m services.producer.run_telemetry --scenario <senaryo> --seed 42 --max-steps 120` komutuyla, 960 adımlık yoğunluk denemeleri ise `--max-steps 960 --sample-interval 10` seçilerek çalıştırıldı.

| Senaryo | Adım / aralık, sn | Örnek | Araç | Şerit | Kavşak | Simülasyon | Kalkış / varış |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `normal` | 120 / 1 | 120 | 528 | 1.200 | 360 | 120 | 56 / 3 |
| `main_road_surge` | 120 / 1 | 120 | 528 | 1.200 | 360 | 120 | 56 / 3 |
| `side_road_surge` | 120 / 1 | 120 | 528 | 1.200 | 360 | 120 | 56 / 3 |
| `normal` | 960 / 10 | 96 | 1.407 | 960 | 288 | 96 | 448 / 355 |
| `main_road_surge` | 960 / 10 | 96 | 1.932 | 960 | 288 | 96 | 537 / 381 |
| `side_road_surge` | 960 / 10 | 96 | 1.579 | 960 | 288 | 96 | 496 / 376 |
| `normal` | 125 / 7 | 18 | 96 | 180 | 54 | 18 | 57 / 3 |

610–960 sn arasındaki 36 örnek, aynı saniyelerdeki normal koşuyla karşılaştırıldı. Aşağıdaki ortalamalar doğrulama için yerel kayıtlardan hesaplandı.

| Gerçek örneklerden alan | Normal | İlgili artış |
| --- | ---: | ---: |
| Belediye Önü Yalova, `579827755#1_0` ort. kuyruk tahmini | 6,46 m | 25,76 m |
| Belediye Önü Yalova, iki şerit toplamı ort. kuyruk tahmini | 11,42 m | 49,60 m |
| Donanma kuzey, `149630492#9_0` şerit ve yaklaşım ort. kuyruk tahmini | 5,09 m | 36,89 m |
| Belediye Önü kuzey, kısa bağlantı ort. doluluk | %8,33 | %16,67 |

960 adımlık koşularda teleport veya çarpışma kaydı oluşmadı. 125 adımın telemetri açık ve kapalı karşılaştırmasında 57 kalkış ve 3 varış eşleşti. Her adımda araç kimlikleri, hızları, yolları, şeritleri, bekleme değerleri ve üç sinyalin program, faz ve durum okumaları birebir eşleşti. Telemetri kapalı koşuda sıfır kayıt üretildi.

| Komut | Gerçek sonuç |
| --- | --- |
| `python -m unittest discover -s tests -v` | 19 test geçti. WP08'de 5 birim ve 3 gerçek SUMO entegrasyon testi. Pozitif teleport ve çarpışma sayaçları birim testinde taklit edildi. |
| `python scripts/validate_sumo_network.py` | WP03 ağı ve üç denetleyici doğrulandı. |
| `python scripts/validate_traffic_lights.py --check-sumo` | WP04'te 12 sinyal programı ve gerçek SUMO faz/süre okumaları doğrulandı. |
| `python scripts/validate_traffic_scenarios.py --smoke` | WP05'te dokuz senaryo-tohum bileşimi doğrulandı. |
| `python scripts/validate_donanma_probe.py --check-alternatives` | Altı Donanma tanısı geçti. |
| `python -m services.producer.run_simulation --scenario normal --seed 42` | WP07 çalıştırıcısı 1.800 sn'de 756 kalkış, 748 varış ve üç `fixed_normal` programıyla tamamladı. |

Doğrulama Linux üzerinde grafik arayüzsüz çalıştırmayla sınırlı. Ağ genelinde araç toplama daha çok TraCI çağrısı ve kayıt üretir. Kuyruk tahmini şerit sınırlarıyla sınırlıdır. JSON Lines çıkışı yerel bir tanı seçeneğidir. Windows kurulumu belgelenmiştir ve bu iş paketinde Windows üzerinde çalıştırma yapılmadı.
