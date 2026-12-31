# skyline-3d

![skyline-3d: OpenStreetMap verisinden 3D baskıya hazır şehir maketleri, Midtown Manhattan modeliyle](site/assets/social.png)

[![CI](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/skyline-3d?color=0f4a58)](https://pypi.org/project/skyline-3d/)
[![Lisans: MIT](https://img.shields.io/badge/lisans-MIT-0f4a58.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f4a58.svg)](pyproject.toml)
[![Dokümantasyon](https://img.shields.io/badge/dok%C3%BCmanlar-site-0f4a58.svg)](https://atacanymc.com.tr/skyline-3d/docs/)

[English](README.md) | **Türkçe** | [Web sitesi](https://atacanymc.com.tr/skyline-3d/) | [Dokümantasyon (İngilizce)](https://atacanymc.com.tr/skyline-3d/docs/)

`skyline-3d`, OpenStreetMap verisinden 3D baskıya hazır şehir maketi üretir. Bir yer adı veya koordinat ver; bu Python CLI ve kütüphanesi binaları, istersen sokak, su, park ve arazisiyle birlikte su geçirmez bir `STL` veya `3MF` dosyasına çevirir.

Banner'daki model şu komutla üretilir:

```bash
skyline-3d build --lat 40.7527 --lon -73.9772 --radius 350 --rotate 29 --layers --out manhattan.3mf
```

## Hızlı Başlangıç

Çoğu model için Python `3.11+` ve `2 GB` boş bellek yeterlidir.

```bash
pip install skyline-3d
skyline-3d new
```

`new` komutu yeri, boyutu ve yazıcını sorar, sonra modeli 3D önizlemesiyle üretir. Enter, önerilen değeri kabul eder. Komutu kendin de yazabilir veya [sitedeki formla](https://atacanymc.com.tr/skyline-3d/#builder) hazırlayabilirsin:

```bash
skyline-3d build --place "Galata Kulesi" --radius 250 --layers \
  --preview galata.html --out galata.3mf
```

Su geçirmez olmayan veya hacmi pozitif çıkmayan bir model varsayılan olarak yazılmaz. [Başlangıç kılavuzu (İngilizce)](docs/GETTING_STARTED.md) adımları anlatır ve ağ gerektirmeyen bir örnek içerir.

## Örnekler

Bütün görseller gerçek harita verisinden üretilen modelleri gösterir. Başlıklar, komutların bulunduğu İngilizce sayfaya gider.

| [Renkler ve katmanlar](docs/EXAMPLES.md#colors-and-layers) | [Kuleler](docs/EXAMPLES.md#building-parts-roofs-and-bridges) | [Çatılar ve köprüler](docs/EXAMPLES.md#building-parts-roofs-and-bridges) |
| :---: | :---: | :---: |
| ![Galata modelinin renkli katmanlı hali](docs/assets/galata-3mf.png) | ![Kademeli kuleleriyle Midtown Manhattan](docs/assets/manhattan-setbacks.png) | ![Çatısıyla Notre-Dame ve Seine üzerindeki köprüler](docs/assets/paris-bridges.png) |
| Sokak, su ve parklar kendi filamenti olan parçalardır. | Haritalanmış bina parçaları kademeli çıkar. | Haritalanmış çatılar şeklini alır. |

| [Arazi](docs/EXAMPLES.md#terrain) | [Rota ve bina](docs/EXAMPLES.md#your-place-route-and-landmark) | [İlçe veya ada](docs/EXAMPLES.md#a-district-as-the-base) |
| :---: | :---: | :---: |
| ![Sokakları yokuşu izleyen, tepesi üzerindeki Galata](docs/assets/galata-terrain.png) | ![Kırmızı yürüyüş rotası ve sarı Galata Kulesi olan, döndürülmüş Galata modeli](docs/assets/personal-route.png) | ![Sınırı boyunca kesilmiş İstanbul Bereketzade mahallesi](docs/assets/area-district.png) |
| `--terrain` zemini yükseklik verisinden kurar. | `--route` bir `GPX` dosyasını okur, `--highlight` bir binayı öne çıkarır. | `--area-name` sınırı kaide olarak kullanır. |

| [Ufuk çizgisi](docs/EXAMPLES.md#frame-label-and-skyline) | [Karolar](docs/EXAMPLES.md#large-models-in-tiles) | [Çerçeve ve yazı](docs/EXAMPLES.md#a-district-as-the-base) |
| :---: | :---: | :---: |
| ![Ortasında Galata Kulesi olan ufuk çizgisi silüeti](docs/assets/galata-horizon.png) | ![Birbirinden ayrılmış altı karodan oluşan Galata modeli](docs/assets/galata-tiles.png) | ![Çerçevesinde iki satır yazı, kuzey oku ve ölçek çubuğu olan yuvarlak Konak modeli](docs/assets/frame-marks.png) |
| `--mode horizon` şehrin silüetini üretir. | `--tiles auto` büyük modeli yazıcına sığdırır. | `--frame` yazı, kuzey ve ölçek için yer açar. |

## Kullanım Yolları

| Arayüz | Kurulum | Başlatma |
| :--- | :--- | :--- |
| [Komut satırı](docs/CLI.md) | `pip install skyline-3d` | `skyline-3d new` |
| [Harita sayfası ve HTTP API](docs/API.md) | `pip install "skyline-3d[api]"` | `skyline-3d-api`, sonra `http://localhost:8000` adresini aç |
| Yapay zeka araçları için [MCP sunucusu](docs/MCP.md) | `pip install "skyline-3d[mcp]"` | `skyline-3d-mcp`, istemcin başlatır |
| [Python kütüphanesi](docs/PYTHON.md) | `pip install skyline-3d` | `from skyline_3d.core import build_model` |

Hepsi kendi bilgisayarında çalışır ve aynı modelleri üretir. Hesap gerekmez.

![Galata haritası, alanı gösteren kare ve boyut ile katmanlar için form bulunan sayfa](docs/assets/map-page.jpg)

Harita sayfasında haritayı kare alanını kaplayana kadar sürükler, modeli üretir, döndürür ve indirirsin.

## Nasıl Çalışır

![İşlem hattı: OpenStreetMap, osm.py, normalize.py, mesh_blocks.py veya mesh_horizon.py, export.py, ardından STL veya 3MF](docs/assets/diagrams/pipeline.tr.svg)

Bina yüksekliği sırayla şu kaynaklardan okunur:

1. `height` etiketi, metre veya fit.
2. `building:levels` etiketi, kat başına `3.2 m`.
3. `--default-height-m` değeri.

`height` etiketi çatıyı içerir. `building:levels` kullanıldığında çatı üstüne eklenir. `gabled`, `hipped`, `pyramidal`, `dome` ve `skillion` çatılar desteklenir, diğer şekiller düz kalır.

`build` her çalıştığında varsayılan yükseklik kullanan binaların oranını yazar. Galata örneğinde bu oran `%98.7` olduğu için binaların çoğu aynı yüksekliktedir. `--vary-default-height` bu düz görünümü tahmini yüksekliklerle kırar. Modelde yüksekliği bilinen en az 20 bina varsa `--estimate-heights`, `9 m` yerine onların ortancasını kullanır. Oran bu binaları yine varsayılan sayar.

## Sınırlar

- **Deniz:** Deniz için kaideden geçen bir kıyı çizgisi gerekir. Tamamı açık denizde kalan kaide veya eksik kıyı çizgisi kuru kalır.
- **Arazi:** Yükseklik verisi `30 m` aralıklıdır, çatıları ve ağaçları da içerir. Yumuşatma bunların çoğunu, küçük yarma ve dolgularla birlikte siler. Ermenistan gibi verinin yayımlanmadığı yerlerde kaide düz kalır ve `build` bunu yazar.
- **Köprüler:** Köprü yüzeyi zemin hizasındadır, altı doludur.
- **Yazı:** Latin, Yunan ve Kiril harfleri, rakamlar ve yaygın noktalama işaretleri, büyük harfle yazılır. Diğer alfabeler reddedilir.
- **Kapsam dışı:** Doku kaplama, tarayıcı içi düzenleyici, ağaç, araç ve sokak mobilyası.
- **Baskı:** Dosyalar şimdiye kadar yalnızca Anycubic Slicer Next ile dilimlendi ve [tek bir şehir](docs/PRINTING.md#printed-example) basıldı. Küçük bir modelle başla.

## Dokümantasyon

[Doküman sitesinde](https://atacanymc.com.tr/skyline-3d/docs/) arama var; [`docs/`](docs) klasöründeki dosyaları gösterir. Kılavuzlar İngilizcedir.

- [Başlangıç](docs/GETTING_STARTED.md) ve [örnekler](docs/EXAMPLES.md)
- [Baskı kılavuzu](docs/PRINTING.md)
- Başvuru: [komut satırı](docs/CLI.md), [Python kütüphanesi](docs/PYTHON.md), [HTTP API](docs/API.md), [MCP sunucusu](docs/MCP.md), [yapay zeka skill'leri](docs/SKILLS.md)
- Proje: [mimari](docs/ARCHITECTURE.md), [yol haritası](docs/ROADMAP.md), [değişiklik günlüğü](CHANGELOG.md), [güvenlik politikası](SECURITY.md)

## Topluluk

Bu sayfaların dili İngilizcedir.

- Sorular için [Q&A](https://github.com/AtaCanYmc/skyline-3d/discussions/categories/q-a), modellerin ve baskıların için [Show and tell](https://github.com/AtaCanYmc/skyline-3d/discussions/categories/show-and-tell).
- Şehir tarifleri, dilimleyici sonuçları ve daha iyi harita verisi için ipuçları [wiki](https://github.com/AtaCanYmc/skyline-3d/wiki) sayfalarında.
- Hata ve özellik önerileri için [issues](https://github.com/AtaCanYmc/skyline-3d/issues/new/choose). Başlamak için [`help wanted`](https://github.com/AtaCanYmc/skyline-3d/labels/help%20wanted) etiketlilere bak.

## Geliştirme

| Komut | Yaptığı iş |
| :--- | :--- |
| `make setup` | `.venv` oluşturur, geliştirme bağımlılıklarını kurar. |
| `make ci` | Lint, biçim kontrolü, tip denetimi ve en az `%85` coverage ile testleri çalıştırır. |
| `make demo-layers` | Örnek veriden katmanlı `3MF` üretir ve denetler. |
| `make dist-check` | Paketi derler ve kurulan wheel'i dener. |
| `make site` | Web sitesini dokümanlarla birlikte derler ve sunar. |
| `make help` | Tüm hedefleri listeler. |

```text
.
├── bruno/                HTTP API için istekler
├── docs/                 kılavuzlar, mkdocs.yml ve docs-theme/ ile yayımlanır
├── plugins/              yapay zeka araçları için skill'ler
├── scripts/              web sitesi modellerini üreten betik
├── site/                 GitHub Pages sitesi
├── src/skyline_3d/
│   ├── cli.py            komut satırı arayüzü
│   ├── recipe.py         CLI için TOML tarifleri
│   ├── wizard.py         skyline-3d new komutunun soruları
│   ├── completion.py     kabuk tamamlama betikleri
│   ├── mcp.py            MCP sunucusu
│   ├── api.py            HTTP API
│   ├── worker.py         HTTP API süreçleri
│   └── core/             arayüzden bağımsız veri ve geometri hattı
└── tests/                çevrimdışı testler ve örnek veri
```

Katkı kuralları [CONTRIBUTING.md](CONTRIBUTING.md) dosyasındadır.

## Lisans ve Veri Atfı

Kod [MIT Lisansı](LICENSE) ile lisanslanmıştır.

Harita verisi [© OpenStreetMap katkıcıları](https://www.openstreetmap.org/copyright), [ODbL](https://opendatacommons.org/licenses/odbl/) lisanslıdır. Ürettiğin modeli veya görselini paylaşırken bu atfı ekle. Bu depodaki örnek modeller ve görseller de aynı veriden üretildi.

`--terrain` kullanan modeller ve görseller şu atfı da ister: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved".

Web sitesindeki Archivo yazı tipi [SIL Open Font License](site/assets/fonts/LICENSE) ile dağıtılır.
