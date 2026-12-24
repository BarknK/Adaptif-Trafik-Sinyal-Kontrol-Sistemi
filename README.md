# Gölcük D-130 adaptif trafik sinyal kontrolü

İskele Yolu, Belediye Önü ve Donanma kavşaklarında sabit ve eşik tabanlı kontrol karşılaştırıldı. Üç senaryo, üç tohum ve iki kontrol modu toplam 18 koşu oluşturur. Önceki sürümün entegrasyon denetimleri ve deneylerin özgün ölçümleri korunur.

[Deney protokolü ve ham dosyaları açma](docs/MATCHED_EXPERIMENTS.md) · [Docker Compose ile çalıştırma](docs/COMPOSE_STACK.md)

## Çevrimdışı kontrol

Proje kökünde Python 3.12 ile çalıştırın. Windows PowerShell için aşağıdaki komutta `python` yerine `py -3.12` yazabilirsiniz.

```bash
python -m experiments.verify_matrix experiments/evidence/wp22
```

Doğrulama 18 koşu ve 9 karşılaştırma çifti döndürür. Yeni simülasyon başlatmaz. Canlı Docker ve Grafana kontrolleri için [test adımlarını](docs/COMPOSE_STACK.md) izleyin.

## Proje belgeleri

- [Mimari](docs/ARCHITECTURE.md) · [Üç kavşak ve harita](docs/STUDY_AREA.md) · [Senaryolar](docs/TRAFFIC_SCENARIOS.md)
- [Akış analizi](docs/WINDOW_METRICS.md) · [Yoğunluk](docs/CONGESTION.md) · [Karar](docs/DECISION_ENGINE.md) · [Uygulama](docs/ADAPTIVE_ACTUATION.md)
- [Grafana](docs/GRAFANA_DASHBOARD.md) · [Entegrasyon testleri](docs/INTEGRATION_MATRIX.md) · [Tüm aşamalar](docs/PROGRESS.md)

Harita verisi © OpenStreetMap contributors, ODbL 1.0. [Atıf ve lisans](https://www.openstreetmap.org/copyright)
