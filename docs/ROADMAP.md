# Yol Haritası

Bu doküman `skyline-3d` projesinin `v0.1` ile `v0.4` arasındaki kilometre taşlarını ve her özelliğin arkasındaki teknik sebep-sonuç ilişkisini tanımlar.

## v0.1: Çalışan CLI MVP (`blocks` Modu)

Hedef: Tek komutla koordinattan baskıya hazır, su geçirmez manifold şehir bloğu `STL` dosyası üretmek.

- [x] Overpass API istemcisi ve `~/.cache/skyline-3d` yerel disk önbelleği.
- [x] WGS84 koordinatlarından UTM metrik projeksiyon ve `shapely` tabanlı 2D poligon temizliği.
- [x] Yükseklik fallback hiyerarşisi: `height`, `building:levels * 3.2`, varsayılan yükseklik.
- [x] `manifold3d` ve `trimesh` ile kaide ve bina birleştirme, `STL` çıktısı.
- [x] `skyline-3d build` ve temel `skyline-3d inspect` komutları: hacim, bounding box, watertight kontrolü.
- [x] `pytest`, `ruff`, `%80+` coverage kapısı ve GitHub Actions CI hattı.

## v0.2: Katmanlar, Çok Renkli 3MF, MCP ve `horizon` Modu

Hedef: Su/park/yol bağlamıyla okunabilir şehir modelleri, çok renkli baskı ve tek yönlü ufuk çizgisi siluetleri.

- [x] Çoklu nesneli `3MF` dışa aktarım desteği: `base`, `water`, `roads`, `parks` ve `buildings` ayrı watertight nesneler olarak üretilir.
- [x] Su, park ve yol katmanları (`--layers`): tek renk `STL` çıktısında su ve yol oyukları ile park kabartması.
- [x] Kuşbakışı 2D `SVG` doğrulama önizlemesi (`--preview`).
- [x] `min_wall_mm` filtresi ve çakışma artığı temizliği.
- [x] MCP sunucusu (`skyline-3d-mcp`): `build_model` ve `inspect_model` araçları.
- [ ] `horizon` modu: Belirli bir `bearing` bakış açısı için maksimum yükseklik zarfından ekstrüde siluet.
- [x] Release Please ile sürüm ve değişiklik günlüğü otomasyonu.
- [ ] PyPI yayını.

## v0.3: Premium Baskı Kalitesi ve Mimari Maket Özellikleri

Hedef: Ham veri çıktısını doğrudan sergilenebilir mimari maket ve duvar tablosu seviyesine taşımak.

### Geometri ve Veri İyileştirmeleri (Sebep-Sonuç Matrisi)

