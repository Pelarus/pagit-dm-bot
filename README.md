# PAGİT Instagram Yorum → DM Botu

`@pagit2023` için geliştirilmiş, yalnızca Python standart kütüphanesi ve Instagram Graph API (resmi *private reply* uç noktası) ile çalışan otomatik yorum→DM kampanya botu. Üçüncü parti araçlara (ManyChat vb.) bağımlı olmadan GitHub Actions üzerinde her 5 dakikada bir çalışır.

## Nasıl Çalışır?

1. `otomasyon/kampanyalar.json` içinde tanımlı aktif kampanyaların gönderilerini (`medya_id` veya açıklama eşleşmesiyle) bulur.
2. Belirlenen anahtar kelimeleri (ör. `KOMUT`) içeren yorumları tarar.
3. Yorum yapan kullanıcıya 7 günlük resmi *private reply* penceresi içinde kişi başı en fazla bir kez DM gönderir ve yoruma kısa herkese açık onay cevabı yazar.
4. DM gönderilemezse (ör. pencere dolduysa veya gizlilik ayarı nedeniyle) yoruma yedek cevap bırakır.
5. Durum dosyası tutmaz; işlenen yorumlar Instagram üzerindeki kendi cevabımızdan tespit edilir.

## Proje Yapısı

```text
.github/workflows/dm-bot.yml   # GitHub Actions 5 dk zamanlayıcısı
motor/ig_api.py                # Instagram Graph API istemcisi (standart kütüphane)
motor/dm_bot.py                # Yorum tarama, DM gönderimi ve raporlama motoru
otomasyon/kampanyalar.json     # Kampanya tanımları ve cevap şablonları
```

## Kurulum & Kullanım

### GitHub Actions (Otomatik Çalıştırma)
1. Depo ayarlarından **Settings → Secrets and variables → Actions** altına `IG_TOKEN` gizli değişkenini ekleyin.
2. `otomasyon/kampanyalar.json` içindeki `[BAĞLANTI]` alanını gerçek hedef bağlantı ile doldurun.
3. Workflow her 5 dakikada bir otomatik çalışır veya **Actions → dm-bot → Run workflow** ile elle tetiklenebilir.

### Yerel Çalıştırma
Token'ı yerel ortamda `IG_TOKEN` ortam değişkenine veya `.gitignore` ile hariç tutulan `motor/.ig_token` dosyasına yerleştirin:

```bash
python motor/dm_bot.py kontrol                      # Hesap ve aktif kampanyaları kontrol et
python motor/dm_bot.py calistir --deneme            # Gönderim yapmadan simüle et
python motor/dm_bot.py calistir --yalniz <kullanici> # Tek kullanıcıda test et
python motor/dm_bot.py rapor                        # Kampanya bazlı istatistik raporu
```

## Güvenlik
- Beyaz liste `.gitignore` yapısı kullanılır; token dosyaları (`motor/.ig_token`), istatistikler ve medya varlıkları depoya dahil edilmez.
- GitHub Actions günlüklerine kullanıcı adları yazılmaz.
