# 3D Baskı Kılavuzu

Bu kılavuz, `skyline-3d` modellerini FDM yazıcıda basmak için başlangıç ayarlarını verir. Değerler genel FDM pratiğine dayanır ve bu depoda baskı testiyle ölçülmemiştir. Kendi yazıcında önce küçük bir model dene.

## Başlangıç Ayarları

| Ayar | Öneri | Gerekçe |
| :--- | :--- | :--- |
| Malzeme | PLA | Geniş ve düz kaidede köşe kalkması riski düşüktür. |
| Nozul | `0.4 mm` | Varsayılan `--min-wall-mm 0.8` iki ekstrüzyon genişliğine denk gelir. |
| Katman yüksekliği | `0.16 mm` ile `0.20 mm` arası | Küçük çatı farklarını korur. |
| Duvar üreteci | `Arachne` | Dar bina kesitlerinde boşluk bırakmaz. |
| Destek | Kapalı | Model 2.5D'dir, çıkıntı içermez. |
| Yerleşim | Kaide tablada, olduğu gibi | Model `Z = 0` düzleminde üretilir. |

## Ölçek Seçimi

Kaide `160 mm` iken yarıçapın etkisi:

| `--radius` | Ölçek | `9 m` bina | `0.8 mm` duvarın gerçek karşılığı |
| :--- | :--- | :--- | :--- |
| `250` | 1:3125 | `2.88 mm` | `2.5 m` |
| `500` | 1:6250 | `1.44 mm` | `5 m` |
| `1000` | 1:12500 | `0.72 mm` | `10 m` |

- Sıkışık dokularda `250` ile `350` arası bir yarıçapla başla.
- Binalar alçak kalıyorsa `--z-scale 1.5` gibi bir çarpan dene. Bu değer gerçek oranı bozar.
- `build` çıktısındaki `filtered` sayısı yüksekse yarıçapı küçült veya `--width-mm` değerini büyüt.

## Çok Renkli Baskı

`--layers` ile üretilen `3MF` beş ayrı nesne içerir. Nesnelere dilimleyicide filament ata. Renk bilgisi dosyaya yazılmaz.

| Nesne | Örnek filament | Varsayılan kaidede konumu |
| :--- | :--- | :--- |
| `buildings` | Mat beyaz | Kaidenin üstünde |
| `parks` | Mat yeşil | Kaideden `0.3 mm` yüksek |
| `roads` | Koyu gri | Kaide yüzeyinde, `0.3 mm` kalın |
| `water` | Koyu mavi | Kaide yüzeyinde, `0.6 mm` kalın |
| `base` | Açık gri | Tablada |

Dilimleyici dosyayı tek modelin parçaları olarak açmayı önerirse kabul et. Aksi halde parçalar birbirinden kayabilir.

Tek nozullu yazıcıda `STL` kullan ve kaidenin üst kotunda filament değiştir. Varsayılan kaidede bu kot `2.5 mm` değerindedir.

## Baskı Öncesi Kontrol

```bash
skyline-3d inspect galata.3mf
```

- `Watertight: True` olmalıdır. Aksi halde komut `1` koduyla çıkar.
- `Extents` değerini yazıcının tabla ölçüsüyle karşılaştır.
- Yükseklik verisinin ne kadarının eksik olduğunu `build` çıktısındaki `default height` oranı gösterir. `inspect` bu bilgiyi vermez.

Kuşbakışı denetim için üretim sırasında `--preview onizleme.svg` ekle. Yüksekliği etiketten gelen binalar mavi, varsayılan yükseklikteki binalar koyu gridir.

## Paylaşım

Harita verisi ODbL lisanslıdır. Modeli veya fotoğrafını yayımlarken `© OpenStreetMap katkıcıları` atfını ekle.
