# Gölcük D-130 trafik panosu

Pano Grafana OSS 13.4.0 açılırken dosyadan yüklenir. **Trafik İzleme** klasöründe **Gölcük D-130 Trafik İzleme** adını kullanır. Pano UID’si `golcuk-d130-traffic`, veri kaynağı UID’si `traffic-clickhouse`. [Veri kaynağı ve yerel kurulum](GRAFANA_DATASOURCE.md)

## Açma ve filtreleme

ClickHouse’ta WP16 şemasını kurup seçmek istediğin koşunun Kafka kayıtlarını aktar. Grafana’yı proje kökünden başlat:

```bash
bash infrastructure/grafana/start-local.sh
```

Grafana’da oturum açıp `http://127.0.0.1:3000/d/golcuk-d130-traffic` yolunu aç. Varsayılan aralık son 30 dakika ve yenileme 5 saniyedir. Geçmiş bir simülasyon için UTC zaman aralığını o koşunun kayıtlarını kapsayacak şekilde ayarla. **Koşu** listesinden tek UUID seç. Liste seçilen aralıkta metrik üreten en fazla 50 koşuyu en yeni gözlem önce olacak şekilde sunar. **Kavşak** filtresi başlangıçta İskele Yolu (`1625834504`), Belediye Önü (`5553356464`) ve Donanma (`donanma_joined`) kavşaklarını gösterir. Tek kavşağı veya bir alt kümeyi seçebilirsin.

Koşu seçenekleri ClickHouse’taki UUID’lerden gelir. Kavşak listesi ve görünen adlar, pano üretilirken proje ayarlarından alınır. Değişkenler özel değer ve URL eşitleme kabul etmez. SQL’de değerler `:sqlstring` ile yerleştirilir, koşu UUID’ye çevrilir ve pano başına tek koşu kullanılır. Zaman filtresi Grafana ClickHouse eklentisinin milisaniyeli UTC makrolarını kullanır. [Grafana değişken biçimleri](https://grafana.com/docs/grafana/latest/visualizations/dashboards/variables/variable-syntax/) · [ClickHouse zaman makroları](https://grafana.com/docs/plugins/grafana-clickhouse-datasource/latest/query-editor/#macros)

## Paneller ve kayıtların anlamı

| Panel | Gösterilen veri |
| --- | --- |
| Kavşak özeti | Her seçili kavşağın son kapanmış penceresi, kaynak UTC zamanı, gözlem yaşı, simülasyon pencere sonu, dört trafik ölçüsü ve son gözlenen veya doğrulanan etkin plan ve zamanı. |
| Kuyruk uzunluğu | Ortalama toplam giriş kuyruğu, metre. |
| Ortalama bekleme | Araç gözlemi ağırlıklı bekleme, saniye. |
| Ortalama hız | Araç gözlemi ağırlıklı hız, m/s. |
| Doluluk | Şerit uzunluğu ağırlıklı doluluk, yüzde. |
| Sinyal planı geçmişi | Kavşak başına bir satırda TraCI gözlemleri ve doğrulanmış geçişler. |
| Kontrol olayları | Seçili aralıktaki olayların zamanı, kavşağı, durumu, önceki/hedef programı ve gerekçesi. Yalnız uygulanan olaylar doğrulanmış uygulama zamanı taşır. |

Özet ve grafikler seçilen aralıktaki deduplikasyonlu WP16 metriklerini kullanır. Gözlem yaşı, son pencerenin kaynak UTC zamanı ile seçilen aralığın bitişi arasındaki saniye farkıdır. Araçsız pencerede hız ve bekleme boştur. Hiç ölçüm yoksa özet satırındaki ölçüm alanları **Veri yok** gösterir. Sıfır, kaydedilmiş sayısal sıfır anlamına gelir.

## Etkin plan ve geçmiş

`signal_history` görünümü, TraCI kavşak kayıtlarındaki `program_id` ile yalnızca `applied` olarak doğrulanmış plan değişikliklerini birleştirir. Özet seçili koşuda aralık bitişine kadar gözlenen son planı gösterir. İlk gözlemden önce **Veri yok** görünür. Sabit koşudaki `fixed_normal` değeri doğrudan ölçümden gelir. Öneriler ve başarısız geçişler yalnızca olay tablosunda yer alır.

Zaman çizelgesinde aralık öncesindeki son plan sol sınıra taşınır. Aynı milisaniyeye denk gelen kayıtlarda en yeni kayıt seçilir. Olay tablosundaki 200 satır sınırı kaldırıldı. Aktif planı denetlemek için yeni bir koşu başlatın. Ham kayıtların saklama süresi dolmuş eski koşularda eksik başlangıç durumları geriye dönük üretilmez.

## Ayarlar ve doğrulama

Kaynak şablon `infrastructure/grafana/dashboard.template.json` dosyasıdır. `python -m infrastructure.grafana.render` komutu şablondan ve `config/project.json` içindeki kavşak eşlemesinden Grafana'nın yükleyeceği JSON dosyasını üretir. Önceden üretilmiş sürüm de depoda bulunur.

`python -m scripts.demo verify` her iki mod için Grafana API’sinden plan geçmişini, özet tablosunu ve ölçümleri sorgular. Sonrasında tarayıcıda iki koşuyu ayrı ayrı seçin. Sabit modda üç satırda da sabit plan görülmeli. Adaptif modda renk ve plan adlarının değiştiği zamanları olay tablosundaki **Uygulandı** kayıtlarıyla karşılaştırın. İki modun UUID’leri komut çıktısında bulunur.
