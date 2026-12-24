# SUMO simülasyon dosyaları
Bu dizin, Gölcük D-130 koridorunun yol ağı, rotaları ve senaryolarını içerir.
## Yol ağı
- `network/kocaeli-golcuk-d130.osm`: OpenStreetMap kaynak verisi.
- `network/kocaeli-golcuk-d130.net.xml`: SUMO tarafından kullanılan yol ağı.
- `network/osm-urban-speeds.typ.xml`: yol türleri için hız tanımları.
- `network/traffic-lights.add.xml`: ek trafik sinyal programları.
- `network/donanma-r1.nod.xml`: Donanma düğümlerinin birleştirilmesi.
- `network/donanma-r1.con.xml`: Donanma bağlantı tanımları.
- `network/donanma-r1.tll.xml`: sinyal bağlantı indekslerinin tanımı.
## Trafik talebi
- `routes/`: senaryo ve rastgele tohum bazında oluşturulan araç rotaları.
- `scenarios/traffic-demand.json`: trafik talebi ve akış yapılandırması.
- `normal`: temel trafik talebi senaryosu.
- `main_road_surge`: ana yol trafik talebinin artması.
- `side_road_surge`: Belediye Önü ve Donanma girişlerindeki talep artışı.
- Her senaryo için 42, 123 ve 456 tohumları kullanılır.
- Senaryolar 1800 saniye sürer ve simülasyon adımı 1 saniyedir.
- Ana yol yoğunluk artışı 600–1200. saniyelerde 2,5 kat olarak tanımlanır.
- Yan yol yoğunluk artışı aynı aralıkta 3 kat olarak tanımlanır.
## Senaryo dosyaları
- `scenarios/*.sumocfg`: SUMO ağ, rota ve zaman ayarlarını bir araya getirir.
- `scenarios/fixed-normal.add.xml`: temel sabit zamanlı sinyal programı.
- Simülasyonun kapsamı İskele Yolu, Belediye Önü ve Donanma kavşaklarıdır.
Çalıştırma ayrıntıları için [trafik senaryoları](../docs/TRAFFIC_SCENARIOS.md) belgesine bakın.
