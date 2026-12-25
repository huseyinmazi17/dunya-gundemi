# Dünya Gündemi

Dünya ve yerel/bölgesel medyadan günlük haber taraması: toplama, sınıflandırma, önceliklendirme, Türkçe rapor.
Sınıflandırma ve önceliklendirme kurallar, sözlükler ve kümeleme ile sabit biçimde çalışır; dil modeli kullanılmaz.
Yalnız başlık ve özet çevirisi, taramayı yapan bilgisayarda çalışan açık lisanslı Gemma 4 E4B modeliyle yapılır (`motor/ceviri.py`).

- **Telefon uygulaması:** https://huseyinmazi17.github.io/dunya-gundemi/
- **Masaüstü görünümü:** https://huseyinmazi17.github.io/dunya-gundemi/masaustu/

Tarama GitHub Actions üzerinde Türkiye saatiyle 05:47'den başlayarak 3 saatte bir çalışır
(`.github/workflows/tarama.yml`). Hemen taramak için: **Actions › Dünya Gündemi taraması › Run workflow**.

| Klasör | İçerik |
|---|---|
| `motor/` | Tarama motoru (yalnız Python standart kütüphanesi) |
| `sablon/` | Masaüstü raporu ve telefon uygulaması şablonları |
| `kaynaklar/` | Kaynak listeleri ve bulunmuş RSS akışları |
| `ayarlar.json` | Bulut ayarları |
| `tohum/` | İlk bulut taraması için başlangıç verisi |
