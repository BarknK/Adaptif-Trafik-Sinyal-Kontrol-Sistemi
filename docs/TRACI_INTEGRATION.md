# Python ve TraCI entegrasyonu

WP07, mevcut SUMO senaryolarını Python ile başlatır, tek tek ilerletir ve araç, kavşak ve simülasyon durumunu TraCI üzerinden okur.

| Dosya | Sorumluluk |
| --- | --- |
| `services/producer/sumo_client.py` | Proje ayarlarını okur, SUMO sürecini ve TraCI bağlantısını yönetir, simülasyon verilerini okur. |
| `services/producer/run_simulation.py` | Komut satırından bir senaryo ve tohum seçer, simülasyonu ilerletir ve kısa bir koşu özeti basar. |
| `services/producer/requirements.txt` | TraCI ve SUMO yardımcı kütüphanesinin sürümlerini sabitler. |

## Kurulum

Hedef ortam Python 3.12 ve Eclipse SUMO 1.26.0. Doğrulama Linux x86-64 üzerinde Python **3.12.16**, Eclipse SUMO **1.26.0**, `traci==1.26.0` ve `sumolib==1.26.0` ile yapıldı. `sumolib` istemciye uygun bir TraCI portu seçmek için kullanılır. Testler Python'un standart `unittest` modülünü kullanır. [SUMO 1.26.0](https://pypi.org/project/eclipse-sumo/1.26.0/) · [TraCI 1.26.0](https://pypi.org/project/traci/1.26.0/) · [sumolib 1.26.0](https://pypi.org/project/sumolib/1.26.0/)

Aşağıdaki komutları proje kökünde çalıştır. Var olan SUMO 1.26.0 kurulumunu kullanmak için `SUMO_HOME` değişkenini kurulum dizinine ayarla veya uygun `bin` dizinini `PATH`'e ekle. PyPI paketi, Windows x86-64 ve Linux x86-64 (glibc 2.28+) için SUMO çalıştırılabilir dosyalarını da kurabilir. [SUMO kurulum seçenekleri](https://eclipse.dev/sumo/docs/Downloads.php)

