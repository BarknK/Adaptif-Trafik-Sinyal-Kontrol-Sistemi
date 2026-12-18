# WP06 ve WP06-R1 — SUMO simülasyon doğrulaması

**WP06 tamamlandı.** Donanma’daki iki araçlı blokaj WP06-R1’de yeniden üretildi ve giderildi. Üç seed 42 senaryosu güncel ağda 1.800 saniyeyi tamamladı. Önceki ağın [tanı kaydı](../results/validation/donanma-probe-seed42.json) ve [üç koşu özeti](../results/validation/wp06-seed42.json) karşılaştırma için saklandı.

## Donanma’da kök neden

Üç özgün tanı SUMO 1.26.0 ile tekrar çalıştırıldı. Araç tipi, seed 42, iki aracın sıfırıncı saniyede kalkışı, 420 sn koşu süresi, `fixed_normal` ve kavşak içi çarpışma denetimi esas alındı.

- Ham OSM’de Donanma TLS düğümü `5569156222` ile İzmit taşıt yolundaki `1625789642` yaklaşık 10,2 m aralıklı. Eski SUMO ağındaki `149630492#10` ve `-149630492#10` dış şeritleri kavşak uçları kısaltılınca 0,20 m’ye iniyordu. Tanıda 5 m binek araçlar kullanıldı.
- Ortak koşuda kuzey aracı link 1 ile 56. sn’de korumalı yeşilde girdi. 61. sn’de 0,20 m’lik şeritteydi. `1625789642` istek matrisinde kuzeyin İzmit yönüne çıkışı, İzmit taşıt yolundan ayırıcıya sola dönen güney aracına yol veriyordu (`request 0`, `response=1110`).
- Güney aracı önce komşu kavşağın `:1625789642_3_0` iç şeridinde 6,09 m’de bekledi. 82. sn’de link 7 kendi korumalı yeşilinde açılınca ilerledi. 85. sn’den itibaren `:5569156222_7_0` üzerinde 2,01 m’de durdu. Eski link 7’nin `cont=1` iç istek kaydı ve `:5569156222_8_0` iç kavşak kaydı, kuzey hareketini çakışan akış olarak işaretliyordu.
- İki duruş birlikte devam etti. Kuzey aracı 361. sn’de `yield` nedeniyle teleport edilince güney aracı 362. sn’de ilk iç şeritten çıktı. Ayrı yeşil girişleri ve uzun süreli iz kaydı, kısa depolama alanı ile iki ayrı yol verme kararının birleşimini kök neden olarak destekliyor.

## Düzeltme ve tanı sonuçları

| Deneme | Yerel değişiklik | Ortak tanı |
| --- | --- | --- |
| 1 | Güney sola dönüşünde `contPos=0` | 362. sn’de bir teleport. Tek bağlantı yaması ayrıca otomatik güney düz hareketini düşürdüğü için elendi. |
| 2 | Alt düğümde iki hareket arasındaki yol verme önceliğini ters çevirme | İstek matrisi değişti. Araçlar aynı noktalarda kaldı ve 361. sn’de bir teleport oluştu. |
| 3 | İki komşu düğümü `donanma_joined` adıyla tek çatışma alanı olarak modelleme | İki araç da fiziksel olarak rotasını tamamladı. Teleport ve çarpışma sıfır. |

Üretim betiği önce OSM’yi dönüştürür, ardından iki düğümü açık bir netconvert yamasıyla birleştirir. İki kısa dış şerit tek çatışma alanının iç bağlantılarına katılır. Dört bileşik hareket mevcut giriş ve çıkış şeritlerinden türetilir. Sekiz denetimli indeks korunur ve İzmit yönündeki iki düz şerit bağlantısı sinyalsiz çalışır. Güneydeki aynı sinyal grubu, bileşik dönüşleri eski ayırıcı yerine ortak çatışma alanının girişinde tutar. Hız etiketleri, araç erişimleri ve yasak dönüş için üretim öncesi ve sonrası ağlar karşılaştırıldı. [Ağ üretimi ve eşleme](SUMO_NETWORK.md) · [Güncel kontrollü hareketler](TRAFFIC_LIGHTS.md)

| `fixed_normal` tanısı | Önce varış, sn | R1 varış, sn | Teleport önce → R1 |
| --- | --- | --- | --- |
| Kuzey tek | 64 | 62 | 0 → 0 |
| Güney tek | 130 | 131 | 0 → 0 |
| Birlikte, kuzey / güney | 363 / 410 | 62 / 131 | 1 → 0 |

Ortak koşuda kuzey ve güney beklemeleri 345 / 354 sn’den 46 / 81 sn’ye indi. Girişler sırasıyla link 1’de 56. sn ve link 7’de 82. sn olmak üzere yine korumalı yeşilde gerçekleşti. Üç alternatif program ayrı ayrı başlangıçta seçildi. Ortak tanıda kuzey/güney varışları `adaptive_low` için 54/127, `adaptive_medium` için 68/134, `adaptive_high` için 74/137 sn oldu. Altı güncel tanının tamamında geçersiz rota uyarısı, çarpışma ve teleport sayısı sıfır. [R1 tanı JSON’u](../results/validation/donanma-probe-r1-seed42.json)

## Tam süreli sabit zamanlı regresyon

