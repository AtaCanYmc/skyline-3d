# 3D Baskı Kılavuzu

Bu kılavuz, `skyline-3d` ile üretilen `STL` ve `3MF` modellerinin FDM yazıcılarda kararlı biçimde basılması için önerilen temel parametreleri tanımlar.

## Önerilen Baskı Ayarları

| Parametre | Önerilen Değer | Teknik Gerekçe |
| :--- | :--- | :--- |
| Malzeme | PLA | Geniş kaide yüzeylerinde warping riski düşüktür. |
| Nozzle | `0.4 mm` | Standart şehir blokları için yeterli yatay çözünürlük sağlar. |
| Katman Yüksekliği | `0.16 mm` ile `0.20 mm` arası | Yoğun sokak dokularında detay kaybını azaltmak için `0.2 mm` tercih edilebilir. |
| İki Renkli Siluet | Yükseklik bazlı filament değişimi | Kaide üst kotunda renk değiştirerek bina kabartması vurgulanır. |

## Baskı Öncesi Doğrulama

Dilimleme öncesinde hedef `inspect` komutu ile modelin hacim, bounding box, watertight durumu ve eksik bina oranı kontrol edilir:

```bash
skyline-3d inspect out.stl
```
