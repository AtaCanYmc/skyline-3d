## Açıklama

<!-- Bu PR ile yapılan değişikliği kısa ve teknik olarak özetleyin. -->

## Değişiklikler

- 

## Değişiklik Tipi

- [ ] `feat`: Yeni özellik veya mod
- [ ] `fix`: Hata düzeltmesi
- [ ] `docs`: Dokümantasyon güncellemesi
- [ ] `refactor`: Davranış değiştirmeyen kod düzenlemesi
- [ ] `test`: Test ekleme veya güncelleme
- [ ] `chore`: Araç, CI veya bağımlılık güncellemesi

## Doğrulama

```bash
ruff check .
ruff format --check .
pytest
```

<!-- Mesh çıktısını etkileyen değişikliklerde slicer ekran görüntüsü ve `skyline-3d inspect` çıktısını ekleyin. -->

## Kontrol Listesi

- [ ] Commit mesajları [Conventional Commits](https://www.conventionalcommits.org/) biçimine uygundur.
- [ ] İlgili dokümantasyon güncellendi.
- [ ] Mesh değişikliklerinde `is_watertight` ve pozitif hacim testi eklendi.
- [ ] Gereksiz bağımlılık veya geçici dosya eklenmedi.
