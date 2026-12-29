# skyline-3d

[![CI](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml)

Seçilen enlem ve boylam etrafındaki OpenStreetMap bina verilerinden, arazi topografyası yerine şehir silueti ve bina kabartması odaklı 3D baskıya hazır `STL` ve `3MF` modelleri üreten Python CLI ve kütüphanesi.

## İçindekiler

- [Hedef](#hedef)
- [Kurulum](#kurulum)
- [CLI Kullanımı](#cli-kullanımı)
- [Çıktı Modları](#çıktı-modları)
- [Kapsam Dışı](#kapsam-dışı)
- [Depo Yapısı](#depo-yapısı)
- [Dokümantasyon](#dokümantasyon)
- [Lisans](#lisans)

## Hedef

- Tek komutla koordinat, yarıçap ve bakış açısından su geçirmez manifold baskı dosyası üretmek.
- DEM ve yükseklik haritaları yerine bina ayak izi, kat sayısı ve yükseklik etiketlerini öne çıkarmak.
- Slicer onarımı gerektirmeyen, pozitif hacimli ve minimum duvar kalınlığı doğrulanmış geometri çıktısı vermek.

## Kurulum

Python `3.11+` gereklidir.

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## CLI Kullanımı

```bash
skyline-3d build \
  --lat 38.4237 --lon 27.1428 \
  --radius 500 \
  --mode blocks \
  --width-mm 160 \
  --base-mm 2.5 \
  --out konak-blocks.stl
```

Çevrimdışı örnek veri ile hızlı test:

```bash
skyline-3d build \
  --lat 38.4237 --lon 27.1428 \
  --radius 200 \
  --mode blocks \
  --width-mm 160 \
  --base-mm 2.5 \
  --input-osm tests/fixtures/sample_overpass.json \
  --out konak-blocks.stl

skyline-3d inspect konak-blocks.stl
```

| Bayrak | Açıklama | Varsayılan |
| :--- | :--- | :--- |
| `--lat` | Merkez nokta enlemi, WGS84 derece. | Zorunlu |
| `--lon` | Merkez nokta boylamı, WGS84 derece. | Zorunlu |
| `--radius` | Veri toplama yarıçapı, metre. | `500` |
| `--mode` | Geometri üretim modu: `blocks` veya `horizon`. | `blocks` |
| `--width-mm` | Baskı tabanı hedef genişliği, milimetre. | `160` |
| `--base-mm` | Kaide kalınlığı, milimetre. | `2.5` |
| `--min-wall-mm` | Minimum kesit kalınlığı filtresi, milimetre. | `0.8` |
| `--z-scale` | Dikey ölçek çarpanı. | `1.0` |
| `--layers` | Su, park ve yol katmanlarını ekler (STL oyuk/kabartma, 3MF çoklu nesne). | Kapalı |
| `--preview` | Kuşbakışı 2D SVG doğrulama önizlemesi yazar. | Yok |
| `--input-osm` | Ağ isteği yerine yerel Overpass JSON dosyası okur. | Yok |
| `--out` | Çıktı dosya yolu: `.stl` veya `.3mf`. | Zorunlu |

## Çıktı Modları

| Mod | Açıklama | Durum |
| :--- | :--- | :--- |
| `blocks` | Kaide üzerinde 2.5D kabartma şehir blokları üretir. | `v0.1` |
| `horizon` | Belirli bir `bearing` bakış açısı için en yüksek yapı zarfından siluet şeridi üretir. | `v0.2` |

## Kapsam Dışı

Aşağıdaki kalemler `v0.1` kapsamı dışındadır:

- Fotogerçekçi doku, materyal kaplama veya oyun motoru dışa aktarımı.
- Canlı tarayıcı düzenleyici.
- Ağaç, araç veya geçici sokak mobilyası modelleme.

## Depo Yapısı

```text
.
├── .github/
│   ├── CODEOWNERS
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.yml
│   │   ├── config.yaml
│   │   └── feature_request.yml
│   ├── PULL_REQUEST_TEMPLATE/
│   │   └── pull_request_template.md
│   ├── dependabot.yml
│   └── workflows/
│       └── ci.yml
├── docs/
│   ├── ARCHITECTURE.md
│   ├── PRINTING.md
│   ├── ROADMAP.md
│   └── adr/
│       └── 0001-geometry-engine.md
├── src/
│   └── skyline_3d/
│       ├── __init__.py
│       ├── cli.py
│       ├── export.py
│       ├── mesh_blocks.py
│       ├── normalize.py
│       └── osm.py
├── tests/
│   ├── fixtures/
│   │   └── sample_overpass.json
│   ├── test_mesh_and_cli.py
│   ├── test_normalize.py
│   └── test_osm.py
├── CONTRIBUTING.md
├── LICENSE
├── README.md
├── SECURITY.md
└── pyproject.toml
```

## Dokümantasyon

- [Mimari ve Veri Hattı](docs/ARCHITECTURE.md)
- [ADR-0001: Manifold Geometri ve Boolean Birleştirme](docs/adr/0001-geometry-engine.md)
- [3D Baskı Kılavuzu](docs/PRINTING.md)
- [Yol Haritası](docs/ROADMAP.md)
- [Katkıda Bulunma Rehberi](CONTRIBUTING.md)
- [Güvenlik Politikası](SECURITY.md)

## Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.