### Linux

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r services/producer/requirements.txt
# Ayrı bir SUMO kurulumun varsa bunun yerine SUMO_HOME veya PATH ayarlanabilir.
.venv/bin/python -m pip install eclipse-sumo==1.26.0
.venv/bin/python -m services.producer.run_simulation --scenario normal --seed 42
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r services/producer/requirements.txt
# Ayrı bir SUMO kurulumun varsa bunun yerine SUMO_HOME veya PATH ayarlanabilir.
.\.venv\Scripts\python.exe -m pip install eclipse-sumo==1.26.0
.\.venv\Scripts\python.exe -m services.producer.run_simulation --scenario normal --seed 42
```

Önceki doğrulama betikleri için SUMO kurulumunun `bin` dizini `PATH`'te olmalı. PyPI paketi kullanılıyorsa Linux'ta `.venv/bin`, Windows'ta `.venv\Scripts` dizini `PATH`'e eklenebilir.

## Komut satırı

| Seçenek | Değer ve varsayılan |
| --- | --- |
| `--scenario` | `normal`, `main_road_surge`, `side_road_surge`. Varsayılan, proje ayarlarındaki ilk senaryodur (`normal`). |
| `--seed` | `42`, `123`, `456`. Varsayılan, proje ayarlarındaki ilk tohumdur (`42`). |
| `--gui` / `--no-gui` | SUMO-GUI veya grafik arayüzsüz SUMO. Varsayılan, grafik arayüzsüz çalıştırmadır. |
| `--max-steps` | Pozitif tam sayı. Küçük doğrulama koşuları için isteğe bağlı sınırdır. |
| `--log-level` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. Varsayılan `WARNING`. |

```bash
python -m services.producer.run_simulation --scenario main_road_surge --seed 42 --max-steps 120
python -m services.producer.run_simulation --scenario side_road_surge --seed 123 --gui
python -m services.producer.run_simulation --scenario normal --seed 456 --log-level DEBUG
```

Özet SUMO sürümünü, senaryoyu, tohumu, başlangıç ve bitiş zamanlarını, adım sayısını, kalkış ve varış toplamlarını, hedef kavşakların programlarını ve sonucu gösterir. Başarılı tamamlanma ve adım sınırında durma çıkış kodu `0`, çalıştırma hataları `1`, geçersiz komut satırı seçenekleri `2`, klavye kesintisi `130` ile bildirilir.

## Bağlantı ve başlangıç programı

1. İstemci `config/project.json` içindeki senaryo-tohum eşleşmesiyle var olan `.sumocfg` dosyasını bulur. Göreli dosya yolları proje köküne göre çözülür.
2. Çalıştırılabilir dosya sırasıyla `simulation.traci_runner` altındaki `sumo_executable` veya `sumo_gui_executable` ayarından, `SUMO_HOME/bin` dizininden, geçerli Python ortamındaki `eclipse-sumo` paketinden veya `PATH` üzerinden bulunur. Açıkça verilen dosya yoluna kurulumun doğrudan çalıştırılabilir dosyası yazılabilir. İlk bağlantı denemeleri için süre 10 saniyedir.
3. Mevcut `.sumocfg`, WP05'in `fixed-normal.add.xml` dosyasını yükler. İstemci ilk adımdan önce `simulation.intersection_ids` listesindeki üç denetleyicinin erişilebilirliğini ve aktif programın `control.signal_plans.baseline_program` ile eşleştiğini doğrular. Program veya denetleyici uyuşmazlığında koşu başlamadan bağlantı kapanır.
4. Her `step()` çağrısı bir SUMO adımı ilerletir. `is_complete()`, senaryonun zaman sınırına gelindiğinde veya ağda ve kalkış için bekleyen talep tükendiğinde doğru döner. TraCI ile çalıştırıldığında SUMO'nun `end` ayarının uygulanması istemciye aittir. [TraCI simülasyon yaşam döngüsü](https://eclipse.dev/sumo/docs/TraCI/index.html)
5. `with` bloğu, normal bitişte, Python istisnasında ve klavye kesintisinde TraCI bağlantısını kapatır. İstemci SUMO'nun sonlanmasını bekler, gerekirse süreci sonlandırır. `start()` ve `close()` ayrı çağrılacaksa `close()` bir `finally` bloğunda kullanılmalıdır.

## TraCI üzerinden okunabilen bilgiler

| Yöntem | Dönen bilgiler |
| --- | --- |
| `version()` | SUMO sürümü. |
| `simulation_time()` | Simülasyon zamanı, sn. |
| `simulation_info()` | Simülasyon zamanı, adım uzunluğu, aktif araç sayısı, son adımdaki kalkış ve varış sayıları. |
| `vehicle_ids()` | Aktif araç kimlikleri. |
| `vehicle_info(vehicle_id)` | Hız (m/sn), yol kesimi ve şerit kimliği, aracın güncel bekleme süresi (sn). |
| `traffic_light_ids()` | Erişilebilir trafik ışığı denetleyici kimlikleri. |
| `target_programs()` | Hedef denetleyici kimliği ile etkin programın eşleşmeleri. |
| `traffic_light_info(tls_id)` | Aktif program, faz indeksi, sinyal durum dizisi, denetlenen şeritler ve sinyal indeksine göre bağlantılar. |

```python
from services.producer.sumo_client import SumoClient, load_project_config

with SumoClient(load_project_config(), "normal", 42) as client:
    while not client.is_complete():
        client.step()
        ids = client.vehicle_ids()
        if ids:
            print(client.vehicle_info(ids[0]))
            print(client.target_programs())
            break