| Özellik | Durum | Sebep (Gözlemlenen Sorun) | Müdahale (Teknik Çözüm) | Sonuç (Baskı ve Algı Etkisi) |
| :--- | :--- | :--- | :--- | :--- |
| Çerçeveli kaide ve 45° pah (`--frame`) | [ ] | Düz dikdörtgen kaidenin keskin kenarları tablada köşe kalkmasına (warping) yatkındır ve ham kesim görünümü verir. | Kaide çevresine `3–5 mm` yükseltilmiş dış çerçeve ve üst/alt kenarlara `45°` pah eklenir; `3MF` çıktısında ayrı `frame` nesnesi olarak ayrılır. | Yapısal rijitlik artar, köşe kalkması azalır ve baskı çerçeveli mimari maket görünümü kazanır. |
| Alt/ön tipografi ve koordinat etiketi (`--label`) | [ ] | Baskı tamamlandığında modelin hangi bölgeye ve koordinata ait olduğu fiziksel nesne üzerinden okunamaz. | Çerçeve alt şeridine gömme veya kabartma yer adı ve koordinat metni (ör. `IZMIR · 38.455N 27.189E`) ekstrüde edilir. | Koleksiyon ve hediye amaçlı baskılarda coğrafi bağlam kalıcı hale gelir. |
| Dairesel kaide ve duvar askı yuvası (`--shape circle --wall-mount`) | [ ] | Kare kaide yalnızca masaüstü sergilemeye uygundur; duvar montajı için yapıştırıcı veya harici aparat gerekir. | Kırpma maskesi ve kaide geometrisi dairesel veya sekizgen seçilebilir; kaide arkasına gömme anahtar deliği (keyhole) askı boşluğu açılır. | Model doğrudan tek çivi/vida ile duvara asılabilir; madalyon formu görsel odak oluşturur. |
| Kıyı şeridi işleme (`natural=coastline`) | [ ] | Mevcut su katmanı yalnızca kapalı `natural=water` ve `riverbank` poligonlarını çeker; açık deniz/körfez kıyıları boş zemin gibi görünür. | OSM `natural=coastline` açık çizgileri yön kuralına göre (sol kara, sağ deniz) kaide sınır kutusuyla kapatılarak deniz poligonuna dönüştürülür. | İzmir, İstanbul gibi sahil şehirlerinde körfez ve kıyı çizgisi fiziksel olarak derinlik kazanır. |
| Kontrollü yükseklik çeşitlendirme (`--vary-default-height`) | [ ] | Türkiye gibi OSM kat verisinin seyrek olduğu bölgelerde (`default height > %90`) tüm binalar aynı `9 m` düzleminde tekdüze görünür. | Yalnızca gerçek `height` ve `building:levels` etiketi eksik binalarda, ayak izi alanı ve deterministik hash tabanlı dar bantta (`±%20`) yükseklik varyasyonu uygulanır; gerçek etiketlere dokunulmaz. | Işık altında gölge kırılması ve gerçekçi doku derinliği oluşur; veri dürüstlüğü `inspect` raporunda açıkça belirtilir. |
| İnce kule güçlendirme (`--min-tower-mm`) | [ ] | Saat kulesi veya minare gibi dar ama yüksek yapılar `min_wall_mm` filtresinde elenebilir veya baskıda kırılabilir. | Belirli yükseklik eşiğinin üzerindeki dar yapılar silinmek yerine minimum yazdırılabilir çapa genişletilir. | Şehir siluetindeki simge yapılar korunur ve baskı sonrası kırılma riski düşer. |

### Slicer ve Filament Bitiş Profilleri (`docs/PRINTING.md` Genişletmesi)

| Ayar | Sebep (Gözlemlenen Sorun) | Müdahale | Sonuç |
| :--- | :--- | :--- | :--- |
| Mat PLA (`Matte White` / `Stone` / `Marble`) | Parlak PLA ışığı yansıtarak katman çizgilerini ve plastik görünümü belirginleştirir. | Mimari alçı maket tonlarında mat filament paleti dokümante edilir. | Katman izleri gizlenir, keskin gölge kontrastı elde edilir. |
| Çok renkli katman paleti (`3MF --layers`) | Tek renk baskıda yol, park ve su dokusu yalnızca yakın mesafeden seçilir. | `3MF` içindeki ayrı nesnelere mat beyaz bina, koyu gri yol, mat adaçayı yeşili park, koyu petrol mavisi su ve siyah/ahşap çerçeve atanır. | Uzaktan bakıldığında harita katmanları anında ayrışır. |
| Ütüleme (Ironing) | Düz kaide, park ve geniş teras çatı yüzeylerinde nozul izleri belirgin kalır. | Yalnızca üst düz yüzeyler için ütüleme profili önerilir. | Yüzey pürüzsüzleşir, maket bitiş kalitesi artar. |
| `Arachne` duvar üreteci + `0.12–0.16 mm` katman | Klasik sabit genişlikli duvar üreteci ince duvar ve sokak aralıklarında boşluk bırakır. | `Arachne` ve küçük detaylarda `0.2 mm` nozzle profili tanımlanır. | Dar sokaklar, döner kavşaklar ve keskin bina köşeleri bozulmadan basılır. |
| Çerçeve dış kenarında `Fuzzy Skin` | Geniş dikey çerçeve duvarlarında dikey bantlaşma (VFA) veya Z-dikişi görünür. | Yalnızca `frame` dış yan duvarına düşük genlikli `Fuzzy Skin` uygulanır. | Taş/beton dokulu çerçeve elde edilir, Z-dikişi gizlenir. |

## v0.4: Konfigürasyon Profilleri ve Toplu Üretim

Hedef: Tekrarlanabilir şehir profilleri ve otomasyon akışları.

- [ ] TOML tabanlı konfigürasyon dosyası desteği: `skyline-3d build --config izmir.toml`.
- [ ] Hafif 3B önizleme çıktısı: tarayıcıda açılabilen bağımsız HTML veya PNG izometrik render.
- [ ] Çoklu karo (tiled grid) çıktısı: büyük şehir bölgelerini mıknatıs yuvalı modüler parçalara bölme.
