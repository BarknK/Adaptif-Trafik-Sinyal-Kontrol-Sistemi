# Gölcük D-130 trafik panosu

Pano Grafana OSS 13.4.0 açılırken dosyadan yüklenir. **Trafik İzleme** klasöründe **Gölcük D-130 Trafik İzleme** adını kullanır. Pano UID’si `golcuk-d130-traffic`, veri kaynağı UID’si `traffic-clickhouse`. [Veri kaynağı ve yerel kurulum](GRAFANA_DATASOURCE.md)

## Açma ve filtreleme

ClickHouse’ta WP16 şemasını kurup seçmek istediğin koşunun Kafka kayıtlarını aktar. Grafana’yı proje kökünden başlat:

```bash
bash infrastructure/grafana/start-local.sh
```

Grafana’da oturum açıp `http://127.0.0.1:3000/d/golcuk-d130-traffic` yolunu aç. Varsayılan aralık son 30 dakika ve yenileme 10 saniyedir. Geçmiş bir simülasyon için UTC zaman aralığını o koşunun kayıtlarını kapsayacak şekilde ayarla. **Koşu** listesinden tek UUID seç. Liste seçilen aralıkta metrik üreten en fazla 50 koşuyu en yeni gözlem önce olacak şekilde sunar. **Kavşak** filtresi başlangıçta İskele Yolu (`1625834504`), Belediye Önü (`5553356464`) ve Donanma (`donanma_joined`) kavşaklarını gösterir. Tek kavşağı veya bir alt kümeyi seçebilirsin.

Koşu seçenekleri ClickHouse’taki UUID’lerden gelir. Kavşak seçenekleri pano dosyasındaki doğrulanmış kimliklerle sınırlıdır. Değişkenler özel değer ve URL eşitleme kabul etmez. SQL’de değerler `:sqlstring` ile yerleştirilir, koşu UUID’ye çevrilir ve pano başına tek koşu kullanılır. Zaman filtresi Grafana ClickHouse eklentisinin milisaniyeli UTC makrolarını kullanır. [Grafana değişken biçimleri](https://grafana.com/docs/grafana/latest/visualizations/dashboards/variables/variable-syntax/) · [ClickHouse zaman makroları](https://grafana.com/docs/plugins/grafana-clickhouse-datasource/latest/query-editor/#macros)

## Paneller ve kayıtların anlamı

| Panel | Gösterilen veri |
| --- | --- |
| Kavşak özeti | Her seçili kavşağın son kapanmış penceresi, kaynak UTC zamanı, gözlem yaşı, simülasyon pencere sonu, dört trafik ölçüsü ve son doğrulanmış program. |
| Kuyruk uzunluğu | Ortalama toplam giriş kuyruğu, metre. |
| Ortalama bekleme | Araç gözlemi ağırlıklı bekleme, saniye. |
| Ortalama hız | Araç gözlemi ağırlıklı hız, m/s. |
| Doluluk | Şerit uzunluğu ağırlıklı doluluk, yüzde. |
| Kontrol olayları | Son 200 olayın zamanı, kavşağı, durumu, önceki/hedef programı ve gerekçesi. Yalnız uygulanan olaylar doğrulanmış uygulama zamanı taşır. |

Özet ve grafikler seçilen aralıktaki deduplikasyonlu WP16 metriklerini kullanır. Gözlem yaşı, son pencerenin kaynak UTC zamanı ile seçilen aralığın bitişi arasındaki saniye farkıdır. Araçsız pencerede hız ve bekleme boştur. Hiç ölçüm yoksa özet satırındaki ölçüm alanları **Veri yok** gösterir. Sıfır, kaydedilmiş sayısal sıfır anlamına gelir.

Özet, aralık bitişine kadar aynı koşuda doğrulanmış en son `applied` olayını arar. Bu olay aralık başlangıcından önce olabilir. Uygulama kaydı bulunmuyorsa **Doğrulanmadı** gösterilir. WP16, başlangıçtaki veya sabit zamanlı koşudaki aktif programın ayrı bir durum kaydını tutmaz. Kontrol olaylarında öneri ve başarısızlık ayrı etiketlenir. Hedef program sütunu olayın teklif veya uygulama hedefidir.

## Doğrulama

- `bash -n infrastructure/grafana/start-local.sh` ve `python -m json.tool infrastructure/grafana/dashboards/golcuk-d130.json` geçti. `python -m unittest discover -s tests -p test_grafana_dashboard.py -v` üç pano testini çalıştırır.
- Gerçek Grafana 13.4.0, pano JSON’unu provisioning ile yükledi. `GET /api/dashboards/uid/golcuk-d130-traffic` yanıtında provisioning durumu, altı panel ve `traffic-clickhouse` UID’si doğrulandı.
- Pano SQL’i WP16 verisinin kopyasında, ClickHouse 25.8.33.6 üzerinde `grafana_reader` ile çalıştırıldı. Grafana makroları eşdeğer UTC sınırlarına çevrildi. Üç kavşak özetlendi ve dört grafik sorgusunun her biri 39 tekil nokta verdi. Hız ve beklemede ayrı ayrı 18 null korundu. Zaman ve tek kavşak filtreleri, yanlış koşu, fiziksel kopyalar ve doğrulanmış uygulamadan önceki zaman sınırı kontrol edildi.
- Kontrol sorgusu, gerçek veriye eklenen bir kontrollü hata örneğiyle 38 olay döndürdü. Üç uygulama ve sekiz öneri ayırt edildi. Kontrollü hata son doğrulanmış programı değiştirmedi. Uygulama kaydı içermeyen kontrollü sabit zamanlı örnekte program **Doğrulanmadı** kaldı.
- WP17’de eklenti arka ucunun Unix soketi açması bu bulut ortamında engellendi. WP18 provisioning testi eklenti çalıştırılmadan yapıldı. Grafana üzerinden panel sorguları ve görsel tarayıcı doğrulaması açık. Desteklenen bir bilgisayarda önce `python -m infrastructure.grafana.smoke` ile veri kaynağını doğrula, ardından panoyu aynı koşu ve aralıkla aç. Docker başlatma, ağ ve named-volume kontrolleri WP20 için açık. [Kafka takibi](KAFKA.md)

Tam proje regresyonlarında 65 test, Kafka yönetiminde 4 test geçti.
