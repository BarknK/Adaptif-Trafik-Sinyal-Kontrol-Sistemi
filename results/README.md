# Doğrulama sonuçları
Bu dizin, Gölcük D-130 simülasyonunun ön doğrulama kayıtlarını içerir.
## Kayıtlar
- `validation/wp06-seed42.json`: ilk sabit zamanlı doğrulama kaydı.
- `validation/wp06-r1-seed42.json`: revizyon sonrası sabit zamanlı doğrulama kaydı.
- `validation/donanma-probe-seed42.json`: Donanma kavşağına ait ilk kontrol kaydı.
- `validation/donanma-probe-r1-seed42.json`: revizyon sonrası araç hareketi denetimi.
## Kayıtların okunması
- `seed`: deneyin rastgelelik başlangıç değeri.
- `duration_s`: simülasyonun saniye cinsinden süresi.
- `step_s`: simülasyonun işlem adımı.
- `planned`: planlanan araç sayısı.
- `departed`: simülasyon ağına giriş yapan araç sayısı.
- `arrived`: rotasını tamamlayan araç sayısı.
- `remaining`: koşu sonunda ağda kalan araç sayısı.
- `teleports`: SUMO tarafından yer değiştirilmiş araç sayısı.
- `mean_waiting_s`: tamamlanan seyahatlerin ortalama bekleme süresi.
- `mean_travel_s`: tamamlanan seyahatlerin ortalama yolculuk süresi.
- `mean_trip_speed_kmh`: tamamlanan seyahatlerin ortalama hızı.
- `phase_or_program_mismatches`: sinyal programı veya faz uyuşmazlıkları.
- `route_disagreements`: beklenen rota ile gözlenen hareket arasındaki uyuşmazlıklar.
## Nihai deneyler
Ön doğrulama kayıtları 18 koşulu kapsayan nihai deney matrisinin yerine geçmez.
Nihai deney kanıtları için [experiments/evidence/wp22](../experiments/evidence/wp22) dizinine bakın.
Karşılaştırma tabloları ve görseller [proje raporunda](../docs/wp23/report.md) yer alır.
