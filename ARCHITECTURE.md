# postedm — Mimari (2026-10-13)

Bu belge sistemin **bugünkü** yapısını, hedef yapıyı ve oraya nasıl güvenle gidileceğini anlatır. "En baştan düzgün kurmak" burada
**sıfırdan yeniden yazmak değil**, çalışan sistemi davranışını bozmadan katman katman düzene sokmaktır: sistem canlıda her gün
Instagram, Facebook, Threads, YouTube ve TikTok'a yayın yapıyor, yanlış bir satır herkese görünür.

## 1. Sistem tek bakışta

```
 GitHub Actions cron (yedek)  ─┐
 Cloudflare cron (asıl) ───────┼─► hazirla.yml ─► scripts/hazirla.py ─► telegram.akislar.uretim.slot_icerigi_hazirla_ve_sun
                               │       (konu seç → metin üret → görsel çiz → denetle → onaya sun)
                               │                                   │
 Telegram buton ─► Cloudflare Worker ─► repository_dispatch ─► yayinla.yml ─► scripts/yayinla.py ─► src/yayin/
                               (worker/index.js)                              (kanallara dağıt → DB → Telegram raporu)

 Durum:  data/edm.db (SQLite) git'te ─ her iş sonunda db_kaydet.py ile commit+push (satır bazlı 3'lü birleştirme: src/db_birlestir.py)
```

Üç yürütme ortamı vardır ve birbirini yalnızca **GitHub dispatch + Telegram mesajı + DB dosyası** ile tanır:

| Ortam | Dil | Ne yapar | Kod |
|---|---|---|---|
| Cloudflare Worker | JS | Telegram'dan gelen butonu yakalar, zamanlayıcıdır (10 dk plan çaları + 8 günlük iş: rapor, haber önerisi ×2, içerik/gönderi, sözlük, hatırlatma ×2, akşam reels) | `worker/` |
| GitHub Actions | Python | İçerik üretir, yayınlar, hatırlatır, raporlar | `.github/workflows/`, `scripts/`, `src/` |
| Telegram | — | İnsanın onay/yönetim yüzü | `src/telegram/` (cephe: `src/telegram_bot.py`) |

## 2. Katmanlar ve bağımlılık yönü

Hedef: **bağımlılık yalnız aşağı doğru** akar. Alttaki katman üsttekini bilmez.

```
 5  giriş       scripts/*.py                      (komut satırı; iş mantığı yok)
 4  akışlar     src/yayin/ · src/telegram/akislar/ · hazirla
 3  etki        src/instagram.py facebook threads tiktok youtube linkedin twitter · telegram API · upload_image · ses · video
 2  üretim      generate_text · yeni_formatlar · make_image · haber_tasarim · konu_bankasi · sozluk_arsivi · okunus
 1  kural       dogrula · durum_kurali · capraz_denetim · filtre · mevzuat   (saf işlevler: ağa/diske çıkmaz ya da çıkışı enjekte edilir)
 0  durum       db · config · gizlilik · db_birlestir · db_senkron
```

Kurallar (yeni kod bunlara uyar, eski kod buna doğru taşınır):
1. **Kural katmanı (1) hiçbir şeye bağımlı olmaz** — yalnız 0. Böylece "bu içerik yayınlanabilir mi?" sorusu ağsız test edilir (bugün de öyle: `dogrula`, `durum_kurali`).
2. **Dış dünyaya (3) yalnız akışlar (4) çıkar.** Kanal modülü Telegram'a yazmaz; sonucu döndürür, raporlamayı akış yapar. (`src/yayin/kanallar/*` bunu yapıyor, bir istisna: `reels.py` Telegram'a video gönderir çünkü Instagram Reels API ile yüklenemez.)
3. **Başarı/hata metinde aranmaz**, tipli sonuçla taşınır (`src/yayin/sonuc.py`). 2026-10-12'ye kadar "✓" karakteri durum makinesinin girdisiydi.
4. **Dış modüller `modul.islev()` biçiminde çağrılır**, `from modul import islev` değil. Testler modül nesnesini yamalar; kod nereye taşınırsa taşınsın aynı yama geçerli kalır. Bu, bölmeyi güvenli yapan tek kuraldır.
5. **Bir dosya 250 satırı geçmez** (yeni paketlerde `tests/test_yayin_paketi.py` zorlar). Eski büyük dosyalar aşağıdaki planla küçülür.