| Senaryo | Kalkış | Varış önce → R1 | R1 tamamlama | Ort. bekleme önce → R1, sn | Ort. seyahat önce → R1, sn |
| --- | ---: | ---: | ---: | ---: | ---: |
| `normal` | 756 | 749 → 748 | %98,94 | 19,70 → 19,71 | 196,04 → 196,67 |
| `main_road_surge` | 906 | 899 → 898 | %99,12 | 28,74 → 28,94 | 213,77 → 214,54 |
| `side_road_surge` | 836 | 829 → 828 | %99,04 | 27,98 → 28,62 | 197,39 → 198,62 |

Tüm planlanan araçlar yola çıktı. Her koşuda sekiz araç 1.800 sn sonunda ağdaydı. Bu araçlar 1.584–1.620 sn arasında kalkmıştı. `main_east` akışında süre içinde varan araç sayısı her koşuda 270’ten 269’a, toplam varış hızı sırasıyla 1.498/1.798/1.658’den 1.496/1.796/1.656 araç/saate indi. Tamamlanan yolculukların ortalama süreleri 0,63–1,23 sn, bekleme süreleri 0,01–0,64 sn arttı. Birleşik çatışma alanındaki yeni etkileşimler ölçümlerdeki yerel değişimin olası açıklamasıdır.

Her koşuda 5.400 sinyal örneği `fixed_normal` fazlarıyla eşleşti. İskele Yolu, Belediye Önü ve Donanma geçişleri sırasıyla 378/405/425, 528/555/575 ve 378/445/505 olarak sayıldı. Rota uyuşmazlığı, kırmızıda giriş, çarpışma ve teleport kaydedilmedi. Her koşudaki en uzun kesintisiz duruş, hız ≤0,1 m/sn olan 85 ardışık FCD örneğiydi. Bu duruş Donanma’nın kuzey yaklaşımında aynı araçta gözlendi.

| 600–1.200 sn penceresi | Normal R1 | İlgili artış R1 | Artış sonrası R1 | Önceki ağ, artış sırasında |
| --- | ---: | ---: | ---: | ---: |
| Yalova yönü ana yol kuyruk ortalaması, m | 45,73 | 115,36 | 51,19 | 115,68 |
| Hedef yan yol kuyruk ortalaması, m | 6,51 | 72,97 | 44,21 | 68,59 |

Kuyruklar, hedef yaklaşım şeritlerinden 10 saniyede bir alınan SUMO `queueing_length` toplamlarının ortalamasıdır. Yolculuk ortalamaları tamamlanan araçlara aittir. Koşular, iki talep artışının hedef kuyruklarda ayırt edilebilir artış ürettiğini gösterdi. [R1 koşu JSON’u](../results/validation/wp06-r1-seed42.json) · [SUMO kuyruk çıktısı](https://eclipse.dev/sumo/docs/Simulation/Output/QueueOutput.html)

## Yerel yeniden üretme

Depo kökünde Python 3 ve SUMO 1.26.0 ile çalıştırın. `duarouter`, `--check` için PATH üzerinde olmalıdır.

```bash
python3 -B scripts/generate_sumo_network.py
python3 -B scripts/validate_sumo_network.py
python3 -B scripts/validate_traffic_lights.py --check-sumo
python3 -B scripts/validate_traffic_scenarios.py --smoke
python3 -B scripts/generate_traffic_demand.py --check
python3 -B scripts/validate_donanma_probe.py --check-alternatives --output results/validation/donanma-probe-r1-seed42.json
python3 -B scripts/validate_simulation.py --seed 42 --output results/validation/wp06-r1-seed42.json
```

Ağ üretimi ayrı bir çıktı yoluna tekrar çalıştırıldı ve `cmp` ile bayt düzeyinde aynı sonucu verdi. On iki programın yapısal güvenlik denetimi ve SUMO faz yükleme testleri geçti. Dokuz WP05 veri kümesi 30’ar saniyelik yükleme denetiminden geçti. Rota dosyaları, senaryo ayarları ve sabit zamanlı program ek dosyası dahil 19 XML dosyası üreticiyle bayt düzeyinde doğrulandı. Aynı kontroller araçlı üç tam koşuda seed 42 için yürütüldü.

Özgün kilitlenmeyi yeniden çalıştırmak için WP06 arşivinden eski ağı ve sinyal ek dosyasını açın, [özgün tanı JSON’undaki](../results/validation/donanma-probe-seed42.json) `route_edges` ile geçici araçları oluşturun. `depart=0`, `departLane=best` ve `traffic-demand.json` içindeki binek araç tipini kullanın. SUMO’yu `--seed 42 --end 420 --collision.check-junctions true` ile çalıştırın. R1 regresyon betiği aynı fiziksel hareketleri birleştirilmiş ağda çalıştırır ve geçici izleri işlem bitince siler.

Yerel görsel inceleme için `sumo-gui -c simulation/scenarios/normal-seed42.sumocfg` çalıştırılabilir. Bu revizyonda grafik oturumu açılmadı. Birleşik alanın girişinde modellenen sinyal bekleme çizgisi ve sinyalsiz geçişlerin çakışma davranışı saha ölçümüyle doğrulanmayı bekliyor. Saha kalibrasyonu, çalışma sırasında program geçişleri ve nihai karşılaştırmalı deneyler daha sonraki paketlerin kapsamındadır.
