# ADR-0001: Manifold Geometri ve Boolean Birleştirme

| Alan | Değer |
| :--- | :--- |
| **Durum** | Kabul edildi, `v0.1` ile uygulandı |
| **Tarih** | 2026-12-29 |
| **Karar Sahibi** | AtaCanYmc |

## Bağlam

Çok sayıda bitişik veya çakışan bina poligonunu tek bir kaideyle birleştirirken klasik mesh boolean işlemleri açık kenar, kendi kendini kesen yüzey veya ters normaller üretebilir. Bu hatalar 3D baskı dilimleyicilerinde manuel onarım gerektirir veya baskı hatasına yol açar.

## Karar

1. 2D ayak izi temizliği ve çakışma çözümü `shapely` ile yapılır.
2. 3D katı birleştirme ve dışa aktarım hattında `manifold3d` tabanlı akışa öncelik verilir. Alternatif katı çekirdek olarak `cadquery` değerlendirilir.
3. Çıktı öncesi `trimesh` ile `is_watertight` ve pozitif hacim doğrulaması zorunlu tutulur.

## Sonuçlar

- Slicer yazılımlarında onarım gerektirmeyen su geçirmez çıktı oranı artar.
- `manifold3d` ikili paket kurulumu ve işletim sistemi uyumluluğu CI matrisinde test edilmelidir.
- 2D ve 3D sorumlulukları ayrıldığı için poligon hataları ekstrüzyon öncesinde yakalanır.
