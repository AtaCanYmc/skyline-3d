# Mimari ve Veri Hattı

`skyline-3d` doğrusal bir hattır: her aşama bir sonrakine değişmez bir veri yapısı veya mesh verir. Bu belge aşamaları ve birden fazla modülü ilgilendiren kuralları açıklar.

## Katmanlar

| Katman | Sorumluluk |
| :--- | :--- |
| `skyline_3d/core/` | Arayüzden bağımsız veri ve geometri hattı. Terminale yazmaz, argüman ayrıştırmaz. |
| `skyline_3d/cli.py` | Komut satırı argümanları, metin çıktısı ve çıkış kodları. |
| `skyline_3d/mcp.py` | Yapay zeka araçları için MCP sunucusu. İsteğe bağlı `mcp` paketini gerektirir. |

Bağımlılık yönü tektir: `cli.py` ve `mcp.py` yalnızca `core` paketini kullanır, birbirlerini içe aktarmaz. `core` da arayüzleri içe aktarmaz. İki arayüz de aynı işi `core/pipeline.py` içindeki `build_model()` ile yapar.

## Veri Akışı

```mermaid
flowchart LR
    OSM["Overpass API"] -->|"way / relation"| Fetch["1. Veri toplama: osm.py"]
    Fetch <-->|"JSON"| Cache[("~/.cache/skyline-3d")]
    Fetch -->|"WGS84 halkaları"| Norm["2. Normalizasyon: normalize.py"]
    Norm -->|"Baskı mm poligonları ve yükseklikler"| Mesh["3. Geometri: mesh_blocks.py"]
    Norm -.->|"--preview"| Preview["preview.py: SVG"]
    Mesh -->|"Katı model"| Export["4. Doğrulama ve çıktı: export.py"]
    Export --> Out(["STL / 3MF"])
```

## Aşamalar

### 1. Veri Toplama (`osm.py`)

- Overpass API'den `building` etiketli `way` ve `relation` kayıtlarını çeker. `--layers` ile su, park ve yol kayıtları da istenir.
- Bir bina ilişkisine ait `way` kayıtlarını atlar, böylece aynı bina iki kez üretilmez.
- Yanıtları sorgu metninin özetiyle önbelleğe alır. Sorgu değişirse eski kayıt kullanılmaz.
- `remark` içeren yanıtlar eksiktir ve önbelleğe yazılmaz.
- Önbellek kayıtlarının süresi dolmaz. Güncel veri için `--no-cache` kullanılır.

### 2. Normalizasyon (`normalize.py`)

Tüm 2D işlemler bu aşamadadır: UTM projeksiyonu, ölçekleme, kaide sınırına kırpma, ince kesit filtresi, yükseklik hesabı ve çakışma çözümü.

| Öncelik | Yükseklik kaynağı | Hesaplama kuralı |
| :--- | :--- | :--- |
| 1 | `height` | Metre veya fit değeri doğrudan kullanılır. |
| 2 | `building:levels` | Kat sayısı `3.2 m` ile çarpılır. |
| 3 | `--default-height-m` | İki etiket de kullanılamıyorsa uygulanır. Varsayılan `9 m`. |

Okunamayan veya pozitif olmayan bir değer bir sonraki kaynağa geçer.

### 3. Geometri Üretimi (`mesh_blocks.py`)

- Bina poligonlarını `manifold3d` ile katıya dönüştürür ve kaideyle birleştirir.
- `STL` çıktısında su ve yollar kaideye oyulur, parklar kabartılır.
- `3MF` ve `--layers` birlikte kullanılınca `base`, `water`, `roads`, `parks` ve `buildings` ayrı katılar olarak üretilir.
- Geometri motoru kararı [ADR-0001](adr/0001-geometry-engine.md) belgesindedir.

### 4. Doğrulama ve Çıktı (`export.py`)

- Modelin su geçirmez ve pozitif hacimli olduğunu doğrular, sonra diske yazar.
- `inspect` komutu aynı doğrulamayı var olan bir dosyada çalıştırır.

## Modüller Arası Kurallar

| Konu | Kural | Gerekçe |
| :--- | :--- | :--- |
| Birim ve orijin | `normalize.py` sonrasında her şey baskı milimetresidir. Orijin kaidenin köşesidir. | Ölçek tek yerde uygulanır. |
| Ölçek | `width_mm / (2 * radius_m)` | Kaide her zaman karedir. |
| Çakışma | Yüksek bina kalır, kısa binadan çıkarılır. Eşitlikte `osm_id` belirler. | Çıktı her çalıştırmada aynıdır. |
| Hesap ızgarası | Shapely işlemleri 1 mikronluk ızgarada (`GRID_MM`) yapılır. | Neredeyse çakışan kenarlarda `difference` hatalı sonuç verebilir. |
| Gömme payı | Binalar kaideye en çok `0.2 mm` gömülür. Toplam yükseklik değişmez. | Birleştirmede eş düzlemli yüzey oluşmaz. |
| Köşe birleştirme | Doğrulama, çakışan köşeler birleştirildikten sonra yapılır. | Bellekte kapalı görünen bir mesh, dosyadan okunduğunda açılabilir. |
| Dikiş genişliği | Sıkışan kenar kalırsa üretim `SEAMS_MM` içindeki sonraki değerle yinelenir. | Köşeden değen parçalar ayrılır. |
| Katmanlı `3MF` | Her nesne ayrı doğrulanır. | Komşu nesneler duvar paylaşır. |

## Hata Davranışı

`core/pipeline.py` içindeki `EXPECTED_ERRORS`, kullanıcıya mesaj olarak gösterilecek hataları listeler. CLI bunları `1` çıkış koduna, MCP sunucusu `ToolError` yanıtına çevirir. Bu listede olmayan bir istisna yazılım hatasıdır ve traceback ile görünür.

## Henüz Olmayanlar

`--mode horizon` bir yer tutucudur ve `2` koduyla çıkar. Bu modun `mesh_horizon.py` modülü henüz yazılmadı. Planı [yol haritasındadır](ROADMAP.md).
