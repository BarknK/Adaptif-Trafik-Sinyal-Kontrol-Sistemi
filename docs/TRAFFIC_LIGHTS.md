# Gölcük D-130 trafik ışıkları

WP04, her kavşak için dört sabit süreli SUMO programı tanımlar. Program dosyası [traffic-lights.add.xml](../simulation/network/traffic-lights.add.xml). Dosya yüklenirken her denetleyicide en son tanımlanan `fixed_normal` başlangıçta seçilir. Bu seçim SUMO 1.26.0’ın araçsız çalıştırma kaydında doğrulandı. Alternatiflerin faz sırası ortak, yeşil süreleri farklıdır. [SUMO trafik ışığı programları](https://eclipse.dev/sumo/docs/Simulation/Traffic_Lights.html)

## Denetlenen hareketler

Şerit adları ve indeksler son SUMO ağının `connection` kayıtlarından alındı. İndeksler sıfırdan başlar. D-130 düz geçişleri sinyalize edilen **Yalova yönüne** aittir. Donanma’da İzmit yönündeki iki düz şerit bağlantısı sinyalsizdir. Ayırıcı üzerinden geçen mevcut dönüşler kendi sinyal indeksini kullanır.

| Kavşak / TLS | İndeks | Giriş şeridi | Çıkış şeridi | Hareket |
| --- | ---: | --- | --- | --- |
| İskele Yolu / `1625834504` | 0 | `1348687013_0` | `1348494727_0` | D-130’dan sağa |
| İskele Yolu | 1 | `1348687013_0` | `579827755#0_0` | D-130 düz |
| İskele Yolu | 2 | `1348687013_1` | `579827755#0_1` | D-130 düz |
| İskele Yolu | 3 | `1348494724_0` | `1348494727_0` | Güney kolundan düz |
| İskele Yolu | 4 | `1348494724_0` | `579827755#0_1` | Güney kolundan D-130’a sola |
| Belediye Önü / `5553356464` | 0 | `-579970635#0_0` | `579827755#2_0` | Kuzey kolundan D-130’a sağa |
| Belediye Önü | 1 | `579827755#1_0` | `579970635#0_0` | D-130’dan sağa |
| Belediye Önü | 2 | `579827755#1_0` | `579827755#2_0` | D-130 düz |
| Belediye Önü | 3 | `579827755#1_1` | `579827755#2_1` | D-130 düz |
| Donanma / `donanma_joined` | 0 | `149630492#9_0` | `579827755#11_0` | Kuzey kolundan D-130’a sağa |
| Donanma | 1 | `149630492#9_0` | `579861508#5_1` | Kuzey kolundan ayırıcı üzerinden İzmit yönüne |
| Donanma | 2 | `579827755#10_0` | `-149630492#9_0` | D-130’dan sağa |
| Donanma | 3 | `579827755#10_0` | `579827755#11_0` | D-130 düz |
| Donanma | 4 | `579827755#10_1` | `579827755#11_1` | D-130 düz |
| Donanma | 5 | `579827755#10_1` | `579861508#5_1` | Yalova yönünden ayırıcı üzerinden İzmit yönüne |
| Donanma | 6 | `579861508#4_1` | `-149630492#9_0` | İzmit yönünden ayırıcı üzerinden kuzey koluna |
| Donanma | 7 | `579861508#4_1` | `579827755#11_1` | İzmit yönünden ayırıcı üzerinden Yalova yönüne |

## Faz sırası

Her korumalı yeşilden sonra aynı indekslere **4 sn sarı**, ardından **3 sn tüm kırmızı** gelir. Bu kural döngünün sonundan başına geçişte de geçerlidir. Sıradaki hareketler tüm kırmızı tamamlanana kadar kırmızı kalır.

| Kavşak | Yeşil grupların sırası | Yeşil → sarı → tüm kırmızı |
| --- | --- | --- |
| İskele Yolu | D-130 (0, 1, 2), sonra güney (3, 4) | `GGGrr → yyyrr → rrrrr`, ardından `rrrGG → rrryy → rrrrr` |
| Belediye Önü | D-130 (1, 2, 3), sonra kuzey (0) | `rGGG → ryyy → rrrr`, ardından `Grrr → yrrr → rrrr` |
| Donanma | D-130 (2, 3, 4, 5), kuzey (0, 1), sonra güney (6, 7) | `rrGGGGrr → rryyyyrr → rrrrrrrr`, ardından `GGrrrrrr → yyrrrrrr → rrrrrrrr`, ardından `rrrrrrGG → rrrrrryy → rrrrrrrr` |

İskele Yolu’nda D-130 düz bağlantıları 1–2, güney kolunun 3–4 hareketleriyle çakışır. Belediye Önü’nde kuzeyden katılım 0, D-130 düz bağlantıları 2–3 ile çakışır. Donanma’da eski ayırıcıya bağlanan hareketler R1’de bileşik bağlantılar oldu. 1 ve 7 ayrı korumalı fazlarda kalır. Yeni `foes` matrisindeki çatışan denetimli indeks çiftlerinin hiçbiri eşzamanlı yeşil almaz. Dört program `G`, `y` ve `r` kullanır. Sinyalsiz İzmit geçişlerinin çatışmaları ayrı olarak `response` matrisindeki yol verme kurallarıyla modellenir. OSM `18505075` ile yasaklanan bağlantı ağda yoktur. [SUMO çakışma matrisi](https://eclipse.dev/sumo/docs/Networks/SUMO_Road_Networks.html#requests)

## Yeşil süreleri ve döngüler

Süreler saniyedir. Sütunlardaki yeşiller yukarıdaki faz sırasını izler. Döngü toplamına her yeşil grubu başına 7 sn geçiş süresi dahildir.

| Program | İskele Yolu D-130 / güney | Belediye Önü D-130 / kuzey | Donanma D-130 / kuzey / güney |
| --- | --- | --- | --- |
| `fixed_normal` | 46 / 30 · **90 sn** | 52 / 24 · **90 sn** | 49 / 19 / 17 · **106 sn** |
| `adaptive_low` | 40 / 36 · **90 sn** | 45 / 31 · **90 sn** | 41 / 23 / 21 · **106 sn** |
| `adaptive_medium` | 51 / 25 · **90 sn** | 57 / 19 · **90 sn** | 55 / 16 / 14 · **106 sn** |
| `adaptive_high` | 57 / 19 · **90 sn** | 61 / 15 · **90 sn** | 61 / 13 / 11 · **106 sn** |

`fixed_normal`, ana koridora daha uzun yeşil verirken her yan kolu her döngüde servis eder. Düşük yoğunluk seçeneği yan kollara daha fazla zaman ayırır. Orta ve yüksek seçeneklerde D-130 payı artar ve en kısa yan kol yeşili 11 sn’dir. Sabit döngüler ve sıfır ofset ilk deneysel karşılaştırmalar için sade bir başlangıç sağlar. Korumalı gruplar ve sarı/tüm kırmızı süreleri değişmeden sadece yeşil payı değişir.

Süreler, hız varsayımları ve modellenen kavşak içi bağlantılar dikkate alınarak seçilen **simülasyon parametreleridir**. Saha fazları, yaya süreleri, yaklaşım kuyrukları ve araç tahliye süreleri ölçülmedi. Koridor koordinasyonu veya performans üstünlüğü deneyle değerlendirilmedi.

## WP03 bulgularının durumu

| Bulgu | WP04 ve R1 sonucu |
| --- | --- |
| Bazı yollarda 100 km/sa varsayımı | Hız etiketi olmayan `trunk` yolları 50 km/sa, `trunk_link`, `secondary` ve `tertiary` yolları 40 km/sa olarak modellendi. Güncel ağda 105 dış kenar bu varsayımları kullanır. Açık hız etiketi bulunan altı OSM yolu korundu. |
| Donanma yol veren sola dönüş uyarısı | Önceki varsayılan programda 7 numaralı dönüş, çakıştığı 1 numaralı hareketle birlikte yol veren yeşil alıyordu. Hız varsayımları düzeltildikten sonra netconvert uyarısı tekrar çıkmadı. R1’de fazlar ve süreler korundu. İki araçlı tanı, dört programda da çarpışma ve teleport olmadan tamamlandı. |
| Çok kısa şerit ve iç bağlantılar | Örneğin 15,2 m’lik OSM `1348494724` parçasının kavşak dışı SUMO şeridi 0,34 m, 11,7 m’lik `1348495356` şeridi 0,20 m. Netconvert bağlantı alanları için yol uçlarını kısaltıyor. R1, Donanma’daki iki 0,20 m dış bağlantıyı yeni kavşağın iç hareketlerine kattı. Diğer kısa şeritlerden geçen mevcut rota veri kümeleri regresyonu geçti. |

Yerel yol uçları, geometrik açılar, önerilen demiryolu ve duraksız toplu taşıma ilişkisi hakkındaki WP03 uyarıları sürüyor. İlgili OSM geometrisi, erişim etiketleri ve dönüş kısıtları için bkz. [SUMO ağı](SUMO_NETWORK.md).

## Çalıştırma, doğrulama ve ilerideki geçişler

SUMO 1.26.0 ve Python 3 ile depo kökünden çalıştırın.

```bash
python3 -B scripts/generate_sumo_network.py
python3 -B scripts/validate_sumo_network.py
python3 -B scripts/validate_traffic_lights.py --check-sumo
sumo-gui --net-file simulation/network/kocaeli-golcuk-d130.net.xml \
  --additional-files simulation/network/traffic-lights.add.xml --end 120
```

SUMO-GUI’de bir ışığa sağ tıklayıp **Show Phases** ile tanımlı fazları, **Track Phases** ile uygulanmakta olan fazları inceleyin. [SUMO faz görselleştirme](https://eclipse.dev/sumo/docs/Simulation/Traffic_Lights.html#signal-plan-visualization)

Python doğrulayıcısı 12 programın tamamında TLS bağlantılarını, çakışma bitlerini, faz biçimini, pozitif süreleri, sarı/tüm kırmızı sırasını ve her hareketin servis aldığını kontrol etti. `--check-sumo`, her programı ayrı bir araçsız koşunun başında seçerek yerel XML şemalarıyla yükledi. Geçici `SaveTLSStates` çıktısında her kavşağın program kimliği ve tüm fazları **0–106 sn** boyunca karşılaştırıldı. Dört yükleme de geçti. İlk koşu güncel ek dosyayla başlatıldı ve `fixed_normal` etkin kaldı. Donanma’da faz dizileri ve süreler byte düzeyinde karşılaştırıldı. (WP06 → R1 farkı denetleyici kimliğidir.) [Araçlı tanı](SIMULATION_VALIDATION.md)

İleride program değişimi istenirse etkin yeşil grup kontrollü biçimde sonlandırılmalı, sarı ve en az 3 sn tüm kırmızı tamamlanmalı, kavşakta kalan çakışan araçlar için gerekirse tahliye süresi uzatılmalıdır. Yeni program güvenli giriş fazından başlatılmalı ve ilk uygulanmış durum denetlenmelidir. Bu paket statik döngüleri ve başlangıçtaki program seçimini doğrular. Trafik altında program değiştirme, geçiş koordinasyonu ve karar parametreleri sonraki iş paketlerine aittir.