## 3. Bugünkü durum — neresi düzgün, neresi değil

Düzgün: `db_birlestir` (satır bazlı birleştirme, testli), `dogrula`/`durum_kurali` (saf kurallar), `gizlilik`, `config.veri_yolu` (test izolasyonu), `src/yayin/` (bu belgeyle birlikte bölündü).

Düzensiz (boyut = satır, 2026-10-13):

| Dosya | Satır | Sorun |
|---|---|---|
| `src/make_image.py` | ~~4107~~ → 163 | **Çözüldü (2026-10-21):** 25 modüllük `src/cizim/` paketi + geriye dönük uyumluluk cephesi. Hiçbir modül 250 satırı geçmez (`tests/test_cizim_paketi.py`) |
| ~~`src/telegram_bot.py`~~ | ~~2919~~ → 168 | **Çözüldü (2026-10-13):** 25 modüllük `src/telegram/` paketi + canlı takma ad cephesi (aşağıda). Hiçbir modül 250 satırı geçmez |
| `src/generate_text.py` | 1515 | Model zinciri, istem metinleri, caption süsleme, bütçe |
| `src/db.py` | 777 | Tablolar + tüm sorgular tek yerde; `konu_bankasi`/`sozluk_arsivi` kendi tablolarını ayrıca kuruyor (`tabloyu_kur`) |

## 4. Yol haritası (her faz: önce davranışı dondur, sonra taşı)

Her fazın değişmez sırası: **(1) altın çıktı testi yaz ve ESKİ kodla kaydet → (2) böl → (3) altın çıktı aynı mı bak → (4) fark varsa tek tek karar ver.** Yayın fazında bu 113 senaryoyla yapıldı; 111'i birebir aynı çıktı, 2 fark bilinçli bir hata düzeltmesiydi (bkz. MEMORY.md §10 madde 14).

| Faz | İş | Durum |
|---|---|---|
| 1 | `scripts/yayinla.py` → `src/yayin/` | **Yapıldı** (bu PR) |
| 2 | `src/telegram_bot.py` → `src/telegram/` | **Yapıldı** (2026-10-13): API (`istemci`, `medya_istek`, `album`, `temizlik`), arayüz (`ayarlar`, `menuler`, `menuler_panel`, `durum_metni`, `sonuc_mesaji`, `kaldir`, `kartlar`, `paneller`), akışlar (`akislar/`: `kapi`, `onay` + `onay_slayt`/`onay_karti`, `otomatik`, `sozluk`, `uretim`, `havuz`, `reels`, `otorite`, `ilan`, `finans`, `zamanli`). 253 satırlık `_haber_onayina_sun` adımlara bölündü. Güvence: `tests/test_telegram_altin.py` (219 senaryo) |
| 3 | Çizim: `make_image.py` parçalanması | **Yapıldı** (2026-10-21): 25 modüllük `src/cizim/` paketi + geriye dönük uyumluluk cephesi. Her dosya $\le 250$ satır. `gorsel_denetim.py` 226 vaka 0 hata. `tests/test_cizim_paketi.py` ile zorlanır |
| 4 | `db.py` → depo başına modül (haber, ilan, onay, ayar, hata) | Küçük; şema değişmez |
| 5 | Zamanlayıcıların tamamı Cloudflare'e (hatırlatma, haber önerisi, günlük rapor) | **Yapıldı ve DAĞITILDI** (Worker Dağıt koşusu #2, 2026-10-13 21:26 UTC, sekiz cron doğrulandı): 7 iş Worker'dan (`ZAMANLI_ISLER`), GitHub cron'ları gecikmeli yedek, "günde bir kez" koruması `scripts/zamanli_koruma.py`. Hatırlatma işi artık sessiz kuyruk bakımı (MEMORY.md §10 madde 23). Yedekleri silmek: 20 Ekim'den sonra, sorunsuzsa |

### Açık işler ve devir (2026-10-13 sonu: Claude ile çalışma bitti, devam Gemini ile — MEMORY.md §11–12, GEMINI.md)