```

## Doğrulama sonuçları

### Test komutları

| Komut | Sonuç |
| --- | --- |
| `python -m pip check` | Bağımlılık çakışması yok. |
| `python -m unittest discover -s tests -p test_sumo_client.py -v` | 8 birim testi geçti. Çalıştırılabilir dosyanın bulunamadığı bir testte arama taklit edildi. |
| `python -m unittest discover -s tests -v` | 11 test geçti. 3 entegrasyon testi gerçek SUMO süreciyle zaman ilerlemesini, araç ve ışık bilgilerini, faz değişimini ve bağlantı kapanışını doğruladı. |
| `python scripts/validate_sumo_network.py` | WP03 ağı ve üç denetleyici doğrulandı. Donanma'daki 10 şerit hareketi ile 8 sinyal bağlantısı korundu. |
| `python scripts/validate_traffic_lights.py --check-sumo` | WP04'teki 12 program ve SUMO'da dört programın 106 saniyelik faz ve süre dizileri doğrulandı. |
| `python scripts/validate_traffic_scenarios.py --smoke` | WP05'teki dokuz senaryo-tohum bileşimi SUMO'da 30 saniye çalıştı. Her koşu üç hedefte `fixed_normal` ile başladı. |
| `python scripts/validate_donanma_probe.py --check-alternatives` | Altı Donanma tanısı geçti. Ortak `fixed_normal` koşusunda iki araç da hedefe ulaştı. |

WP03, WP04 ve WP05'in hafif yapısal kontrolleri kod değişikliklerinden önce de geçti. Entegrasyon testlerinde normal çıkış, istisna, klavye kesintisi ve açılışta program uyuşmazlığı sonrasında SUMO sürecinin sonlandığı ve TraCI portunun kapandığı doğrulandı. Komut satırı bilinmeyen senaryo, tanımsız tohum ve sıfır adım sınırını uygun hata ile reddetti.

### TraCI koşuları

Her kısa koşu `python -m services.producer.run_simulation --scenario <senaryo> --seed 42 --max-steps 120` komutuyla çalıştırıldı. Tam koşuda `--max-steps` verilmedi.

| Senaryo | Tohum | Süre, sn | Adım | Kalkış | Varış | Sonuç |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `normal` | 42 | 0–120 | 120 | 56 | 3 | Adım sınırına ulaştı |
| `main_road_surge` | 42 | 0–120 | 120 | 56 | 3 | Adım sınırına ulaştı |
| `side_road_surge` | 42 | 0–120 | 120 | 56 | 3 | Adım sınırına ulaştı |
| `normal` | 42 | 0–1.800 | 1.800 | 756 | 748 | Tamamlandı |

Dört koşuda da `1625834504`, `5553356464` ve `donanma_joined` denetleyicilerinde `fixed_normal` doğrulandı. İki talep artışı 600. saniyede başladığı için kısa koşuların ilk 120 saniye sayıları eşleşir. Tam koşunun kalkış ve varış sayıları [WP06-R1 referansıyla](../results/validation/wp06-r1-seed42.json) birebir eşleşti. Ayrıca `side_road_surge` ve tohum `456` ile bir adımlık koşuda Python ortamındaki SUMO paketinden doğrudan çalıştırma doğrulandı.

## Sınırlamalar

Çalıştırma ve testler grafik arayüzsüz Linux ortamında doğrulandı. Windows ve SUMO-GUI adımları bu ortamda denenemedi. Kafka yayını, akış analizi ve çalışma anında adaptif sinyal kontrolü henüz geliştirilmedi.

## WP08 telemetri gözlemcisi

`run_simulation.py` içindeki `run_steps()` ortak simülasyon döngüsüdür. WP08 gösterim komutu, bu döngünün adım sonrası gözlemcisi olarak salt okunur toplayıcıyı ekler. İkisi bir TraCI bağlantısını paylaşır. [Telemetri ayarları ve yerel gösterim](TELEMETRY.md)
