# Gölcük D-130 trafik talebi ve senaryoları

Bu paket, sekiz tanımlı başlangıç-hedef çifti üzerinde sentetik binek araç talebi üretir. Hacimler belediye ölçümüne dayanmaz. Artışlar zamanlanan kalkış sayısını değiştirir. Kuyruk, seyahat süresi ve oluşan sıkışıklık seed 42 ile WP06 ve R1’de ölçüldü. [Koşu sonuçları](SIMULATION_VALIDATION.md)

## Ortak başlangıç ve zaman çizelgesi

| Parametre | Değer |
| --- | --- |
| Simülasyon süresi | 1.800 sn |
| Simülasyon adımı | 1 sn |
| Talep üretim aralığı | 60 sn |
| İlk trafik birikimi | 0–300 sn |
| Artış öncesi normal çalışma | 300–600 sn |
| Talep artış penceresi | 600 dâhil, 1.200 hariç |
| Normal talebe dönüş | 1.200–1.620 sn |
| Yeni kalkışsız son bölüm | 1.620–1.800 sn |
| Tohumlar | 42, 123, 456 |

Simülasyon boş ağda, `t=0` anında başlar. 10 dakikalık artış, ardından normal çalışma ve 180 saniyelik yeni kalkışsız bölüm, kuyruğun gerilemesini ileride incelemeye alan bırakır. 60 saniyelik talep aralığı her pencerenin araç sayısını sınırlar. Kalkışlar pencere içinde 0,01 sn çözünürlükle tohuma göre dağıtılır. SUMO araçları çalıştırma adımına ve giriş şeridinin müsaitliğine göre yerleştirir.

Tek binek araç tipi 5 m uzunluk, 2,5 m asgari boşluk, 2,6 m/s² hızlanma, 4,5 m/s² yavaşlama ve 16,67 m/s araç üst hızı kullanır. Şerit hız sınırları geçerlidir. Hız çarpanı 1, hız çarpanı sapması 0 ve `sigma` 0,5 olarak ayarlandı. Araçlar `departLane=best` kullanır.

## Rotalar ve OD talebi

`duarouter` rotaları güncel SUMO ağı üzerinden üretir. WP06-R1’de Donanma denetleyicisi `donanma_joined` oldu. Dokuz rota dosyasının kenar dizileri ve kalkışları değişmedi. Güzergâhın doğru kolu takip etmesi için zorunlu ara kenarlar senaryo ayarlarında kayıtlıdır. Yalova yönü rotası üç seçili denetleyiciye uğrar. İzmit yönü, seçili üç denetleyicinin kontrol etmediği karşı taşıt yolunu kullanır. İskele Yolu güney bağlantısındaki kısa şeride araç yerleştirmek yerine yaklaşım doğu yönündeki üst kesimden başlar.

| Akış | Başlangıç kenarı | Hedef kenar | Normal araç/saat | Denetleyiciler, geçiş sırasıyla |
| --- | --- | --- | ---: | --- |
| `main_west` | `1348494725#0` | `579827755#12` | 600 | İskele Yolu → Belediye Önü → Donanma |
| `main_east` | `579861508#0` | `1348687015#5` | 600 | Karşı taşıt yolu |
| `belediye_entry` | `-579970635#1` | `579827755#12` | 120 | Belediye Önü → Donanma |
| `donanma_entry` | `149630492#7` | `579827755#12` | 120 | Donanma |
| `iskele_entry` | `114345535#10` | `579827755#12` | 60 | İskele Yolu güney bağlantısı → Belediye Önü → Donanma |
| `iskele_exit` | `1348494725#0` | `1348494727` | 60 | İskele Yolu |
| `belediye_exit` | `1348494725#0` | `579970635#1` | 60 | İskele Yolu → Belediye Önü |
| `donanma_exit` | `1348494725#0` | `-149630492#7` | 60 | İskele Yolu → Belediye Önü → Donanma |

| Senaryo | Olay sırasında değişen akış | Çarpan | Etkilenen akışların saatlik talebi |
| --- | --- | ---: | --- |
| `normal` | Talep artışı yok. İki ana yönde eşit başlangıç-hedef talebi vardır. | — | Toplam 1.680 araç/saat |
| `main_road_surge` | D-130 Yalova yönü `main_west` | 2,5 | 600 → 1.500 araç/saat |
| `side_road_surge` | Belediye Önü ve Donanma kuzey kollarından D-130’a izinli sağa katılımlar | 3 | Her kolda 120 → 360 araç/saat |