Sırayı kullanıcı belirler; aşağıdaki liste devir anındaki durumdur ve yeni iş icat etmez, belgelerde kayıtlı maddelerin aday havuzudur.

| Alan | İş | Not / kaynak |
|---|---|---|
| Zamanlama | **Instabot Saatlik Haber & Oto-Yayın Mimarisi** | **Tamamlandı** (2026-12-05): `12 2,5-20,23 * * *` (10. cron), saatlik skorlama + kümeleme + K0–K5 `otomatik_onay` (1–5 haber/gün), AI Foto Editörü (`gemini-3.8-flash`), 8 parça ses bankası, `/populer` `/guncelle` `/bulten` `/altmenu`, `cope_neden` red günlüğü | MEMORY.md §10 madde 50 |
| Zamanlama | **Otomatik Otorite & Reels Takvimi** | **Tamamlandı** (2026-11-04): 10:00 Gönderi (`b1` ⇄ `net_cevap`) ve 19:00 Reels (`nedir_dogrusu` ⇄ `vaka`) slotları kuruldu; Cloudflare Worker'a 9. cron (`0 16 * * *`) eklendi; Telegram mod anahtarı (/otomatik, /onayli) bağlandı | MEMORY.md §10 madde 40 |
| Zamanlama | **Yedek GitHub cron'larını sil** | **Tamamlandı** (2026-10-21): `hazirla.yml`, `hatirlat.yml`, `haber-oneri.yml`, `gunluk-rapor.yml`'deki gecikmeli `schedule` blokları silindi. Tek tetikleyici kuralı tam sağlandı | MEMORY.md §10 madde 32 |
| Telegram · Worker | **`worker/index.js` bölmek** (2142 satır tek dosya). Dikkat: JS testleri (`tests/*.test.mjs`) `worker/index.js`'i TEK dosya olarak kopyalayıp import eder; `tests/test_buton_sozlesmesi.py`, `test_zamanli_isler.py`, `test_sozlesme.py` kaynağı metin olarak okur → bölünce hepsi birleştirilmiş kaynağı okumalı. `wrangler deploy` birden çok dosyayı kendisi paketler. Bölme sonrası Worker Dağıt gerekir | Bu belge §2 kural 5 |
| Telegram · teslim | **Çift albüm güvencesi** | **Tamamlandı** (2026-10-21): Zaman aşımı 120 sn'ye çıkarıldı ve ağ kopmalarında Telegram'ın albümü fiilen teslim edip etmediği doğrulanarak mükerrer albüm önlendi | MEMORY.md §10 madde 33 |
| Telegram · arayüz artıkları | Tamamlandı (2026-10-16): "1 saat ertele" ve "Onay Hatırlatıcı" düğmeleri kaldırıldı; Worker ve altın çıktı güncellendi. Worker dağıtımı bekleniyor | MEMORY.md §10 madde 27 |
| Telegram · yapı | `src/telegram/album.py` (247 satır) 250 sınırında; `uretim.py` (`makale_teyit.py` ayrımı) ve `src/cizim/kardes.py` (`kardes_foto.py` ayrımı) 2026-12-03'te sınırın altına indirildi. `reels.py`'nin Telegram'a video göndermesi katman kuralı 2'nin bilinen istisnasıdır | Bu belge §2 |
| Paylaşım · kanallar | Tamamlandı (2026-10-16): threads.py'ye json içe aktarımı eklendi, detay_metni model alanlarıyla üst seviye alanlar güvenle birleştirildi | MEMORY.md §10 madde 27 |
| Paylaşım · kanallar | X (Twitter) işçisi var ama hiçbir hedef onu seçmiyor. Kullanıcı kararı: şimdilik kalsın | MEMORY.md §10 madde 14 |
| Paylaşım · kapı | `gorsel_sec:N` hedefi taslak işlemi sayılmıyor, yayın kapısından geçiyor; "zaten yayında" kanal için "Tekrar dene" düğmesi çıkabiliyor (zararsız) | MEMORY.md §10 madde 14 |
| Paylaşım · site kuyruğu | `site-kuyrugu.yml` 401: site tarafı anahtar/OIDC kontrolü bekliyor, saatlik yoklama kapalı; Actions tarafında yalnız `EDM_SITE_API_ANAHTARI` geçirilmesi | MEMORY.md §10 madde 7 |
| İçerik · finans | Finans bülteni ayrı tasarım değil, standart carousel (kullanıcı "şimdilik tamam"); elle de onaysız yayın. İstenirse finansa özgü görsel (oran vurgusu, rakam kutusu) ve elle tetiklemede onay kartı | MEMORY.md §10 madde 21 |
| İçerik · sözlük | Dalga 5 tamamlandı (A05 10 kart, A06 8 kart). Arşiv 139 kart (130 yayınlanmamış; 260 gün stok), hedef 365 kart | SOZLUK-KART-URETIMI.md |
| Görsel · Motor | **Görsel Kalite ve Bulma Motoru (Faz 1)** | **Tamamlandı** (2026-11-04): LLM İngilizce arama terimi, dHash ile 45 günlük mükerrer engeli, TV/ajans banner ve Vision logo filtresi | MEMORY.md §10 madde 41 |
| Görsel · Motor | **Görsel Tasarım & Akıllı Kırpma (Faz 2)** | **Tamamlandı** (2026-11-04): Kenar enerjisi odaklı akıllı kırpma (`akilli_odak_x`), alt metin bölgesi dinamik perde adaptasyonu (`dinamik_perde_hesapla`), 25 HD görsel havuzu | MEMORY.md §10 madde 42 |
| İçerik · Banka | **Hukuki Mükerrerlik Kalkanı & Konu Havuzu** | **Tamamlandı** (2026-11-04): `src/mukerrerlik.py` ile mevzuat maddesi eşleştirmesi, 2-gram Jaccard semantik filtresi; 10 yeni kanuni konu eklendi (havuz 120 → 130 konu) | MEMORY.md §10 madde 43 |
| Mimari | Faz 3 tamamlandı (`src/cizim/` 25 modül, her biri $\le 250$ satır, testli). Faz 4 (`db.py` depo başına modül) | Bu belge §4 tablo |
| Güvenlik / gizlilik | Depo PUBLIC (doğrulandı 2026-10-13): DB'deki taslaklar ve grup kimliği görünür. Kararı §5'e göre (özel ikinci depo ya da depoyu özel yapmak) | MEMORY.md §10 madde 24 |

