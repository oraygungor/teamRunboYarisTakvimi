# Team RunBo · Yarış Takvimi

Türkiye'deki dayanıklılık sporları ve seçili dünya yarışları. Statik site: `index.html`, `races.json`, `calendar-meta.json`. Python 3.12; bağımlılık yok.

## Manuel web araştırması

1. GitHub deposunda **Settings → Secrets and variables → Actions → New repository secret**, adı **OPENAI_API_KEY**. OpenAI API projenizde GPT-6.2 Sol ve web search erişimi gerekir. ChatGPT aboneliği tek başına API faturası/erişimi sağlamaz. Anahtarı dosyaya veya loga yazmayın.
2. **Actions → Yarış Takvimi Güncelleme → Run workflow** (main).
3. Önce `mode: api_check` seçin; tek küçük API isteğiyle GPT-6.2 Sol ve web search erişimini test eder, depoyu değiştirmez. Ardından `mode: research` (varsayılan), `months: 13`, `scope: all` (Türkiye + seçili dünya yarışları; mevcut ay ve sonraki 12 ay). Daha küçük deneme için 1 ay ve turkey seçin. `dry_run: true` veriyi runner'da günceller, depoya push etmez. Yayın için false.
4. Araştırma, ay ve bölge bazlı web aramalarını GPT-6.2 Sol Responses API ile çalıştırır. Mevcut yarışları doğrular, yeni yarışları keşfeder; kaynak URL'si arama yanıtında bulunmayan, tutarsız tarihli kayıtları reddeder. Bir araştırma grubu başarısız olursa JSON yayınlanmaz. Job summary ve loglar kabul/red sayısını gösterir. Her ay ve kapsam araması API maliyeti oluşturur. İşler sırayla çalışır; ilk başarısız grupta kalan istekler gönderilmez ve dosya yayınlanmaz.

HTTP 429 için logdaki code ve type alanlarına bakın: kredi/kota veya harcama limiti hatasında tekrar denenmez. [Billing](https://platform.openai.com/settings/organization/billing/overview) ve [Limits](https://platform.openai.com/settings/organization/limits) ayarlarını kontrol edin. Geçici hız sınırlarında Retry-After (varsa) ve sınırlı geri çekilme uygulanır. API anahtarı veya ham hata yanıtı loglanmaz.

Her gün UTC 00:00'da eski ücretsiz kaynak olan Team RunBo taranır. Manuel `mode: scrape` ile de yalnız bu adım çalışır. İstek/tablo başarısız olursa job hata verir, eski veri kalır. Kaynağın tüm dünyadaki yarışları kapsaması garanti değildir; web araştırması da tüm yayınlanmış organizasyonları eksiksiz bulmayı garanti etmez. Yayımlanmamış tarihler tahmin edilmez.

## Doğrulanan verilerin korunması

Her Team RunBo taraması (zamanlanmış veya manuel) mevcut JSON ile birleştirilir. Web araştırması / manuel doğrulama ile işaretlenen kayıtların tarihi, durumu (TBC veya iptal dahil), parkurları, konumu, kayıt bağlantıları ve diğer alanları kaynak takviminden gelen eski değerlerle değiştirilmez. Yalnız kaynak bağlantıları ve eski eşleştirme kimlikleri eklenebilir. `source_identities`, düzeltmeden önceki ad/tarih/konum üçlülerini saklar; böylece eski satır bir sonraki taramada yeni yarış olarak eklenmez. Aynı yarışın farklı yıllardaki edisyonları ayrı tutulur. Yeni kayıtlar eklenir ve yalnız Team RunBo'dan gelen doğrulanmamış kayıtlar güncellenebilir. Doğrulanmış kayıtlar kaybolur veya değişirse işlem hata verir ve veriyi yayınlamaz. Yeni resmi araştırma veya bilinçli manuel düzenlemeler doğrulanan bilgileri güncelleyebilir; eski kaynaktaki olası tarih değişiklikleri otomatik olarak kesinleşmiş kabul edilmez.

## Veri yapısı

Eski alanlar korunur; `start_date` ve `end_date` ISO 8601, `status` (listed, confirmed, tentative, cancelled, postponed, cancelled_or_postponed), kaynak bağlantıları `sources`, `source_kind`, ve varsa `verified_at` eklenir. Web doğrulaması, modelin kaynak sayfası üzerinden teyit ettiği ve URL kontrolünden geçen kayıt anlamına gelir; bağımsız manuel denetim değildir. Kayıt bilgileri zamana duyarlıdır. Geçmiş kayıtlar korunur. İptal / ertelenen yarışlar varsayılan olarak gizlenir. Kaynakla eşleştirilemeyen mevcut kayıtlar silinmez.

## Yerel test

```sh
python -m unittest discover -s tests -v
python -m http.server 8000
# Open http://localhost:8000/
python scraper.py --normalize
# python scraper.py  # gerçek Team RunBo taraması
# OPENAI_API_KEY ortam değişkeni tanımlıysa:
# python research.py --months 1 --scope turkey
```

OpenAI: https://developers.openai.com/api/docs/models/gpt-6.2-sol
Web search: https://developers.openai.com/api/docs/guides/tools-web-search

