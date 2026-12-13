# Çalışma alanı

**Gölcük, Kocaeli, Türkiye.** D-130 kent geçişinde İskele Yolu, Belediye Önü ve Donanma kavşakları seçildi. Batıya, Yalova yönünde, D-130 üzerindeki üç sinyal düğümü yaklaşık 1,29 km’lik kesintisiz bir araç güzergâhı oluşturuyor. Karşı yöndeki D-130 taşıt yolu da bu kesim boyunca süreklidir.

## Adaylar ve seçim

Kocaeli Büyükşehir Belediyesi 7 Kasım 2024 tarihli duyurusunda dört kavşaktaki sinyal direklerinin yenilendiğini bildiriyor. Kavşak adları güncel OSM geometrisiyle, Ilıcalı ve Saraç’ın çalışmasındaki yol bağlantıları ve 13–14. şekiller karşılaştırılarak eşleştirildi. Sinyal düğümleri ve geçiş yönleri için 10 Aralık 2026 tarihli OSM verisi kullanıldı. [Belediye duyurusu](https://www.kocaeli.bel.tr/haber/golcuke-modern-sinyalizasyon-sistemi-46737.html) · [Gölcük kavşak çalışması, s. 95–97 ve 102](https://dergipark.org.tr/tr/download/article-file/844224)

| Aday | OSM bulgusu ve karar |
| --- | --- |
| İskele Yolu Kavşağı | `1625834504` sinyal düğümü D-130’u yerel bağlantılara bağlar. Seçildi. |
| Belediye Önü Kavşağı | `5553356464` sinyal düğümünün kuzey kolu Preveze Caddesi’ne ulaşır. Seçildi. |
| Mobil Kavşağı | Amiral Sağlam Caddesi bağlantısı OSM’de Gölcük Merkez Kavşağı (`11950625791`) çevresindedir. Harita anlık görüntüsünde bu kavşağın taşıt yollarında `highway=traffic_signals` etiketi bulunamadı. Seçime dahil edilmedi. |
| Donanma Kavşağı | `5569156222`, güneyinde İstiklal Caddesi ve 165. Sokak bağlantıları bulunan hemzemin kavşağın sinyal düğümüdür. Seçildi. |

Donanma adı burada kavşak çalışmasındaki hemzemin geçişi ifade eder. OSM’de daha batıda bulunan ve adı Gölcük Donanma Kavşağı olarak geçen `8258758436` düğümü ayrı bir konumdadır. [OSM ad düğümü](https://www.openstreetmap.org/node/8258758436)

## Sinyal düğümleri ve mesafeler

Koordinatlar WGS84 sisteminde enlem ve boylam sırasındadır. Her satır bir fiziksel kavşağın Yalova yönündeki referans sinyalini gösterir.

| Kavşak, doğudan batıya | Enlem | Boylam | OSM düğümü | Önceki sinyalden yol mesafesi |
| --- | ---: | ---: | ---: | ---: |
| İskele Yolu | 40.7156720 | 29.8299069 | [1625834504](https://www.openstreetmap.org/node/1625834504) | — |
| Belediye Önü | 40.7167253 | 29.8245066 | [5553356464](https://www.openstreetmap.org/node/5553356464) | 472 m |
| Donanma | 40.7170877 | 29.8148256 | [5569156222](https://www.openstreetmap.org/node/5569156222) | 818 m |

Mesafeler OSM yol düğümleri arasındaki Haversine mesafelerinin toplamıdır. İskele Yolu ile Donanma arasındaki toplam yaklaşık 1.290 m’dir.

- Yalova yönü `1348494725 → 1348687013 → 579827755` yollarından oluşur. Üç referans düğümü son yol üzerinde sıralanır. İzmit yönü `579861508 → 114345535 → 1348687014 → 1348687015` yollarından oluşur. İki güzergâhta da ortak uç düğümleri, işaretli yönler ve araç erişim etiketleri kontrol edildi. `18505075` numaralı dönüş kısıtı Yalova yönündeki yan kola sola dönüşü yasaklar. D-130’da düz devam bu kısıttan etkilenmez.
- İskele Yolu’nda `1348494724` ve `1348494727` tek yönlü bağlantılardır. Belediye Önü’nde `579970635`, Donanma’da `149630492` iki yönlü yerel taşıt bağlantısı sağlar. Kavşak manevralarında bu yönler ve dönüş kısıtları geçerlidir.
- Sınır kutusu batı, güney, doğu ve kuzey sırasıyla `29.8115,40.7138,29.8330,40.7200` değerlerindedir. Yaklaşık 1,81 × 0,69 km’lik alan, her iki taşıt yönündeki giriş ve çıkış kesimlerini ve yakındaki yerel yolları kapsar. Seçilen D-130 kesimleri iki şeritli olarak etiketlenmiş. Bu geometri farklı yönlerdeki talebi artırma ve tek şerit kapasitesini azaltma deneylerini desteklemeye elverişlidir. Trafik etkisi bu aşamada ölçülmedi.

## OSM kaynağı ve yeniden indirme

- **Dosya** `simulation/network/kocaeli-golcuk-d130.osm`, API’den alınan özgün OSM XML 0.6. 1.893.674 bayt, 7.799 düğüm, 1.134 yol öğesi ve 14 ilişki.
- **Alınma zamanı** 10 Aralık 2026, 18.25.50 TSİ.
- **SHA-256** `4abc3557ea76a900b338fe75e490dfcc57fde044cab9ced546323509dc1f088a`
- **Atıf** © OpenStreetMap contributors. Veri ODbL 1.0 lisansı altındadır. [OpenStreetMap telif ve lisans bilgisi](https://www.openstreetmap.org/copyright)

Depodaki dosya doğrulamada kullanılan anlık görüntüdür. Aynı sınır kutusunun güncel verisini bir üst dizine indirmek için depo kökünden şu komutu çalıştırın. OSM güncellendikçe yeni kopyanın sağlama toplamı değişebilir.

```bash
curl --fail --location --output ../kocaeli-golcuk-d130-yeniden.osm \
  'https://api.openstreetmap.org/api/0.6/map?bbox=29.8115,40.7138,29.8330,40.7200'
```

Kaydedilen kopyayı doğrulamak için depo kökünde Python 3 standart kütüphanesi yeterlidir.

```bash
python3 -m json.tool config/project.json
sha256sum simulation/network/kocaeli-golcuk-d130.osm
python3 - <<'PY'
import json
from pathlib import Path
from xml.etree import ElementTree as ET

area = json.loads(Path('config/project.json').read_text(encoding='utf-8'))['simulation']['study_area']
osm = ET.parse(area['raw_osm_file']).getroot()
assert osm.tag == 'osm' and osm.get('version') == '0.6'
box = area['bounding_box']
bounds = osm.find('bounds')
for key, bound in [('west', 'minlon'), ('east', 'maxlon'), ('south', 'minlat'), ('north', 'maxlat')]:
    assert box[key] == float(bounds.get(bound))

nodes = {int(node.get('id')): node for node in osm.findall('node')}
ways = {int(way.get('id')): way for way in osm.findall('way')}
assert all(int(ref.get('ref')) in nodes for way in ways.values() for ref in way.findall('nd'))

def corridor(way_ids, westbound):
    chain = []
    for way_id in way_ids:
        way = ways[way_id]
        tags = {tag.get('k'): tag.get('v') for tag in way.findall('tag')}
        assert tags.get('ref') == 'D130-1' and tags.get('highway') == 'trunk'
        access = next((tags[key] for key in ('motorcar', 'motor_vehicle', 'vehicle', 'access') if key in tags), 'yes')
        assert access in {'yes', 'permissive', 'designated'}
        refs = [int(ref.get('ref')) for ref in way.findall('nd')]
        forward_is_west = float(nodes[refs[0]].get('lon')) > float(nodes[refs[-1]].get('lon'))
        use_forward = forward_is_west == westbound
        oneway = tags.get('oneway', 'no')
        assert oneway in ({'yes', 'true', '1', 'no'} if use_forward else {'-1', 'no'})
        if not use_forward:
            refs.reverse()
        if chain:
            assert chain[-1] == refs[0]
        chain.extend(refs[1:] if chain else refs)
    return chain

west = corridor(area['osm_corridor_way_ids'], westbound=True)
corridor([579861508, 114345535, 1348687014, 1348687015], westbound=False)
positions = []
for junction in area['intersections']:
    node = nodes[junction['osm_node_id']]
    assert node.find("tag[@k='highway'][@v='traffic_signals']") is not None
    lat, lon = float(node.get('lat')), float(node.get('lon'))
    assert (lat, lon) == (junction['latitude'], junction['longitude'])
    assert box['south'] <= lat <= box['north'] and box['west'] <= lon <= box['east']
    positions.append(west.index(junction['osm_node_id']))
assert len(set(positions)) == len(positions) >= 3 and positions == sorted(positions)
print('OSM XML, sınır kutusu, sinyal düğümleri ve iki yönlü koridor doğrulandı.')
PY
```

## Sınırlar

- Sahada sinyal fazı, manevra ve trafik hacmi ölçümü yapılmadı. Doğrulanan araç geçişleri OSM anlık görüntüsünde bulunur. OSM eksik veya güncel olmayan etiketler içerebilir.
- API, kutuyu kesen yolların kutu dışında kalan düğümlerini de döndürebilir. Bazı ilişki üyeleri kutu dışında kalabilir. Üç seçili sinyal ve aralarındaki batı yönlü D-130 kesimi kutunun içindedir.
- SUMO ağ dosyası ve trafik ışığı kimlikleri WP03’e kadar `null` olarak bekliyor. OSM sinyal düğümleri SUMO kimliği olarak kullanılmadı.