Artış dışındaki pencere ve akışlarda normal kalkışlar birebir korunur. Talep oranları sentetik varsayımlardır. WP06-R1’de İskele Yolu ve Belediye Önü’ndeki kısa bağlantılardan geçen mevcut araç rotaları tekrar doğrulandı.

## Beklenen ve üretilen araç sayıları

Normal beklenti 1.680 × 1.620 / 3.600 = 756 zamanlanmış araçtır. Yalova artışı 150, iki yan kol artışı toplam 80 ek araç verir. Bu ayarlarda dakika başına araç sayıları tam sayı olduğu için üç tohumda toplamlar aynı, kalkış saatleri farklıdır.

| Senaryo | Beklenen | Tohum 42 | Tohum 123 | Tohum 456 |
| --- | ---: | ---: | ---: | ---: |
| `normal` | 756 | 756 | 756 | 756 |
| `main_road_surge` | 906 | 906 | 906 | 906 |
| `side_road_surge` | 836 | 836 | 836 | 836 |

Tablodaki sayılar XML’de zamanlanan araçlardır. Ağdan geçen, varan veya kuyrukta bekleyen araç sayıları bu pakette ölçülmedi.

## Üretim ve adil karşılaştırma

SUMO/duarouter 1.26.0 ile Python 3.12 kullanıldı. Ayarların kaynağı [traffic-demand.json](../simulation/scenarios/traffic-demand.json). Ortak değerlerin `config/project.json` ile eşleşmesi her üretimde kontrol edilir.

```bash
python3 -B scripts/generate_traffic_demand.py
python3 -B scripts/generate_traffic_demand.py --scenario side_road_surge --seed 456
python3 -B scripts/generate_traffic_demand.py --check
```

Üretici, aynı tohum için normal kalkışları tüm senaryolarda aynı kimlik ve zamanla oluşturur. Olay araçları ayrı rastgele sayı akışından eklenir. Her senaryo ve tohum için tek `.rou.xml` vardır. İleride sabit zamanlı ve adaptif karşılaştırmalar aynı dosyayı, araç tipini, süreyi, adımı, boş başlangıç durumunu ve tohum değerini paylaşmalıdır. Adaptif kontrol için program seçimi sonraki paketlere aittir.

Üretilen taşınabilir `.sumocfg` ayarları ağı, rota dosyasını ve [fixed-normal.add.xml](../simulation/scenarios/fixed-normal.add.xml) dosyasını göreli yollarla yükler. Bu dosya WP04’ün özgün sinyal dosyasındaki yalnızca üç `fixed_normal` tanımından yeniden üretilir. Böylece SUMO başlangıçta her denetleyiciye açıkça sabit zamanlı programı yükler. WP04’teki tüm programları içeren ek dosya ayrı durur. [SUMO başlangıç yükleme sırası](https://eclipse.dev/sumo/docs/Simulation/Basic_Definition.html#parsing-order)

## Doğrulama

```bash
python3 -B scripts/validate_traffic_scenarios.py --smoke
python3 -B scripts/generate_traffic_demand.py --check
python3 -B scripts/validate_sumo_network.py
python3 -B scripts/validate_traffic_lights.py --check-sumo
```

- Doğrulayıcı dokuz rota ve SUMO ayarını, benzersiz araç kimliklerini, kalkış sırasını, araç tipini, şerit izinlerini ve üç denetleyicinin kapsandığını kontrol etti. Aynı tohumda taban kalkışları eşleşti. Yalova yönünde dakikada 10 araçtan 25 araca, seçilen her yan kolda 2 araçtan 6 araca çıkıldığı doğrulandı.
- SUMO’nun yerel XML şemalarıyla yapılan **0–30 sn** kontrollerinde dokuz veri kümesinin tamamı yüklendi. Yüklenen araç sayıları XML’deki toplamlarla eşleşti. İlk 30 sn’de tohuma göre 12, 11 ve 10 araç yerleşti. Başlangıç kaydında üç ışık da `fixed_normal` programının ilk fazındaydı.
- Aynı girdilerle yeniden üretim, 19 XML çıktısını bayt düzeyinde doğruladı. Önceki ağ ve 12 sinyal programı doğrulamaları tekrar geçti.

Tek bir kısa kontrolü yerelde çalıştırmak için şu komut kullanılabilir. `--end 30`, 1.800 saniyelik ayarı yalnızca bu çağrıda sınırlar.

```bash
sumo -c simulation/scenarios/normal-seed42.sumocfg --end 30 --route-steps 0
```
