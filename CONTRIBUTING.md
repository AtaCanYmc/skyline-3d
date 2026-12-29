# Katkıda Bulunma Rehberi

Bu belge `skyline-3d` geliştirme ortamı kurulumunu, kod standartlarını ve pull request sürecini tanımlar.

## Geliştirme Ortamı Kurulumu

Python `3.11+` gereklidir. Paket kodu `v0.1` ile eklendiğinde aşağıdaki kurulum adımları kullanılır:

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install
```

Windows ortamında sanal ortamı etkinleştirmek için `.venv\Scripts\activate` komutunu çalıştırın.

## Kod Kalitesi ve Testler

PR açmadan önce aşağıdaki kontrollerin hatasız geçmesi gerekir:

```bash
ruff check .
ruff format --check .
pytest
```

## Geometri ve Çıktı Kuralları

- Yeni mesh üretim veya birleştirme değişikliklerinde çıktının `is_watertight` olduğunu ve pozitif hacme sahip olduğunu doğrulayan bir birim testi ekleyin.
- Overpass API'ye gerçek ağ isteği atan testleri CI ortamında çalıştırmayın. `tests/fixtures/` altındaki örnek GeoJSON veya OSM yanıtlarını kullanın.
- CLI bayrağı eklerken veya değiştirirken `README.md` ve ilgili `docs/` dosyalarını güncelleyin.

## Branch ve Commit Standardı

Branch isimlendirme kuralları: `feat/...`, `fix/...`, `docs/...`, `refactor/...`.

Commit mesajları [Conventional Commits](https://www.conventionalcommits.org/) biçimine uymalıdır:

| Tip | Amaç | Örnek |
| :--- | :--- | :--- |
| `feat` | Yeni özellik veya mod | `feat(horizon): add bearing smoothing option` |
| `fix` | Hata düzeltmesi | `fix(normalize): handle missing building:levels tag gracefully` |
| `docs` | Dokümantasyon değişikliği | `docs: update printing layer height guidelines` |
| `refactor` | Davranış değiştirmeyen kod düzenlemesi | `refactor(osm): extract cache key builder` |
| `test` | Test ekleme veya güncelleme | `test(export): verify watertight stl output` |

## Pull Request Süreci

- Küçük ve tek bir amaca odaklanan PR'lar açın.
- Mesh çıktısını etkileyen değişikliklerde PR açıklamasına slicer ekran görüntüsü ve `skyline-3d inspect` çıktısı ekleyin. Desteklenen örnek slicer araçları: Anycubic Slicer Next, PrusaSlicer, OrcaSlicer.
- Tüm CI kontrolleri geçmeden merge yapılmaz.
