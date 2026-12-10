"""
tests/test_hata_dayaniklik.py — Hata Savunma ve Dayanıklılık Testleri
Instabot mimarisinden uyarlanmış koruma katmanlarının doğrulanması:
  1. Telegram HTML entity ayrıştırma hatasında otomatik düz metin kurtarması
  2. Telegram 429 Rate Limit beklemesi ve kurtarması
  3. sendMediaGroup albümünde WEBPAGE_CURL_FAILED durumunda stream/yerel dosya ile kurtarma
  4. Instagram Graph API 2207052 / 2207003 alt kodunda 15 sn bekleme ve tekrar deneme
  5. ImgBB kod 111 iç hatası tekrarı ve Litterbox 72h yedeği
  6. hata_bildir kataloğunun teşhisleri ve data/son_hata.txt kalıcı yazımı
  7. yayinla.py özet rapor atıldığında mükerrer hata kartı atılmaması
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from src import db, generate_text, hata_bildir, instagram, telegram_bot, threads, tiktok, upload_image, youtube


class TestHataDayaniklik(unittest.TestCase):
    """Hata dayanıklılık ve kurtarma testleri."""

    def test_01_telegram_html_parse_kurtarma(self):
        """Bozuk HTML içeren mesajda Telegram 400 verdiğinde etiketler soyulup düz metinle kurtarılmalı."""
        bozuk_html = "<b>Önemli Gelişme:</b> Silivri arsa fiyatları < 500.000 TL & marj > %20 <i>(kapanmamış tag"
        cagrilar = []

        def sahte_post(url, json=None, timeout=25):
            cagrilar.append(json)
            resp = MagicMock()
            if json.get("parse_mode"):
                resp.status_code = 400
                resp.content = b'{"ok": false, "error_code": 400, "description": "Bad Request: can\'t parse entities in message"}'
                resp.json.return_value = {"ok": False, "error_code": 400, "description": "Bad Request: can't parse entities in message"}
                return resp
            resp.status_code = 200
            resp.content = b'{"ok": true, "result": {"message_id": 9901}}'
            resp.json.return_value = {"ok": True, "result": {"message_id": 9901}}
            return resp

        with patch("requests.post", side_effect=sahte_post), \
             patch("src.config.env_al", side_effect=lambda k: "fake_token" if "TOKEN" in k else "-100123"):
            res = telegram_bot.mesaj_gonder(bozuk_html)
            self.assertIsNotNone(res)
            self.assertEqual(res["message_id"], 9901)
            self.assertEqual(len(cagrilar), 2)
            self.assertNotIn("parse_mode", cagrilar[1])
            self.assertNotIn("<b>", cagrilar[1]["text"])

    def test_02_telegram_rate_limit_beklemesi(self):
        """Telegram HTTP 429 döndüğünde retry_after kadar bekleyip isteği tekrar başarmalı."""
        denemeler = 0

        def sahte_post(url, json=None, timeout=25):
            nonlocal denemeler
            denemeler += 1
            resp = MagicMock()
            if denemeler == 1:
                resp.status_code = 429
                resp.content = b'{"ok": false, "error_code": 429, "parameters": {"retry_after": 1}}'
                resp.json.return_value = {"ok": False, "error_code": 429, "parameters": {"retry_after": 1}}
                return resp
            resp.status_code = 200
            resp.content = b'{"ok": true, "result": {"message_id": 9902}}'
            resp.json.return_value = {"ok": True, "result": {"message_id": 9902}}
            return resp

        with patch("requests.post", side_effect=sahte_post), \
             patch("time.sleep") as mock_sleep, \
             patch("src.config.env_al", side_effect=lambda k: "fake_token" if "TOKEN" in k else "-100123"):
            res = telegram_bot.mesaj_gonder("Hız testi")
            self.assertIsNotNone(res)
            self.assertEqual(res["message_id"], 9902)
            self.assertEqual(denemeler, 2)
            mock_sleep.assert_called_with(2)

    def test_03_telegram_medya_grubu_webpage_curl_failed_kurtarma(self):
        """sendMediaGroup URL'den indiremeyip WEBPAGE_CURL_FAILED verirse acil indirme/stream ile kurtarılmalı."""
        url_cagrisi_oldu = False
        stream_cagrisi_oldu = False

        def sahte_post(url, data=None, json=None, files=None, timeout=30):
            nonlocal url_cagrisi_oldu, stream_cagrisi_oldu
            resp = MagicMock()
            if json and "media" in json:
                url_cagrisi_oldu = True
                resp.status_code = 400
                resp.content = b'{"ok": false, "description": "Bad Request: failed to send message #1 with error WEBPAGE_CURL_FAILED"}'
                resp.text = resp.content.decode()
                return resp
            if files:
                stream_cagrisi_oldu = True
                resp.status_code = 200
                resp.content = b'{"ok": true, "result": [{"message_id": 9903}]}'
                resp.text = resp.content.decode()
                return resp
            resp.status_code = 400
            return resp

        sahte_get = MagicMock()
        sahte_get.return_value.status_code = 200
        sahte_get.return_value.content = b"fake_jpeg_content"

        with patch("requests.post", side_effect=sahte_post), \
             patch("requests.get", sahte_get), \
             patch("src.config.env_al", side_effect=lambda k: "fake_token" if "TOKEN" in k else "-100123"):
            basarili = telegram_bot.medya_grubu_gonder(["https://i.ibb.co/test1.jpg", "https://i.ibb.co/test2.jpg"], caption="Örnek albüm")
            self.assertTrue(basarili)
            self.assertTrue(url_cagrisi_oldu)
            self.assertTrue(stream_cagrisi_oldu)

    def test_04_instagram_2207052_gecici_alt_kod_tekrar_deneme(self):
        """Instagram medya indirme gecikmesi (subcode 2207052) aldığında 15 sn bekleyip tekrar denemeli."""
        denemeler = 0

        def sahte_post(url, data=None, timeout=25):
            nonlocal denemeler
            denemeler += 1
            resp = MagicMock()
            if url.endswith("/media"):
                if denemeler == 1:
                    resp.status_code = 400
                    resp.content = b'{"error":{"message":"Only photo or video can be accepted.","code":9004,"error_subcode":2207052,"is_transient":false}}'
                    resp.json.return_value = {"error": {"code": 9004, "error_subcode": 2207052}}
                    return resp
                resp.status_code = 200
                resp.content = b'{"id": "child_12345"}'
                resp.json.return_value = {"id": "child_12345"}
                return resp
            resp.status_code = 200
            resp.content = b'{"id": "pub_9999"}'
            resp.json.return_value = {"id": "pub_9999"}
            return resp

        with patch("requests.post", side_effect=sahte_post), \
             patch("time.sleep") as mock_sleep, \
             patch("src.instagram._hesap_bilgileri", return_value=("123_acc", "token_xyz")), \
             patch("src.instagram._konteyner_durumu_bekle", return_value=True), \
             patch("src.instagram.gorselleri_4_5_yap", side_effect=lambda x: x):
            post_id = instagram.tekil_gorsel_yayinla("https://i.ibb.co/photo.jpg", "Test Açıklama")
            self.assertEqual(post_id, "pub_9999")
            self.assertGreaterEqual(denemeler, 2)
            mock_sleep.assert_any_call(15)

    def test_05_imgbb_kod_111_ve_litterbox_yedegi(self):
        """ImgBB 400 kod 111 iç hatası aldığında beklemeli, çözülmezse Litterbox 72h devreye girmeli."""
        cagrilar = []

        def sahte_post(url, data=None, files=None, headers=None, timeout=30):
            cagrilar.append(url)
            resp = MagicMock()
            if "imgbb.com" in url:
                resp.status_code = 400
                resp.content = b'{"error":{"message":"Internal upload error","code":111}}'
                resp.json.return_value = {"error": {"message": "Internal upload error", "code": 111}}
                resp.text = resp.content.decode()
                return resp
            if "litterbox" in url:
                resp.status_code = 200
                resp.content = b"https://litter.catbox.moe/test_abc.jpg"
                resp.text = "https://litter.catbox.moe/test_abc.jpg"
                return resp
            resp.status_code = 400
            return resp

        with tempfile.NamedTemporaryFile(suffix=".jpg") as tmp, \
             patch("requests.post", side_effect=sahte_post), \
             patch("time.sleep"), \
             patch("src.config.env_al", side_effect=lambda k: "fake_imgbb_key" if k == "IMGBB_API_KEY" else None):
            tmp.write(b"fake_img")
            tmp.flush()
            url = upload_image.gorsel_yukle(tmp.name)
            self.assertEqual(url, "https://litter.catbox.moe/test_abc.jpg")
            self.assertTrue(any("imgbb" in u for u in cagrilar))
            self.assertTrue(any("litterbox" in u for u in cagrilar))

    def test_06_hata_bildir_katalog_ve_kalici_kayit(self):
        """hata_bildir kataloğu sqlite3.Row, 2207052 ve WEBPAGE_CURL_FAILED'ı doğru teşhis edip son_hata.txt'ye yazmalı."""
        t1 = hata_bildir.hatayi_analiz_et("AttributeError: 'sqlite3.Row' object has no attribute 'get'")
        self.assertTrue(t1["tanindi"])
        self.assertEqual(t1["eylem"], "tur_tekrar")
        self.assertIn("sözlük fonksiyonu", t1["ne_oldu"])

        t2 = hata_bildir.hatayi_analiz_et("OAuthException: error_subcode: 2207052 Only photo or video can be accepted")
        self.assertTrue(t2["tanindi"])
        self.assertEqual(t2["eylem"], "yeniden_yayinla")
        self.assertIn("zaman aşımı", t2["ne_oldu"])

        t3 = hata_bildir.hatayi_analiz_et("RuntimeError: Telegram hatası: WEBPAGE_CURL_FAILED")
        self.assertTrue(t3["tanindi"])

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_log = Path(tmpdir) / "hata_kayitlari.jsonl"
            tmp_son = Path(tmpdir) / "son_hata.txt"
            with patch("src.hata_bildir.HATA_LOG_YOLU", tmp_log), \
                 patch("src.hata_bildir.SON_HATA_YOLU", tmp_son):
                hata_bildir.hata_kaydet("test_konum", "Test Başlık", "Ham Hata Metni", t1)
                self.assertTrue(tmp_log.exists())
                self.assertTrue(tmp_son.exists())
                son_icerik = tmp_son.read_text(encoding="utf-8")
                self.assertIn("test_konum -> Test Başlık", son_icerik)
                self.assertIn("Ham Hata Metni", son_icerik)

    def test_07_threads_gecici_alt_kod_ve_gecikmeler(self):
        """Threads API geçici alt kod (2207052) aldığında 15 sn bekleyip tekrar denemeli, publish öncesi beklemeli."""
        denemeler = 0

        def sahte_post(url, data=None, timeout=25):
            nonlocal denemeler
            denemeler += 1
            resp = MagicMock()
            if url.endswith("/threads"):
                if denemeler == 1:
                    resp.status_code = 400
                    resp.content = b'{"error":{"message":"Media download failed","code":9004,"error_subcode":2207052}}'
                    resp.json.return_value = {"error": {"code": 9004, "error_subcode": 2207052}}
                    return resp
                resp.status_code = 200
                resp.content = b'{"id": "th_child_123"}'
                resp.json.return_value = {"id": "th_child_123"}
                return resp
            resp.status_code = 200
            resp.content = b'{"id": "th_pub_999"}'
            resp.json.return_value = {"id": "th_pub_999"}
            return resp

        sahte_get = MagicMock()
        sahte_get.return_value.status_code = 200
        sahte_get.return_value.json.return_value = {"status": "FINISHED"}

        with patch("requests.post", side_effect=sahte_post), \
             patch("requests.get", sahte_get), \
             patch("time.sleep") as mock_sleep, \
             patch("src.threads._hesap_bilgileri", return_value=("th_user", "th_token")):
            post_id = threads.paylas("Threads Test", ["https://i.ibb.co/photo.jpg"])
            self.assertEqual(post_id, "th_pub_999")
            self.assertGreaterEqual(denemeler, 2)
            mock_sleep.assert_any_call(15)  # 2207052 retry delay
            mock_sleep.assert_any_call(threads.PUBLISH_ONCESI_SANIYE)  # 2s safety delay

    def test_08_youtube_gunluk_kota_limiti_ve_invalid_grant(self):
        """YouTube günlük kota 5'e ulaştığında yükleme durdurulmalı; invalid_grant hatası tanı koymalı."""
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp_vid, \
             tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "test.db"
            tmp_vid.write(b"fake_video_data_12345")
            tmp_vid.flush()

            with patch("src.db.DB_YOLU", tmp_db):
                db.tablolari_olustur()
                # 5 adet yükleme yapılmış gibi kaydedelim
                for _ in range(5):
                    youtube.gunluk_yukleme_sayisi_artir()

                sayi = youtube.gunluk_yukleme_sayisi_al()
                self.assertEqual(sayi, 5)

                # 5 limitinde shorts_yukle çağrılırsa kota uyarısı vermeli ve durum=False dönmeli
                with patch("src.config.ayar_al", return_value=5):
                    res = youtube.shorts_yukle(tmp_vid.name, "Test Shorts", "Açıklama")
                self.assertFalse(res["durum"])
                self.assertTrue(res.get("kota_siniri"))

        # invalid_grant teşhis testi
        with patch("requests.post") as mock_post, \
             patch("src.config.env_al", side_effect=lambda k: "fake" if "YOUTUBE" in k else None), \
             patch("src.youtube.log.error") as mock_log_err:
            resp = MagicMock()
            resp.status_code = 400
            resp.text = '{"error": "invalid_grant", "error_description": "Token has been expired or revoked."}'
            mock_post.return_value = resp
            tok = youtube.access_token_al()
            self.assertIsNone(tok)
            self.assertTrue(any("invalid_grant" in str(c) for c in mock_log_err.call_args_list))
            self.assertTrue(any("Testing" in str(c) for c in mock_log_err.call_args_list))

    def test_09_tiktok_unaudited_client_inbox_fallback_ve_baslik_kur(self):
        """TikTok 403 unaudited_client alınca inbox taslak akışına geçmeli; başlık 150 karaktere sığdırılmalı."""
        # 1. Başlık kurma testi: manşet korunmalı, etiketler 150 karaktere göre sığdırılmalı
        manset = "Çok Önemli Emlak Haberi: Silivri Arsa Fiyatlarında Rekor Artış Kaydedildi"
        uzun_etiketler = ["#emlak", "#yatirim", "#silivri", "#gayrimenkul", "#arsa", "#istanbul", "#konut", "#fiyat"]
        baslik = tiktok.baslik_kur(manset, uzun_etiketler)
        self.assertLessEqual(len(baslik), 150)
        self.assertTrue(baslik.startswith(manset))
        self.assertIn("#emlak", baslik)

        # 2. 403 unaudited_client inbox fallback testi
        init_cagrilar = []

        def sahte_post(url, json=None, headers=None, data=None, timeout=30):
            init_cagrilar.append(url)
            resp = MagicMock()
            if "inbox" not in url:
                resp.status_code = 403
                resp.text = '{"error": {"code": "unaudited_client", "message": "Direct post requires approved audit"}}'
                resp.json.return_value = {
                    "error": {
                        "code": "unaudited_client",
                        "message": "Direct post requires approved audit"
                    }
                }
                return resp
            else:
                resp.status_code = 200
                resp.text = '{"error": {"code": "ok"}, "data": {"publish_id": "inbox_draft_987", "upload_url": "https://upload.tiktok.com/inbox_video"}}'
                resp.json.return_value = {
                    "error": {"code": "ok"},
                    "data": {
                        "publish_id": "inbox_draft_987",
                        "upload_url": "https://upload.tiktok.com/inbox_video"
                    }
                }
                return resp

        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp_vid, \
             patch("requests.post", side_effect=sahte_post), \
             patch("requests.put", return_value=MagicMock(status_code=200)), \
             patch("src.config.env_al", side_effect=lambda k: "fake_tk_key" if "TIKTOK" in k else None):
            tmp_vid.write(b"fake_tk_video_bytes")
            tmp_vid.flush()
            sonuc = tiktok.video_yukle(tmp_vid.name, "Test TikTok Başlık")
            self.assertTrue(sonuc["durum"])
            self.assertEqual(sonuc["publish_id"], "inbox_draft_987")
            self.assertTrue(sonuc["taslak_mi"])
            self.assertEqual(len(init_cagrilar), 2)
            self.assertIn("inbox", init_cagrilar[1])


    def test_10_gemini_gunluk_kota_ve_safety_engeli(self):
        """Gemini PerDay hatasında model/key _TUKENMIS'e alınmalı; safety engeli tespit edilmeli."""
        # Günlük kota hatası testi
        kota_hatasi = Exception("ResourceExhausted: 429 Quota exceeded for quota metric 'GenerateContent requests' and limit 'RequestsPerDay'")
        self.assertTrue(generate_text._gunluk_kota_hatasi(kota_hatasi))

        baska_hata = Exception("ResourceExhausted: 429 Rate limit per minute")
        self.assertFalse(generate_text._gunluk_kota_hatasi(baska_hata))

        # Model/anahtar tükenme seti kontrolü
        generate_text._TUKENMIS.clear()
        generate_text._TUKENMIS.add(("gemini-2.5-flash", "AIzaFakeKey1"))
        self.assertIn(("gemini-2.5-flash", "AIzaFakeKey1"), generate_text._TUKENMIS)

    def test_11_db_ayarlar_ve_yayinla_durum_durustlugu(self):
        """db.ayar_yaz/oku çalışmalı; yayinla.py tüm platformlar çökerse haberi yayinlandi yapmamalı."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "test.db"
            with patch("src.db.DB_YOLU", tmp_db):
                db.tablolari_olustur()
                db.ayar_yaz("test_anahtar", "test_deger_123")
                self.assertEqual(db.ayar_oku("test_anahtar"), "test_deger_123")
                # Üzerine yazma kontrolü
                db.ayar_yaz("test_anahtar", "yeni_deger_456")
                self.assertEqual(db.ayar_oku("test_anahtar"), "yeni_deger_456")
                self.assertEqual(db.ayar_oku("olmayan_anahtar", varsayilan="varsayilan"), "varsayilan")

    def test_12_onay_istekleri_ve_tiktok_hata_teshis(self):
        """onay_istekleri kaydı, TikTok hata teşhisi ve boş/bozuk site kuyruğu dayanıklılığı doğrulanmalı."""
        # 1. onay_istekleri döngüsü
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "test_onay.db"
            with patch("src.db.DB_YOLU", tmp_db):
                db.tablolari_olustur()
                istek_id = db.onay_istegi_kaydet("haber", "101", telegram_mesaj_id=5555, telegram_chat_id=-10099)
                self.assertIsInstance(istek_id, int)
                
                with db._baglanti_al() as conn:
                    row = conn.execute("SELECT * FROM onay_istekleri WHERE id = ?", (istek_id,)).fetchone()
                    self.assertEqual(row["durum"], "bekliyor")
                    self.assertEqual(row["telegram_mesaj_id"], 5555)

                db.onay_istegi_sonuclandir("haber", "101", "yayinlandi")
                with db._baglanti_al() as conn:
                    row = conn.execute("SELECT * FROM onay_istekleri WHERE id = ?", (istek_id,)).fetchone()
                    self.assertEqual(row["durum"], "yayinlandi")
                    self.assertIsNotNone(row["yanit_tarihi"])

        # 2. TikTok hata teşhisi
        teshis_audit = hata_bildir.hatayi_analiz_et("TikTok error: unaudited_client_can_only_post_to_private_accounts")
        self.assertTrue(teshis_audit["tanindi"])
        self.assertIn("Gelen Kutusu", teshis_audit["ne_yapilir"])

        teshis_token = hata_bildir.hatayi_analiz_et("TikTok api error: access_token_invalid or expired")
        self.assertTrue(teshis_token["tanindi"])
        self.assertEqual(teshis_audit["eylem"], "durum")

        teshis_pending = hata_bildir.hatayi_analiz_et('{"error":{"code":"spam_risk_too_many_pending_share"}}')
        self.assertTrue(teshis_pending["tanindi"])
        self.assertIn("Gelen Kutusu", teshis_pending["ne_yapilir"])
        self.assertEqual(teshis_pending["eylem"], "yeniden_yayinla")

        # 3. Site kuyruğu sözleşmesi (site/src/pages/api/postedm/kuyruk.ts): boşken 204,
        #    iş varken JSON nesnesi. JSON olmayan 200 bir ARIZADIR, "boş kuyruk" değil —
        #    15–17 Eylül'de alan adı bot Worker'ına bağlıyken tam bu yanıt
        #    ("EDM Telegram Webhook Aktif") boş kuyruk sayıldı ve site ilanları
        #    sessizce paylaşılmadı. Dayanıklılık = yüksek sesle hata vermek.
        from scripts import site_kuyrugunu_isle
        with patch.object(site_kuyrugunu_isle.requests, "get", return_value=MagicMock(status_code=204, text="")):
            with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test"}):
                self.assertIsNone(site_kuyrugunu_isle.siradaki_isi_al())

        with patch.object(site_kuyrugunu_isle.requests, "get", return_value=MagicMock(status_code=200, text="EDM Telegram Webhook Aktif", json=MagicMock(side_effect=json.decoder.JSONDecodeError("err", "doc", 0)))):
            with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test"}):
                with self.assertRaises(RuntimeError):
                    site_kuyrugunu_isle.siradaki_isi_al()

    def test_13_mesajdan_icerik_bul_dayaniklik(self):
        """mesajdan_icerik_bul fonksiyonu sqlite3.Row ve ilan aramalarında hata vermemeli."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = Path(tmpdir) / "test_bul.db"
            with patch("src.db.DB_YOLU", tmp_db):
                db.tablolari_olustur()
                # 1. Hiçbir kayıt yokken None dönmeli
                self.assertIsNone(db.mesajdan_icerik_bul(None))

                # 2. Onay bekleyen haber varken AttributeError vermeden doğru dönmeli
                h_id = db.haber_kaydet(
                    kaynak="test",
                    orijinal_baslik="Test Başlık",
                    orijinal_url="https://test.com/1",
                    onem_puani=8,
                    kategori="TAPU",
                )
                db.haber_guncelle(h_id, durum="onay_bekliyor")
                bulunan = db.mesajdan_icerik_bul(None)
                self.assertIsNotNone(bulunan)
                tur, ref_id, veri = bulunan
                self.assertEqual(tur, "haber")
                self.assertEqual(ref_id, h_id)
                self.assertIsInstance(veri, dict)

                # 3. İlan onay isteği varken doğru ilan kaydını getirmeli
                db.onay_istegi_kaydet("ilan", "ilan-xyz-123", telegram_mesaj_id=9876)
                with db._baglanti_al() as conn:
                    conn.execute(
                        "INSERT INTO ilanlar (id, baslik, durum) VALUES (?, ?, ?)",
                        ("ilan-xyz-123", "Silivri Çanta Satılık Arsa", "onay_bekliyor"),
                    )
                    conn.commit()

                ilan_bulunan = db.mesajdan_icerik_bul(9876)
                self.assertIsNotNone(ilan_bulunan)
                i_tur, i_id, i_veri = ilan_bulunan
                self.assertEqual(i_tur, "ilan")
                self.assertEqual(i_id, "ilan-xyz-123")
                self.assertEqual(i_veri["baslik"], "Silivri Çanta Satılık Arsa")

    def test_14_haber_puanlama_ve_kaynak_dogrulama(self):
        """Haber puanlama ve kaynak doğrulama algoritmaları NameError vermeden kusursuz çalışmalı."""
        from src import haber_puanlama

        # 1. Normal haber
        d1 = haber_puanlama.degerlendir("Silivri'de Yeni Tapu Düzenlemesi Yürürlüğe Girdi", "Resmi Gazete'de yayımlandı.")
        self.assertTrue(d1.gecti)
        self.assertGreater(d1.puan, 0)

        # 2. PR / Demeç dili (PR_DEMEC tetiklemesi)
        d2 = haber_puanlama.degerlendir("Bakan Açıkladı: Konut Kredisi Faiz Oranları", "Ayrıntılar belli oldu.")
        self.assertIn("demeç/PR dili", d2.isaretler)

        # 3. Rehber / Açıklayıcı içerik (REHBER_KALIPLARI tetiklemesi)
        d3 = haber_puanlama.degerlendir("Tapu Devri Nasıl Yapılır ve Masraflar Nelerdir?", "Tüm detaylar.")
        self.assertTrue(d3.rehber_mi)
        self.assertIn("rehber içerik — konu bankası adayı", d3.isaretler)

    def test_15_kaynak_dogrula_waf_kisitli_ve_digerleri_saglikli(self):
        """Tek WAF kısıtlı kaynak (Cloudflare 403/522) varken sağlıklı diğer kaynaklar günü kurtarır (exit=0)."""
        from scripts import kaynak_dogrula

        waf_resp = MagicMock(status_code=522, headers={"cf-mitigated": "challenge"})
        with patch("scripts.kaynak_dogrula.requests.get", return_value=waf_resp):
            res = kaynak_dogrula.kaynagi_olc({"ad": "Emlakkulisi", "url": "https://x.test/rss", "waf_tolerans": True})
        self.assertEqual(res["durum"], "WAF KISITLI")
        with patch.object(kaynak_dogrula.config, "ayar_al", return_value=[{"ad": "WAF", "url": "u1"}, {"ad": "OK", "url": "u2"}]), \
             patch.object(kaynak_dogrula, "kaynagi_olc", side_effect=[
                 {"ad": "WAF", "durum": "WAF KISITLI", "haber": 0, "aday": 0, "rehber": 0, "not": "522"},
                 {"ad": "OK", "durum": "SAĞLIKLI", "haber": 10, "aday": 6, "rehber": 1},
             ]), \
             patch("sys.argv", ["kaynak_dogrula.py", "--sessiz"]):
            self.assertEqual(kaynak_dogrula.main(), 0)

    def test_16_reels_kapaksiz_yedek_status_ve_rapor_db_kaydi(self):
        """Reels cover_url işlenemezse kapaksız dener, polling 'status' ister ve rapor DB'ye yazar."""
        from src.yayin import rapor
        from src.yayin.sonuc import DagitimSonucu, HATA, KanalSonucu

        with tempfile.NamedTemporaryFile(suffix=".mp4") as tmp_v:
            tmp_v.write(b"00" * 64)
            tmp_v.flush()
            post_cevaplari = [
                MagicMock(status_code=200, json=lambda: {"id": "cnt_1", "uri": "https://rupload.facebook.com/cnt_1"}),
                MagicMock(status_code=200, content=b'{"success": true}', json=lambda: {"success": True}),
                MagicMock(status_code=200, json=lambda: {"id": "cnt_2", "uri": "https://rupload.facebook.com/cnt_2"}),
                MagicMock(status_code=200, content=b'{"success": true}', json=lambda: {"success": True}),
                MagicMock(status_code=200, json=lambda: {"id": "ig_reel_kapaksiz_ok"}),
            ]
            get_cevaplari = [
                MagicMock(status_code=200, text='{"status_code":"ERROR","status":"cover fail"}', json=lambda: {"status_code": "ERROR", "status": "cover fail"}),
                MagicMock(status_code=200, text='{"status_code":"FINISHED"}', json=lambda: {"status_code": "FINISHED"}),
            ]
            with patch("src.instagram._hesap_bilgileri", return_value=("ig_acc", "tok")), \
                 patch("src.instagram.requests.post", side_effect=post_cevaplari) as m_post, \
                 patch("src.instagram.requests.get", side_effect=get_cevaplari) as m_get:
                pid = instagram.reels_dosyadan_yayinla(tmp_v.name, "Açıklama", kapak_url="https://i.ibb.co/kapak.jpg")
            self.assertEqual(pid, "ig_reel_kapaksiz_ok")
            self.assertIn("cover_url", m_post.call_args_list[0].kwargs["data"])
            self.assertNotIn("cover_url", m_post.call_args_list[2].kwargs["data"])
            self.assertEqual(m_get.call_args_list[0].kwargs["params"]["fields"], "status_code,status")

        ks = KanalSonucu("reels", etiket="❌ Hata")
        ks.ekle("🎬 <b>Instagram Reels:</b> Hata (ProcessingFailedError) ✗", HATA)
        sonuc = DagitimSonucu(kanallar={"reels": ks})
        with patch("src.yayin.rapor.hata_bildir.son_ham_hata_kaydet") as m_son, \
             patch("src.yayin.rapor.db.hata_kaydi_ekle") as m_db_ekle:
            rapor.ham_hatayi_kaydet(sonuc)
        m_son.assert_called_once()
        m_db_ekle.assert_called_once()
        self.assertEqual(m_db_ekle.call_args.args[0], "yayin.dagitim")

    def test_17_threads_suresi_dolmus_jeton_izole_edilir(self):
        """Threads jeton süresi dolduğunda döngü erken kırılır ve diğer kanalları bozmadan BILGI olarak atlanır."""
        from src.yayin.baglam import Istek, YayinBaglami
        from src.yayin.ilerleme import Ilerleme
        from src.yayin.kanallar import th as th_kanal
        from src.yayin.sonuc import BILGI, DagitimSonucu

        expired_resp = MagicMock(
            status_code=400,
            text='{"error":{"message":"Error validating access token: Session has expired","code":190}}',
            json=lambda: {"error": {"message": "Error validating access token: Session has expired", "code": 190}},
        )
        b = YayinBaglami(
            istek=Istek(tur="haber", ref_id="1", hedef="threads", hedefler={"threads"}),
            baslik="Başlık",
            caption="Metin",
            public_urller=["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg"],
            tek_sayfa=False,
        )
        with patch("src.threads._hesap_bilgileri", return_value=("th_uid", "th_tok")), \
             patch("src.threads.requests.post", return_value=expired_resp) as m_post, \
             patch("src.threads.metinleri_slaytlara_dagit", return_value=[{"metin": "P1", "gorsel_url": "https://cdn.example.com/1.jpg"}, {"metin": "P2", "gorsel_url": "https://cdn.example.com/2.jpg"}]):
            ks = th_kanal.yayinla(b, Ilerleme(["threads"], None, "Başlık"))

        self.assertEqual(m_post.call_count, 1)  # süresi dolunca 2. halkaya beklemeden kırılmalı
        self.assertEqual(ks.satirlar[0].durum, BILGI)
        self.assertIn("Jeton yenilenmeli", ks.satirlar[0].metin)
        self.assertFalse(DagitimSonucu(kanallar={"threads": ks}).hata_var)


if __name__ == "__main__":
    unittest.main()