**Faz 2'nin tuzağı ve uygulanan çözüm:** testler `src.telegram_bot.mesaj_gonder` gibi adları yamalıyor (31 dosya). Eski adı yeniden dışa aktaran bir "kabuk" yetmez: taşınan kod yeni modüldeki işlevi çağırır, yama kabuktaki adı değiştirir, yama etkisiz kalır. Uygulanan kural:
1. **Yeni modüller kardeşlerini modül üzerinden çağırır** (`istemci.mesaj_gonder()`; `from .istemci import mesaj_gonder` değil) ve `telegram_bot`'u içe aktaramaz — `tests/test_telegram_paketi.py` zorlar.
2. **`src/telegram_bot.py` canlı takma ad cephesidir** (PEP 562 `__getattr__`, kod yok): istenen adı gerçek evinden O AN okur. Scriptler, `src/yayin/`, workflow'lardaki `python -c "from src import telegram_bot; ..."` satırları değişmeden çalışır.
3. **Testler her zaman GERÇEK EVİ yamalar** (`patch("src.telegram.istemci.mesaj_gonder")`): bu hem paket içi akışları hem cepheden çağıranları kapsar. Cephede yapılan yama yalnız cepheden çağıranları etkiler. Tablo (`_EV`) paketle uyuşmazsa test düşer.
4. Yapısal durum (`_son_medya_grubu_mesaj_idleri`) yeniden atandığı modülde yaşar, cepheye kopyalanmaz.
5. Dikkat: bir parametre adı bir modül adını gölgeleyebilir (`oto_yayin` bayrağı ↔ modül) — bu yüzden modül `otomatik.py`; altın çıktı bunu yakalardı.

Sessiz geçen test avı: `istemci._bot_bilgileri`'ni sarıp boş jetonla çağrılan testleri listeleyen tarama her aşamada koşuldu; bölmeden önceki listeyle aynı çıktı (yeni sessiz geçiş yok).

## 5. Veritabanı kararı: git'te KALIYOR

