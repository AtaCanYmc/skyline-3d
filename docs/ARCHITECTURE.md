# Mimari ve Veri Hattı

`skyline-3d` dört aşamalı bir veri ve geometri hattı izler. `mesh_horizon.py` `v0.2` kapsamında eklenecektir.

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
    OSM["Overpass API"] -->|"building way/relation"| Fetch["1. Veri Toplama: osm.py"]
    Fetch <-->|"JSON okuma/yazma"| Cache[("~/.cache/skyline-3d")]
    Fetch -->|"Ham OSM verisi"| Norm["2. Normalizasyon: normalize.py"]
    Norm -->|"UTM poligon + yükseklik"| Mesh["3. Geometri: mesh_blocks.py / mesh_horizon.py"]
    Mesh -->|"Manifold katı model"| Export["4. Doğrulama ve Çıktı: export.py"]
    Export -->|"is_watertight kontrolü"| Out(["STL / 3MF"])
```

## Aşamalar

### 1. Veri Toplama (`osm.py`)

- Overpass API üzerinden `way` ve `relation` tipindeki `building` verilerini çeker.
- Yanıtları `~/.cache/skyline-3d` dizininde önbellekler.
- Rate-limit yanıtlarını ve kısmi sonuçları yapılandırılmış log olarak kaydeder.

### 2. Normalizasyon (`normalize.py`)

- WGS84 koordinatlarını yerel metrik UTM projeksiyonuna çevirir.
- `min_wall_mm` eşiğinin altındaki ince kesitleri birleştirir veya filtreler.
- Bina yüksekliklerini aşağıdaki öncelik sırasıyla hesaplar:

| Öncelik | Kaynak Etiket | Hesaplama Kuralı |
| :--- | :--- | :--- |
| 1 | `height` | Metre cinsinden doğrudan sayısal değer kullanılır. |
| 2 | `building:levels` | Kat sayısı `3.2 m` sabit kat yüksekliği ile çarpılır. |
| 3 | Varsayılan | İki etiket de yoksa varsayılan kat yüksekliği uygulanır. |

### 3. Geometri Üretimi (`mesh_blocks.py`, `mesh_horizon.py`)

- 2D bina poligonlarını `shapely` `unary_union` işlemiyle temizler, çakışmaları çözer ve kaide geometrisine gömer.
- `blocks` modunda kaide üzerinde 2.5D kabartma bloklar üretir.
- `horizon` modunda seçilen `bearing` açısına dik izdüşüm üzerinden maksimum yükseklik zarfını çıkarır.
- Katı model birleştirme kararı [ADR-0001](adr/0001-geometry-engine.md) belgesinde detaylandırılmıştır.

### 4. Doğrulama ve Çıktı (`export.py`)

- Üretilen mesh üzerinde `is_watertight`, pozitif hacim ve minimum duvar kalınlığı doğrulaması çalıştırır.
- Doğrulamadan geçen modelleri `STL` ve `3MF` biçiminde diske yazar.
- İsteğe bağlı kuşbakışı SVG önizlemesi `preview.py` tarafından üretilir.
