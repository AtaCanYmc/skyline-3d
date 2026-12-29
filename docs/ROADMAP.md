# Yol Haritası

Bu doküman `skyline-3d` projesinin `v0.1` ile `v0.3` arasındaki planlanan kilometre taşlarını listeler.

## v0.1: Çalışan CLI MVP (`blocks` Modu)

Hedef: Tek komutla koordinattan baskıya hazır, su geçirmez manifold şehir bloğu `STL` dosyası üretmek.

- [x] Overpass API istemcisi ve `~/.cache/skyline-3d` yerel disk önbelleği.
- [x] WGS84 koordinatlarından UTM metrik projeksiyon ve `shapely` tabanlı 2D poligon temizliği.
- [x] Yükseklik fallback hiyerarşisi: `height`, `building:levels * 3.2`, varsayılan yükseklik.
- [x] `manifold3d` ve `trimesh` ile kaide ve bina birleştirme, `STL` çıktısı.
- [x] `skyline-3d build` ve temel `skyline-3d inspect` komutları: hacim, bounding box, watertight kontrolü.
- [x] `pytest`, `ruff` ve temel GitHub Actions CI hattı.

## v0.2: `horizon` Modu, 3MF ve Baskı Kalitesi

Hedef: Tek yönlü ufuk çizgisi siluetleri ve çok renkli baskı desteği.

- [ ] `horizon` modu: Belirli bir `bearing` bakış açısı için maksimum yükseklik zarfından ekstrüde siluet.
- [ ] `3MF` dışa aktarım desteği: taban ve binaları ayrı nesne veya renk katmanı olarak işaretleme.
- [ ] `min_wall_mm` filtresi ve ince kule veya duvar güçlendirme seçenekleri.
- [ ] Kare ve dairesel kaide seçenekleri ile isteğe bağlı alt kabartma koordinat veya isim etiketi.
- [ ] PyPI yayını ve Release Please otomasyonu.

## v0.3: Konfigürasyon, Önizleme ve Otomasyon

Hedef: Tekrarlanabilir proje profilleri ve dış araçlarla entegrasyon.

- [ ] TOML tabanlı konfigürasyon dosyası desteği: `skyline-3d build --config izmir.toml`.
- [ ] Hafif 3B önizleme çıktısı: HTML veya SVG ve PNG kesit önizlemesi.
- [ ] İsteğe bağlı yol ve su yüzeyi katmanı: gölet, deniz, ana arter kabartması veya oyuğu.
- [x] MCP veya hafif HTTP sarmalayıcı ile yapay zeka araçlarından çağrılabilme.