`data/edm.db` (SQLite) depoda duruyor. "Neden taşıyoruz?" sorusunun dürüst cevabı: **şimdilik taşımıyoruz.** Önerdiğim gerekçeler ve karşı gerekçeler:

| | Bugünkü ölçüm |
|---|---|
| Boyut | DB 1,7 MB; `.git` 30 MB; 78 commit'in 54'ü DB değişikliği (günde ~4) |
| Büyüme | Her DB commit'i yaklaşık 0,5 MB ekler (30 MB / 54) → bu hızla yılda yüzlerce MB. Actions `checkout` yalnız son commit'i çeker (derinlik 1), yani yavaşlamaz; yalnız `git clone` yavaşlar |
| Gizlilik | **Depo herkese açık.** DB'de onaylanmamış taslaklar, takipçi/etkileşim geçmişi, Telegram grup kimliği (`onay_istekleri.telegram_chat_id`), ilan kaydı var. Bot jetonu/sır **yok** (kural: DB'ye sır yazılmaz; `gizlilik.maskele`). Grup kimliği tek başına sır değildir ama görünür |
| Birleştirme | `db_birlestir` satır bazlı çözüyor; eşzamanlı yazma `concurrency: edm-veritabani` ile sıralı. Çalışıyor, testli, ama bu **ikili dosyayı git'te tutmanın bedeli**: karmaşıklık |

Seçenekler:

| Seçenek | Çözdüğü | Maliyeti | Öneri |
|---|---|---|---|
| A. Olduğu gibi | — | Gizlilik görünür; büyüme yavaş | **Şimdilik bu** |
| B. DB'yi **özel (private) ikinci depoya** taşı | Gizlilik, `.git` büyümesi (kod deposu ayrılır) | `db_senkron`/`db_kaydet` ikinci depoya push eder; Actions'a bir erişim jetonu sırrı; yeni bir hata kaynağı | Gizlilik önemliyse **ilk tercih** |
| C. Depoyu özel yap | Her şey kapanır | Özel depoda Actions dakikası kotalı (ücretsiz planda ayda 2000); bugünkü kullanım ölçülmeli | Kotaya sığıyorsa en basiti |
| D. Cloudflare D1 (SQL) | Worker'ın doğrudan DB okuması (buton anında yanıt), git'ten kurtulma | `db.py` HTTP üzerinden yeniden yazılır, tüm testler ve birleştirme sürücüsü değişir; Actions'tan her sorgu ağ turu | Yalnız Worker'ın **anlık durum okuması** gerçek bir ihtiyaç olursa |

**Taşıma kararını tetikleyecek eşikler:** (1) gizlilik talebi kesinleşirse → B ya da C; (2) `.git` 200 MB'ı geçerse → B; (3) Worker'ın butonda içerik durumunu anında bilmesi gerekirse → D. Hiçbiri bugün yok. Önce Faz 2–4 (kod düzeni), sonra bu karar yeniden bakılır.

## 6. Bu belge nasıl güncel kalır
- **Ek içerik formatı tasarımı (28 Ara 2026 notu):** Erişim, önem puanlaması, zoompan video ve görsel çekicilik güncellemelerinden sonra EDM için yüksek kaydetme/etkileşim odaklı ek bir içerik formatı tasarlanacak.
- Faz bitince tabloda durum güncellenir ve MEMORY.md §10'a bulgu notu düşülür.
- Yeni modül açılırken önce §2'deki katman kuralı sorulur: "bu kod hangi katmanda, aşağıya mı bağımlı?"
- Telegram butonu eklerken/adını değiştirirken `tests/test_buton_sozlesmesi.py` yeşil olmalı: Python'ın ya da Worker'ın ürettiği her `callback_data` Worker'ın callback bloğunda işlenmeli (Worker bilinmeyen adı SESSİZCE yok sayar).
- Zamanlanmış iş eklerken: Worker `ZAMANLI_ISLER` ↔ `wrangler.toml` crons ↔ workflow cron/slot/olay adları ↔ `worker-dagit.yml` doğrulaması aynı olmalı (`tests/test_zamanli_isler.py` karşılaştırır).
- Büyük bölmeden önce altın çıktı testi şart; "testler geçiyor" tek başına yetmez (yayin bölmesinde mevcut testlerin hiçbiri `foto_adaylar` çökmesini yakalamamıştı).
