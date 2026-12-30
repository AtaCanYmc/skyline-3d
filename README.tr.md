# skyline-3d

![skyline-3d: OpenStreetMap verisinden 3D baskıya hazır şehir maketleri, Midtown Manhattan modeliyle](site/assets/social.png)

[![CI](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml/badge.svg)](https://github.com/AtaCanYmc/skyline-3d/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/skyline-3d?color=0f4a58)](https://pypi.org/project/skyline-3d/)
[![Lisans: MIT](https://img.shields.io/badge/lisans-MIT-0f4a58.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f4a58.svg)](pyproject.toml)

[English](README.md) | **Türkçe** | [Web sitesi](https://atacanymc.com.tr/skyline-3d/)

`skyline-3d`, OpenStreetMap verisinden 3D baskıya hazır şehir maketi üretir. Bir yer adı veya koordinat ver; bu Python CLI ve kütüphanesi binaları, istersen sokak, su, park ve arazisiyle birlikte su geçirmez bir `STL` veya `3MF` dosyasına çevirir.

Banner'daki model şu komutla üretilir:

```bash
skyline-3d build --lat 40.7527 --lon -73.9772 --radius 350 --rotate 29 --layers --out manhattan.3mf
```

## İçindekiler

- [Hızlı Başlangıç](#hızlı-başlangıç)
- [Neler Üretir](#neler-üretir)
- [CLI Kullanımı](#cli-kullanımı)
- [Python Kütüphanesi](#python-kütüphanesi)
- [MCP Sunucusu](#mcp-sunucusu)
- [HTTP API](#http-api)
- [Nasıl Çalışır](#nasıl-çalışır)
- [Sınırlar](#sınırlar)
- [Geliştirme](#geliştirme)
- [Dokümantasyon](#dokümantasyon)
- [Lisans ve Veri Atfı](#lisans-ve-veri-atfı)

## Hızlı Başlangıç

Çoğu model için Python `3.11+` ve `2 GB` boş bellek yeterlidir. Ayrıntılar için [sistem gereksinimlerine (İngilizce)](docs/CLI.md#system-requirements) bak.

```bash
pip install skyline-3d
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 250 --out galata.stl
```

Bayrak seçmek yerine birkaç soruyu da yanıtlayabilirsin. Enter, önerilen değeri kabul eder:

```bash
skyline-3d new
```

[Sitedeki form](https://atacanymc.com.tr/skyline-3d/#builder) komutu tarayıcıda hazırlar. `skyline-3d new` ise yeri bulur, bulunduğun klasöre bir [tarif](#tarifler-ve-toplu-üretim) yazar ve modeli 3D önizlemesiyle üretir.

Kaynak koddan çalışmak için:

```bash
git clone https://github.com/AtaCanYmc/skyline-3d.git
cd skyline-3d
python -m venv .venv
source .venv/bin/activate
pip install -e .
```

Depo klasöründe, ağ isteği atmadan örnek veriyle dene:

```bash
skyline-3d build \
  --lat 38.4237 --lon 27.1428 --radius 200 \
  --input-osm tests/fixtures/sample_overpass.json \
  --out deneme.stl

skyline-3d inspect deneme.stl
```

`inspect` komutu şu raporu yazar:

```text
Path:       deneme.stl
Watertight: True
Volume:     69131.53 mm^3
Extents:    160.00 x 160.00 x 12.10 mm
Triangles:  96
Vertices:   50
Thin wall:  4.90 mm at x 88.4, y 63.1, z 8.9
Levels:     2.50 mm
```

## Neler Üretir

| `3MF` ve `--layers` | `STL` ve `--layers` |
| :---: | :---: |
| ![Galata modelinin renkli katmanlı hali](docs/assets/galata-3mf.png) | ![Galata modelinin tek renkli hali](docs/assets/galata-stl.png) |
| Kaide, su, yol, park ve bina tek nesnenin ayrı parçalarıdır. Her birinin rengi ve filament numarası vardır. | Tek parça katı model. Su ve yollar oyuk, parklar kabartmadır. |

- `--layers` verilmezse model yalnızca kaide ve binalardan oluşur.
- Açık kenarı olan veya hacmi pozitif olmayan bir model varsayılan olarak yazılmaz.

### Çerçeve, Yazı ve Ufuk Çizgisi

| `--frame --label` | `--mode horizon` |
| :---: | :---: |
| ![Körfez, koyu çerçeve ve kabartma yazılı Konak modeli](docs/assets/konak-frame.png) | ![Ortasında Galata Kulesi olan ufuk çizgisi silüeti](docs/assets/galata-horizon.png) |
| Çerçeve ve yazı, katmanlı `3MF` içinde ayrı parçalardır. | Şehrin tek yönden görünen en yüksek hattı, bir ayak üzerinde durur. |

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 300 --layers \
  --frame --label "Izmir 38.419N 27.129E" --out konak.3mf

skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 \
  --mode horizon --bearing 0 --z-scale 2 --layers --label "Istanbul" --out skyline.3mf
```

Ufuk çizgisinin yazısı, önündeki ayağın üzerinde durur. `--layers` ve `.3mf` ile silüet, ayak ve yazı kendi rengi olan ayrı parçalar olur; ayak `frame` rengini kullanır.

Görsellerde ayrıca `--vary-default-height` kullanıldı ve web sitesi görüntüleyicisinin renkleri var. Dosyanın kendisi `--palette` renklerini taşır. Duvar için `--shape circle --frame --wall-mount --base-mm 5` bayraklarını birleştir.

### Sokaklar, Meydanlar ve Raylar

![Hackescher Markt, geniş caddeler ve Spree üzerindeki köprülerle Berlin Mitte](docs/assets/mitte-streets.png)

`roads` katmanı yaşam sokaklarına kadar bütün sokakları, yaya sokaklarını ve meydanları, yüzeydeki tren ve tramvay hatlarını içerir. Meydandaki çimler, havuzlar ve binalar görünür kalır. Tüneller, patikalar ve bisiklet yolları çizilmez. Aralarındaki zemin basılamayacak kadar yakın olan ray ve şeritler birleştirilir.

### Bina Parçaları, Çatılar ve Köprüler

| Manhattan | Île de la Cité, Paris |
| :---: | :---: |
| ![Kademeli kuleleriyle Midtown Manhattan](docs/assets/manhattan-setbacks.png) | ![Çatısıyla Notre-Dame ve Seine üzerindeki köprüler](docs/assets/paris-bridges.png) |
| `building:part` öğeleri haritalanmış kuleler kademeli çıkar. | Haritalanmış çatılar şeklini alır. Köprüler ve iskeleler suyun üzerinden geçer. |

Bunun için bayrak gerekmez, ama sonuç haritaya bağlıdır. Örneğin Galata'da hiç bina parçası yoktur. Çıkıntılı parçalar zemine kadar doldurulur, böylece model desteksiz basılır. Köprü ve iskeleler için `--layers` gerekir.

### Arazi

| `--terrain` | `--terrain --terrain-style steps` |
| :---: | :---: |
| ![Sokakları yokuşu izleyen, tepesi üzerindeki Galata](docs/assets/galata-terrain.png) | ![Basamaklı model olarak İzmir Kadifekale](docs/assets/kadifekale-steps.png) |
| Sokaklar ve parklar yokuşu izler, su düz kalır. | Katmanlı karton maket gibi düz basamaklar. |

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 --layers \
  --terrain --out galata-terrain.3mf

skyline-3d build --lat 38.4137 --lon 27.1445 --radius 500 --layers \
  --terrain --terrain-style steps --terrain-step-mm 2 --out kadifekale.3mf
```

Zemin, Copernicus GLO-30 yükseklik modelinden gelir. Galata'da yükseklik farkı `73 m`, bu modelde `14.6 mm` eder. Düz bir şehrin zeminini belirginleştirmek için `--terrain-scale 2` kullan. `--terrain`, `--mode horizon` ile de çalışır ve tepe silüetin parçası olur.

Arazili bir modeli paylaşırken şu atfı ekle: "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved".

### Senin Yerin, Rotan ve Binan

| `--route --highlight --rotate` | Aynı yürüyüş, `--palette night` ile |
| :---: | :---: |
| ![Kırmızı yürüyüş rotası ve sarı Galata Kulesi olan, döndürülmüş Galata modeli](docs/assets/personal-route.png) | ![Mavi rota ve sarı kuleyle koyu renkli Galata](docs/assets/personal-night.png) |
| Rota ve bina ayrı parçalardır, her birinin kendi rengi olabilir. | Hazır paletler dört filamenti aşmaz. |

```bash
skyline-3d build --place "Galata Tower" --radius 400 --layers --terrain \
  --rotate 20 --route walk.gpx --highlight way/23236783 \
  --palette "classic,route=#D9442E,highlight=#E0A43A" --out my-galata.3mf
```

- `--place` üretime başlamadan önce eşleşen yeri koordinatı ve OSM kimliğiyle yazar. Doğru yer olduğunu kontrol et.
- `--route` bir `GPX` dosyasındaki iz ve rotaları okur, zeminden `0.6 mm` yükseltir. Bina altında kalan bölümler görünmez, rota kaidenin kenarında kesilir.
- `--highlight` bir binanın OSM kimliğini alır. Kimliği `--place` yazar. [openstreetmap.org](https://www.openstreetmap.org/) üzerinde bir bina seçtiğinde adres çubuğunda da görünür. Ana bina seçilince bütün parçaları dahil olur.
- `--rotate` şehri saat yönünde döndürür, örneğin sokakları çerçeveye hizalamak için.

Görsellerdeki yürüyüş uydurmadır.

### Kaide Olarak Bir İlçe

| `--area` | `--sublabel --north-arrow --scale-bar` |
| :---: | :---: |
| ![Sınırı boyunca kesilmiş İstanbul Bereketzade mahallesi ve Galata Kulesi](docs/assets/area-district.png) | ![Çerçevesinde iki satır yazı, kuzey oku ve ölçek çubuğu olan yuvarlak Konak modeli](docs/assets/frame-marks.png) |
| Kaide bir ilçenin sınırını veya bir adanın kıyısını izler. | Çerçevede ikinci satıra, gerçek kuzeye ve ölçeğe yer var. |

```bash
skyline-3d build --area-name "Bereketzade, Istanbul" --layers --terrain \
  --frame --wall-mount --base-mm 5 --out district.3mf

skyline-3d build --lat 38.4189 --lon 27.1286 --radius 300 --layers --shape circle \
  --frame 10 --label "Konak" --sublabel "38.419N 27.129E" \
  --north-arrow --scale-bar --palette night --out konak-round.3mf
```

- `--area-name`, adı verilen ilçenin, mahallenin veya adanın sınırını OpenStreetMap'ten alır. Sınırı olan ve en az `100 m` genişlikteki ilk eşleşmeyi kullanır; tam adını, OSM kimliğini ve boyutunu üretimden önce yazar. Büyük ilçelerin indirilmesi ve üretilmesi dakikalar sürer.
- `--area`, WGS84 koordinatlı bir `GeoJSON` dosyasındaki poligonları okur. Poligonu [geojson.io](https://geojson.io/) üzerinde çizebilir veya bir sınırı [Overpass Turbo](https://overpass-turbo.eu/) ile dışa aktarabilirsin.
- Merkezi ve ölçeği alan belirler. `--width-mm` alanın uzun kenarıdır, alan en çok `40 km` genişliğinde olabilir.
- Birbirine değen poligonlar birleşir. Ayrı parçalardan yalnızca en büyüğü kullanılır, delikler doldurulur. Modelde `2 mm`den ince kalan boyunlar çıkarılır.
- Alanın çevresindeki çerçeve düz duvarlıdır ve yazı taşımaz.

### Karolara Bölünmüş Büyük Modeller

![Birbirinden ayrılmış altı karodan oluşan Galata modeli](docs/assets/galata-tiles.png)

```bash
skyline-3d build --lat 41.0256 --lon 28.9742 --radius 400 --layers --terrain \
  --width-mm 360 --base-mm 6 --frame 10 --label "Galata" \
  --tiles 2x3 --tile-holes 1.9x6 --out galata.3mf
```

- `--tiles 2x3` biten modeli 2 sütun ve 3 satıra böler, karo başına bir dosya yazar: `galata-r1c1.3mf` sol üst karodur. Binalar, sokaklar ve yokuşlar komşu karoda basamaksız devam eder.
- `--tiles auto --bed 220x220x250`, çerçeve dahil yazıcıya sığan en az sayıda karoyu seçer. Bütün olarak sığan model tek dosyaya yazılır.
- `--width-mm`, çerçeve hariç bütün karoların toplam genişliğidir.
- Yazı ile ok ve ölçek çubuğu, tek karoda kalmak için çerçeve boyunca kayar. Karodan uzun yazı ortada kalır ve kesilir, `build` bunu yazar.
- `--tile-holes` ortak kenarların her birine iki delik açar. `1.9x6` pim olarak `1.75 mm` filament parçalarına, `6.2x2.2` ise `6 x 2 mm` mıknatıslara uyar. Kaide, delik çapından `2.2 mm` daha kalın olmalıdır.
- Önizleme modelin tamamını gösterir.

### Çok Renkli Yazıcı Olmadan Renk

```bash
skyline-3d build --lat 38.4189 --lon 27.1286 --radius 250 --layers \
  --inlay-gap-mm 0.15 --out konak.stl
```

- `konak.stl` yuvaları olan şehirdir. `konak-water.stl`, `konak-parks.stl` ve `konak-roads.stl` kendi renginde basılıp yuvalara bastırılacak düz parçaları içerir.
- `--inlay-gap-mm` parçanın her yanındaki boşluktur. `0.15` henüz baskıda denenmemiş bir başlangıç değeridir, önce küçük bir parçayla dene.
- `0.8 mm`den dar şeritler ve `10 mm²`den küçük parçalar kaidede kalır.
- En az `2 mm` kalınlığında düz kaide ister, `--terrain`, `--tiles` ve `--highlight` ile çalışmaz.

### Tarifler ve Toplu Üretim

Bir modelin seçeneklerini `TOML` dosyasında sakla. Anahtarlar, baştaki çizgiler olmadan bayrakların adlarıdır:

```toml
# konak.toml
lat = 38.4189
lon = 27.1286
radius = 300
layers = true
frame = 10
label = "Konak"
north-arrow = true
out = "out/konak.3mf"
```

```bash
skyline-3d build --config konak.toml
skyline-3d build --config konak.toml --palette night --out out/konak-night.3mf
skyline-3d batch konak.toml galata.toml
```

- Komut satırındaki bayraklar tariften önceliklidir. Açık bir seçenek kapatılabilir, örneğin `--no-layers` ile.
- Tarifteki yollar tarif dosyasına göredir.
- Harita her gün değişir. İlk üretimin harita, yükseklik ve yer verisini saklamak için `data = "konak-data.json"` ekle. Sonraki üretimler bu dosyayı kullanır, ağ gerektirmez ve aynı `skyline-3d` sürümüyle aynı modeli verir.
- `batch`, biri başarısız olsa da bütün tarifleri üretir ve özetle biter. Herhangi biri başarısızsa çıkış kodu `1` olur.
- `TOML` için JSON şemasını destekleyen editörler, örneğin Even Better TOML eklentili VS Code, şu satırla başlayan tarifi tamamlar ve denetler:

```toml
#:schema https://atacanymc.com.tr/skyline-3d/recipe.schema.json
```

### Hızlı Kontrol

`--dry-run` bütün seçenekleri ilk indirmeden önce denetler. Sonra ölçeği, boyutu, karoları, bina sayısını ve varsayılan yükseklik oranını yazar. Harita verisini indirir, ama model veya önizleme yazmaz:

```bash
skyline-3d build --place "Galata Tower" --layers --tiles auto --bed 180x180x180 --out galata.3mf --dry-run
```

Üretim terminalde çalışırken o anki adım ve geçen süre hata akışında görünür. `--quiet` bunları gizler. Dosyaya veya başka bir programa giden çıktıda hiç yer almazlar.

### Önizleme ve Baskı Kontrolleri

| `--preview city.html` | `--preview city.png` |
| :---: | :---: |
| ![Konak'ın 3D modeli, parça anahtarları, palet menüsü ve baskı katmanı sürgüsü olan tarayıcı sayfası](docs/assets/preview-html.png) | ![Tepesi üzerindeki Galata'nın gölgeli görseli](docs/assets/preview-png.png) |
| Güncel bir tarayıcıda ağ bağlantısı olmadan açılan tek dosya. Modeli çevir, yakınlaştır, baskı katmanlarında gezin, parçaları gizle ve paletleri dene. | `--palette` renkleriyle `1600 x 1200` görsel. |

- `.html` sayfa kaç binanın haritada yükseklik bilgisi olmadığını yazar ve bunları işaretleyebilir.
- `--preview city.svg` kuşbakışı plan çizer. Yüksekliği etiketten gelen binalar bu çizimde mavidir.
- `inspect` her parçanın hacmini, en ince duvarı ve filament değişimine uygun düz seviyeleri yazar. Boyutu yazıcınla karşılaştırmak için `--bed 220x220x250` ekle.
- `--engrave-credit` harita atfını, ölçeği ve koordinatları alt yüzeye kazır. Böylece bilgi nesneyle birlikte kalır.

## CLI Kullanımı

[Komut satırı kılavuzu (İngilizce)](docs/CLI.md) seçenekleri gruplar halinde, birlikte çalışan seçenekleri, çıktıyı ve tarifleri anlatır.

### `skyline-3d build`

| Bayrak | Açıklama | Varsayılan |
| :--- | :--- | :--- |
| `--config` | Aşağıdaki seçenekleri içerebilen `TOML` tarifi. Bayraklar tariften önceliklidir. | Yok |
| `--dry-run` | Seçenekleri ve harita verisini denetler, modelin boyutunu yazar. Model veya önizleme yazmaz. | Kapalı |
| `-q`, `--quiet` | Terminaldeki ilerleme bilgisini gizler. | Kapalı |
| `--lat` | Merkez nokta enlemi, WGS84 derece. | `--place`, `--area` veya `--area-name` yoksa zorunlu |
| `--lon` | Merkez nokta boylamı, WGS84 derece. | `--place`, `--area` veya `--area-name` yoksa zorunlu |
| `--place` | `--lat` ve `--lon` yerine merkez olarak kullanılacak yer adı. | Yok |
| `--area` | Poligonu kaidenin dış hattı olacak `GeoJSON` dosyası. `--lat`, `--lon`, `--place`, `--radius` ve `--shape` yerine geçer. | Yok |
| `--area-name` | Sınırı kaidenin dış hattı olacak ilçe veya ada adı. `--area` ile aynı bayrakların yerine geçer. | Yok |
| `--geocoder-url` | `--place` ve `--area-name` için Nominatim arama adresi. | Herkese açık OpenStreetMap sunucusu |
| `--out` | Çıktı dosya yolu: `.stl` veya `.3mf`. | Zorunlu |
| `--radius` | Kare alanın yarım kenar uzunluğu, metre. | `500` |
| `--width-mm` | Kaidenin kenar uzunluğu, milimetre. | `160` |
| `--base-mm` | Kaide kalınlığı, milimetre. | `2.5` |
| `--min-wall-mm` | Bundan ince bina kesitleri elenir, milimetre. | `0.8` |
| `--z-scale` | Dikey ölçek çarpanı. | `1.0` |
| `--default-height-m` | Yükseklik etiketi olmayan binalara verilen yükseklik, metre. | `9.0` |
| `--estimate-heights` | Yüksekliği olmayan binalara, alandaki bilinen yüksekliklerin ortancasını verir. En az 20 bilinen yükseklik gerekir. | Kapalı |
| `--vary-default-height` | Varsayılan yükseklikleri bina başına en çok %20 değiştirir. Etiketli yükseklikler korunur. | Kapalı |
| `--min-tower-mm` | Etiketi `15 m` veya üzeri olan ve bundan dar kalan kuleleri genişletir, milimetre. `0` kapalıdır. | `0` |
| `--layers` | Deniz, su ve parkları, meydan ve raylarla birlikte yolları ekler. | Kapalı |
| `--palette` | Katmanlı `3MF` renkleri: `classic`, `night`, `terracotta` veya `night,water=#0F5C78` gibi çiftler. | `classic` |
| `--rotate` | Şehri kaide üzerinde saat yönünde döndürür, derece. | `0` |
| `--route` | İzleri ve rotaları zeminde kabartılacak `GPX` dosyası. | Yok |
| `--route-mm` | Rotanın genişliği, milimetre, en az `0.4`. | `1.2` |
| `--highlight` | Ayrı parça olacak binanın OSM kimliği, örneğin `way/123`. Tekrarlanabilir. `--layers` ve `.3mf` gerektirir. | Yok |
| `--tiles` | Modeli `SÜTUNxSATIR` karoya böler, en çok `10x10`, karo başına bir dosya yazar. `auto`, karoları `--bed` ölçüsüne göre seçer. | Yok |
| `--bed` | `--tiles auto` için yazıcı ölçüsü, milimetre, örneğin `220x220x250`. | Yok |
| `--tile-holes` | Karolar arasında pim veya mıknatıs delikleri, milimetre olarak `ÇAPxDERİNLİK`. `--tiles` gerektirir. | Yok |
| `--inlay-gap-mm` | Su, park, yol ve rotayı kaideye bastırılacak ayrı parçalar olarak yazar. Değer, parçaların çevresindeki boşluktur, `0.05` ile `1` mm arası. `--layers` gerektirir. `0` kapalıdır. | `0` |
| `--shape` | Kaide şekli: `square`, `circle` veya `octagon`. | `square` |
| `--frame` | Kaidenin çevresine pahlı çerçeve ekler. `2` ile `30` mm arası genişlik alır, değer verilmezse `5`. | Kapalı |
| `--label` | Çerçevenin alt şeridine (`--frame` gerektirir) veya `horizon` ayağına kabartma yazı. | Yok |
| `--sublabel` | `--label` altında daha küçük ikinci satır. `--frame 9` veya üzeri gerektirir. | Yok |
| `--north-arrow` | Çerçevenin üst şeridinde gerçek kuzeyi gösteren kabartma ok. `--frame 5` veya üzeri gerektirir. | Kapalı |
| `--scale-bar` | Çerçevenin üst şeridinde kabartma ölçek çubuğu. `--frame 5` veya üzeri gerektirir. | Kapalı |
| `--wall-mount` | Arkaya askı deliği açar. `--base-mm 5` veya üzeri gerektirir. | Kapalı |
| `--terrain` | Düz kaide yerine zemini yükseklik verisinden biçimlendirir. | Kapalı |
| `--terrain-scale` | Yalnızca zemin için ek dikey ölçek. `--z-scale` ile çarpılır. | `1.0` |
| `--terrain-style` | `smooth` eğimler veya düz `steps` basamakları. | `smooth` |
| `--terrain-step-mm` | Bir basamağın yüksekliği, milimetre, en az `0.2`. | `1.0` |
| `--engrave-credit` | Harita atfını, ölçeği ve koordinatları alt yüzeye kazır. `--base-mm 1.5` veya üzeri gerektirir. | Kapalı |
| `--preview` | Önizleme yolu: `.html` sayfa, `.png` görsel veya `.svg` plan. | Yok |
| `--data` | İndirilen veriyi saklayan `JSON` dosyası. Sonraki üretimler onu okur, ağ gerekmez. | Yok |
| `--input-osm` | Ağ isteği yerine yerel Overpass JSON dosyası okur. | Yok |
| `--cache-dir` | Harita ve yükseklik verisi için önbellek dizini. | `~/.cache/skyline-3d` |
| `--no-cache` | Önbelleği atlar ve güncel veri ister. | Kapalı |
| `--allow-non-manifold` | Doğrulamadan geçmeyen modeli de yazar. | Kapalı |
| `--mode` | Şehir kaidesi için `blocks`, ufuk çizgisi silüeti için `horizon`. | `blocks` |
| `--bearing` | `horizon` bakış yönü, kuzeyden saat yönünde derece. | `0` |
| `--depth-mm` | `horizon` silüetinin kalınlığı, milimetre. | `6` |

Ölçek `width_mm / (2 * radius)` ile hesaplanır. Yarıçapı büyütmek daha geniş bir alanı aynı kaideye sığdırır, binalar küçülür. Çerçeve `--width-mm` ölçüsünün dışına eklenir.

`horizon`; `--shape`, `--area`, `--area-name`, `--frame`, `--sublabel`, `--north-arrow`, `--scale-bar`, `--wall-mount`, `--engrave-credit`, `--rotate`, `--route`, `--highlight` ve `--tiles` ile birlikte kullanılamaz. `--tiles` ile `--wall-mount` da birlikte kullanılamaz.

### `skyline-3d new`

Yeri, boyutu, katmanları, araziyi, yazıyı ve yazıcıyı sorar, sonra bir tarif yazıp modeli üretir. Var olan dosyaların üzerine hiç yazmaz. `--quiet` ilerleme bilgisini gizler.

### `skyline-3d batch`

Bir veya daha fazla tarif dosyası alır: `skyline-3d batch a.toml b.toml`. Her tarifin kendi `out` değeri olmalıdır. `--quiet` ilerleme bilgisini gizler.

### `skyline-3d schema`

Tariflerin JSON şemasını yazar. Web sitesine erişemeyen editörler içindir.

### `skyline-3d completion`

`bash`, `zsh` veya `fish` için komutları, bayrakları ve seçenekleri tamamlayan bir betik yazar. Her yeni kabukta yüklenmesi için bu satırı `~/.zshrc` dosyasına, `compinit` satırından sonra ekle:

```bash
eval "$(skyline-3d completion zsh)"
```

`~/.bashrc` için `zsh` yerine `bash` yaz. Fish için çıktıyı `~/.config/fish/completions/skyline-3d.fish` olarak kaydet.

### `skyline-3d inspect`

| Bayrak | Açıklama |
| :--- | :--- |
| `--json` | Raporu JSON olarak yazar. |
| `--bed` | Boyutu yazıcıyla karşılaştırır, örneğin `220x220x250` milimetre. |
| `--allow-non-manifold` | Model su geçirmez olmasa da `0` koduyla çıkar. |

Çıkış kodları: `0` başarı, `1` veri veya geometri hatası, `2` geçersiz kullanım.

## Python Kütüphanesi

CLI ile aynı hat `skyline_3d.core` üzerinden çağrılır:

```python
from pathlib import Path

from skyline_3d.core import build_model

result = build_model(
    38.4237,
    27.1428,
    Path("deneme.3mf"),
    radius_m=200,
    layers=True,
    input_osm=Path("tests/fixtures/sample_overpass.json"),
)
print(result.report.volume_mm3, result.default_height_percent)
```

İlgili seçenekler tek tek anahtar kelimeler yerine gruplar halinde verilebilir. Her alanın adı anahtar kelimesiyle aynıdır, iki biçim birlikte de kullanılabilir:

```python
from pathlib import Path

from skyline_3d.core import BuildingOptions, PlateOptions, TerrainOptions, build_model

result = build_model(
    41.0256,
    28.9742,
    Path("galata.3mf"),
    PlateOptions(frame_mm=5, label="Galata"),
    BuildingOptions(z_scale=1.2),
    TerrainOptions(),
    radius_m=250,
    layers=True,
)
```

| Grup | İçerik |
| :--- | :--- |
| `PlateOptions` | Boyut, şekil, çerçeve, yazı, duvar askısı ve kazınan atıf. |
| `BuildingOptions` | Dikey ölçek, varsayılan yükseklikler, duvar sınırları ve vurgulanan binalar. |
| `TerrainOptions` | Zeminin şekli. Verilmesi araziyi açar. |
| `SkylineOptions` | Bakış yönü ve kalınlık. Verilmesi `horizon` modunu seçer. |
| `TileOptions` | Karolar, yazıcı boyutu ve delikler. |
| `DataOptions` | Saklanan veri, yerel girdi dosyası ve önbellek. |

Paket tip bilgisi içerir, böylece editörler ve tip denetleyicileri bütün seçenekleri tanır.

`input_osm` verilmezse veri Overpass API'den alınır. Ana sunucu meşgulse aynı sorgu ikinci bir açık sunucuya, `overpass.private.coffee` adresine gider. `terrain=True` ile yükseklik blokları AWS üzerindeki herkese açık Copernicus deposundan gelir. `skyline-3d new`, `--place`, `--area-name`, `find_place()` ve `find_area()` yer adını herkese açık [Nominatim](https://operations.osmfoundation.org/policies/nominatim/) sunucusuna gönderir, saniyede en çok bir istek yapar ve cevabı önbelleğe alır. `GPX` dosyaları yalnızca yerelde okunur, hiçbir yere yüklenmez. Beklenen hatalar `skyline_3d.core.EXPECTED_ERRORS` içinde listelenir.

## MCP Sunucusu

Yapay zeka araçları modeli MCP üzerinden üretip denetleyebilir. Destek isteğe bağlı bir pakettir:

```bash
pip install "skyline-3d[mcp]"
```

MCP istemcisine eklenecek yapılandırma:

```json
{
  "mcpServers": {
    "skyline-3d": { "command": "/tam/yol/skyline-3d-mcp" }
  }
}
```

| Araç | Açıklama |
| :--- | :--- |
| `build_model` | Koordinattan veya adı verilen ilçeden `STL` veya `3MF` üretir. Var olan bir dosyanın üzerine yazmaz. |
| `find_place` | Yer adını arar, koordinatını ve OSM kimliğini döndürür. |
| `inspect_model` | Var olan bir dosyanın su geçirmezlik, hacim, boyut ve baskı bilgilerini döndürür. |

[MCP kılavuzu (İngilizce)](docs/MCP.md) yaygın istemcilerin kurulumunu, bütün parametreleri, sonuçları ve güvenliği anlatır.

## HTTP API

Başka programlar modeli HTTP üzerinden üretebilir. Destek isteğe bağlı bir pakettir:

```bash
pip install "skyline-3d[api]"
skyline-3d-api
```

Alanı haritadan seçmek, modeli üretmek, döndürmek ve indirmek için `http://localhost:8000` adresini aç. Sunucu oturum açma istemez.

Programlar da aynı adresi kullanır. Üretim arka planda bir iş olarak çalışır:

| İstek | Açıklama |
| :--- | :--- |
| `POST /models` | Seçenekleri denetler ve üretimi sıraya alır. |
| `GET /models/{id}` | Durumunu, dosyalarını ve ölçülerini döndürür. |
| `GET /models/{id}/files/{name}` | Bir dosyayı indirir. |
| `GET /places?name=` | Yer adını arar. |
| `POST /inspect` | `STL` veya `3MF` dosyasını denetler. |

Her üretim kendi sürecinde, süre ve bellek sınırıyla çalışır. [API kılavuzu (İngilizce)](docs/API.md) bütün seçenekleri, hataları ve sınırları, sunucunun [konteynerde](docs/API.md#run-it-in-a-container) nasıl çalıştırılacağını anlatır. [`bruno/`](bruno) klasöründe [Bruno](https://www.usebruno.com/) için hazır istekler var.

## Nasıl Çalışır

```mermaid
flowchart LR
    A["OpenStreetMap"] --> B["osm.py<br/>veri ve önbellek"]
    B --> C["normalize.py<br/>2D temizlik, ölçek, yükseklik"]
    C --> D["mesh_blocks.py / mesh_horizon.py<br/>katı model"]
    D --> E["export.py<br/>doğrulama"]
    E --> F["STL / 3MF"]
```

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

## Geliştirme

| Komut | Yaptığı iş |
| :--- | :--- |
| `make setup` | `.venv` oluşturur, geliştirme bağımlılıklarını kurar. |
| `make ci` | Lint, biçim kontrolü, tip denetimi ve en az `%85` coverage ile testleri çalıştırır. |
| `make demo-layers` | Örnek veriden katmanlı `3MF` üretir ve denetler. |
| `make dist-check` | Paketi derler ve kurulan wheel'i dener. |
| `make help` | Tüm hedefleri listeler. |

```text
.
├── bruno/                HTTP API için istekler
├── docs/                 mimari, baskı kılavuzu, yol haritası, ADR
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

## Dokümantasyon

Ayrıntılı dokümanlar İngilizcedir.

- [Komut Satırı Kılavuzu](docs/CLI.md)
- [MCP Sunucusu Kılavuzu](docs/MCP.md)
- [HTTP API Kılavuzu](docs/API.md)
- [Mimari ve Veri Hattı](docs/ARCHITECTURE.md)
- [3D Baskı Kılavuzu](docs/PRINTING.md)
- [Yol Haritası](docs/ROADMAP.md)
- [ADR-0001: Manifold Geometri ve Boolean Birleştirme](docs/adr/0001-geometry-engine.md)
- [ADR-0002: Eksik Bina Yükseklikleri İçin Kaynaklar](docs/adr/0002-building-height-sources.md)
- [Güvenlik Politikası](SECURITY.md)

## Lisans ve Veri Atfı

Kod [MIT Lisansı](LICENSE) ile lisanslanmıştır.

Harita verisi [© OpenStreetMap katkıcıları](https://www.openstreetmap.org/copyright), [ODbL](https://opendatacommons.org/licenses/odbl/) lisanslıdır. Ürettiğin modeli veya görselini paylaşırken bu atfı ekle. Bu depodaki örnek modeller ve görseller de aynı veriden üretildi. Arazili görseller ayrıca Copernicus yükseklik verisini kullanır, atfı [Arazi](#arazi) bölümündedir.

Web sitesindeki Archivo yazı tipi [SIL Open Font License](site/assets/fonts/LICENSE) ile dağıtılır.
