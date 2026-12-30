"""tests/test_instabot_tam_parite.py — Instabot tam mimari paritesi entegrasyon & birim testleri."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

os.environ.setdefault("POSTEDM_TEST_MODU", "1")

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from src import (
    config,
    db,
    fetch_article,
    generate_text,
    gorsel_denetim,
    haber_oneri,
    haber_puanlama,
    otomatik_onay,
    ozel_icerik,
    secim,
    ses,
    sozluk_arsivi,
    video,
)
from src.yayin import calistir as yayin_calistir


class TestInstabotTamParite(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db = Path(self.tmpdir.name) / "test_instabot_parite.db"
        self.db_patch = patch("src.db.DB_YOLU", self.tmp_db)
        self.db_patch.start()
        db.tablolari_olustur()

    def tearDown(self):
        self.db_patch.stop()
        self.tmpdir.cleanup()

    def test_01_db_instabot_sutunlari_ve_red_gunlugu(self):
        with db._baglanti_al() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(haberler)").fetchall()}
        for beklenen in (
            "paylasim_puani", "oneri_gonderildi", "sadece_tur", "slayt_ozet",
            "gorsel_konu", "gorsel_ozne_tipi", "gorsel_baglam", "gorsel_kaynagi",
            "foto_atif", "odak_x_yuzde", "odak_kilitli", "golge_karar",
            "agirlik", "atlanma_zamani", "daha_once_yayinlandi", "son_dakika",
            "tur", "yayin_kanallari", "gonderim_zamani",
        ):
            self.assertIn(beklenen, cols, f"Eksik DB sütunu: {beklenen}")

        with db._baglanti_al() as conn:
            conn.execute(
                "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, eklenme_tarihi, durum) "
                "VALUES ('Test', 'Test Manşet', 'https://ornek.test/1', ?, 'onay_bekliyor')",
                (datetime.now(timezone.utc).isoformat(),),
            )
            hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            conn.commit()

        db.odak_kaydet(hid, 20, kilitle=True)
        h = db.haber_getir(hid)
        self.assertEqual(h["odak_x_yuzde"], 20)
        self.assertEqual(h["odak_kilitli"], 1)

        db.red_gunlugu_ekle(hid, "hata", "telegram", h["orijinal_baslik"], "TAPU")
        redler = db.son_redler(limit=5)
        self.assertEqual(len(redler), 1)
        self.assertEqual(redler[0]["neden"], "hata")

    def test_02_sozluk_6_gun_ve_genisletilmis_puanlama(self):
        self.assertEqual(sozluk_arsivi.YAYIN_ARALIK_GUN, 6)
        d_tcmb = haber_puanlama.degerlendir("TCMB faiz kararını açıkladı: konut kredilerine yeni düzenleme", "Bankalar faiz oranını güncelledi.")
        self.assertGreaterEqual(d_tcmb.puan, 5)
        d_asgari = haber_puanlama.degerlendir("Asgari ücret, enflasyon ve kira artış oranı açıklandı", "2026 yılı emlak ve kira piyasasına etkisi.")
        self.assertGreaterEqual(d_asgari.puan, 5)

    def test_03_link_karti_filtresi_ve_ai_foto_editoru(self):
        html_ornek = """
        <html><head><meta property="og:image" content="https://cdn.site.tr/kapak.jpg"></head>
        <body>
          <article>
            <h1>Merkez Bankası Konut Kredisi Düzenlemesi</h1>
            <img src="/uploads/merkez-bankasi-konut.jpg" alt="Haber içi fotoğraf">
          </article>
          <aside class="related-posts">
            <a href="https://site.tr/bambaska-bir-haber-123">
              <img src="https://cdn.site.tr/yanlis-kardes.jpg" alt="Alakasız öneri">
            </a>
          </aside>
        </body></html>
        """
        from bs4 import BeautifulSoup as _BS
        soup = _BS(html_ornek, "html.parser")
        urller = fetch_article._corbadan_gorsel_adaylari(
            soup, "https://site.tr/merkez-bankasi-konut-kredisi-duzenlemesi", azami=8
        )
        self.assertIn("https://cdn.site.tr/kapak.jpg", urller)
        self.assertIn("https://site.tr/uploads/merkez-bankasi-konut.jpg", urller)
        self.assertNotIn("https://cdn.site.tr/yanlis-kardes.jpg", urller)

        self.assertEqual(gorsel_denetim.MODELLER[0], "gemini-3.7-flash")
        self.assertEqual(gorsel_denetim.MODELLER[-1], "gemini-3.8-flash")
        img1 = Image.new("RGB", (600, 400), (10, 20, 30))
        img2 = Image.new("RGB", (800, 600), (40, 50, 60))
        sahte_editor = {
            "en_iyi_id": 1,
            "en_iyi_puan": 9,
            "odak_x_yuzde": 35,
            "gerekce": "En net",
            "degerlendirmeler": [
                {"id": 0, "puan": 5, "yazili_banner_mi": False, "konu_uygun_mu": True},
                {"id": 1, "puan": 9, "yazili_banner_mi": False, "konu_uygun_mu": True},
            ],
        }
        with patch("src.gorsel_denetim._anahtarlar", return_value=["fake-key"]), \
             patch("src.gorsel_denetim._gemini_json_cagir", return_value=(sahte_editor, "")):
            sec = gorsel_denetim.en_iyi_gorseli_sec(
                [{"url": "https://cdn.site.tr/a.jpg", "foto": img1, "kaynak": "og"},
                 {"url": "https://cdn.site.tr/b.jpg", "foto": img2, "kaynak": "article"}],
                "Merkez Bankası Konut Kredisi",
                konu="konut",
            )
        self.assertEqual(sec["en_iyi_id"], 1)
        self.assertEqual(sec["odak_x_yuzde"], 35)

    def test_04_sekiz_parca_ses_bankasi_ve_videolar(self):
        self.assertEqual((video.DETAY_ASGARI_SN, video.DETAY_AZAMI_SN), (2.8, 3.5))
        s = ses.fon_muzigi_sec({"manset": "SON DAKİKA: Kredi oranları düştü", "kategori": "EKONOMİ"})
        self.assertIn("Sascha Ende", s["atif"])
        self.assertTrue(Path(s["yol"]).exists())
        s_calm = ses.fon_muzigi_sec({"manset": "Sakin mevzuat rehberi", "kategori": "REHBER"})
        self.assertTrue(Path(s_calm["yol"]).exists())

    def test_05_gizli_oncelik_kumeleme_ve_toplu_puanlama(self):
        taze = datetime.now(timezone.utc).isoformat()
        h1 = {"id": 1, "onem_puani": 8, "paylasim_puani": 9, "kategori": "EKONOMI", "orijinal_baslik": "Konut kredisi faizi %2.59 oldu!", "yayin_tarihi": taze}
        h2 = {"id": 2, "onem_puani": 8, "paylasim_puani": None, "kategori": "GENEL", "orijinal_baslik": "Genel değerlendirme açıklaması", "yayin_tarihi": taze}
        self.assertGreater(secim.gizli_oncelik(h1, mutabakat=2), secim.gizli_oncelik(h2, mutabakat=1))

        benzer1 = dict(h1, orijinal_baslik="Konut kredisi faiz oranlarında yeni indirim kararı açıklandı")
        benzer2 = dict(h2, id=3, onem_puani=7, orijinal_baslik="Konut kredisi faiz oranlarında yeni indirim kararı duyuruldu")
        kumeler = haber_oneri._kume_tekillestir([benzer1, benzer2])
        self.assertEqual(len(kumeler), 1)
        self.assertGreaterEqual(kumeler[0].get("mutabakat", 1), 2)

        with patch("src.generate_text._toplu_gemini_puan_cagir", return_value={"puanlar": [{"no": 1, "puan": 9, "paylasim": 8}]}):
            puanlar = generate_text.basliklari_puanla([h1], config.AYARLAR)
        self.assertEqual(puanlar[1], (9, 8))

    def test_06_otomatik_onay_kapisi_ve_golge_mod(self):
        taze = datetime.now(timezone.utc).isoformat()
        with db._baglanti_al() as conn:
            haber = {
                "id": 42,
                "orijinal_baslik": "Tapu Harcı Düzenlemesi Yürürlükte",
                "manset": "TAPU HARCI DÜZENLEMESİ",
                "orijinal_ozet": "Resmi Gazete'de yayımlanan kararla yeni muafiyet başladı.",
                "makale_metni": "Resmi Gazete'de yayımlanan kararla konut alıcıları için yeni muafiyet düzenlemesi resmen yürürlüğe girdi. " * 6,
                "kategori": "TAPU_VE_HUKUK",
                "onem_puani": 9,
                "paylasim_puani": 8,
                "agirlik": 9,
                "kaynak": "AA",
                "yayin_tarihi": taze,
                "slayt_yollari": '["/tmp/a.jpg"]',
                "detay_metni": json.dumps({"manset": "TAPU HARCI DÜZENLEMESİ", "spot": "Yeni düzenleme", "format_turu": "dailybrief"}),
            }
            # Test modunda fail-closed çalışır
            ok_test, _ = otomatik_onay.otomatik_yayinlanabilir(conn, haber, config.AYARLAR)
            self.assertFalse(ok_test)

            # Üretim benzeri K0-K4 geçişi (K3 mocked LLM tutarlı)
            sahte_resp = MagicMock(status_code=200)
            sahte_resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"tutarli": true, "gerekce": "Tutarlı"}'}]}}]}
            with patch("src.config.test_modu", return_value=False), \
                 patch("src.generate_text._anahtarlari_al", return_value=[("GEMINI_API_KEY", "fake")]), \
                 patch("requests.post", return_value=sahte_resp), \
                 patch("src.dogrula.icerigi_denetle", return_value=[]):
                ok_prod, rapor = otomatik_onay.otomatik_yayinlanabilir(conn, haber, config.AYARLAR)
        self.assertTrue(ok_prod, f"K0-K4 geçmeliydi: {rapor}")

    def test_07_saatlik_dongu_populer_bulten_ve_aksiyonlar(self):
        taze = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        with db._baglanti_al() as conn:
            haberler_ek = [
                ("Ajans1", "Silivri Yeni İmar Planı Düzenlemesi Onaylandı", "https://ornek.tr/h1", 9),
                ("Ajans2", "TCMB Konut Kredisi Faiz Kararını Açıkladı", "https://ornek.tr/h2", 8),
            ]
            for kaynak, baslik, url, p in haberler_ek:
                conn.execute(
                    "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni, yayin_tarihi, eklenme_tarihi, onem_puani, paylasim_puani, kategori, durum) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'EMLAK', 'yeni')",
                    (kaynak, baslik, url,
                     f"{baslik} ile ilgili resmi açıklama yapıldı.",
                     f"{baslik} kapsamında piyasa ve mevzuat detayları paylaşıldı. " * 2,
                     taze, taze, p, p),
                )
            conn.commit()

        with patch("src.fetch_news.rss_tara", return_value=[]), \
             patch("src.generate_text.basliklari_populerlik_puanla", return_value={1: 10, 2: 7}), \
             patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 777}):
            adet = haber_oneri.populer_onerileri_gonder(tara=True)
        self.assertEqual(adet, 2)

        with patch("src.fetch_news.rss_tara", return_value=[]), \
             patch("src.generate_text.konudan_uret", return_value={"manset": "KAHVE BÜLTENİ", "spot": "Günün özeti", "format_turu": "dailybrief", "caption_instagram": "C", "caption_threads": "T"}), \
             patch("src.telegram.akislar.onay.haber_onayina_sun", return_value=True):
            bid = haber_oneri.kahve_bulteni_derle(tara=False)
        self.assertIsNotNone(bid)

        # cope_neden:hata -> red_gunlugu kaydı + iptal
        with patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 778}), \
             patch("src.telegram.akislar.kapi.yayin_kapisi", return_value=(True, [])), \
             patch("src.konu_bankasi.konuyu_havuza_iade_et", return_value=0):
            yayin_calistir(["--tur", "haber", "--id", "1", "--hedef", "cope_neden:hata"])
        self.assertEqual(db.haber_getir(1)["durum"], "iptal")
        self.assertEqual(db.son_redler(limit=1)[0]["neden"], "hata")

        # foto_odak:sol & foto_odak:kilitle
        with patch("src.telegram.akislar.onay.haber_onayina_sun", return_value=True), \
             patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 779}):
            yayin_calistir(["--tur", "haber", "--id", "2", "--hedef", "foto_odak:sol"])
        h2 = db.haber_getir(2)
        self.assertEqual(h2["odak_x_yuzde"], 20)
        self.assertEqual(h2["odak_kilitli"], 1)

        with patch("src.generate_text.konudan_uret", return_value={"manset": "ÖZEL FOTO", "spot": "Deneme", "format_turu": "dailybrief", "caption_instagram": "C", "caption_threads": "T"}), \
             patch("src.telegram.akislar.onay.haber_onayina_sun", return_value=True), \
             patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 780}):
            fid = ozel_icerik.fotodan_ozel_icerik_uret("fake_file_id", "Silivri sahil parsel düzenlemesi incelendi.")
        self.assertIsNotNone(fid)
        self.assertEqual(db.haber_getir(fid)["odak_kilitli"], 1)

    def test_audit_parite_buglari_duzeltildi(self):
        """683c4edd, 49319117 HTML/odak-kilidi ve oto-plan kart butonları."""
        from types import SimpleNamespace
        from PIL import Image as PILImage
        from src import gorsel_denetim, haber_oneri, otomatik_onay, secim
        from src.cizim import stok
        from scripts.yayinla import calistir as yayin_calistir

        # 1) 683c4edd: Tek özel isim + tek genel kelime yalancı mükerrer üretmemeli
        i1 = secim.konu_imzasi("Silivri konut satışları yılın ilk çeyreğinde yükseldi")
        i2 = secim.konu_imzasi("Silivri arsa piyasasında yeni imar düzenlemesi açıklandı")
        self.assertFalse(secim.olay_tekrari_mi(i1, i2, ortak_esik=1, gecmis_esik=3, tek_ozel_ve_kelime=True))
        i3 = secim.konu_imzasi("Silivri konut satışları beklentinin üzerine çıktı")
        self.assertTrue(secim.olay_tekrari_mi(i1, i3, ortak_esik=2, gecmis_esik=3, tek_ozel_ve_kelime=True))

        # 2) 49319117: _foto_indir_veya_ac HTML Content-Type'ı reddetmeli & GorselDenetim AA/TRT istisnalı olmalı
        stok._basarisiz_gorsel_urlleri.clear()
        html_resp = SimpleNamespace(status_code=200, headers={"Content-Type": "text/html; charset=utf-8"}, content=b"<html></html>")
        with patch("src.cizim.stok.requests.get", return_value=html_resp):
            self.assertIsNone(stok._foto_indir_veya_ac("https://example.com/sahte.jpg"))
        self.assertIn("https://example.com/sahte.jpg", stok._basarisiz_gorsel_urlleri)
        self.assertIn("çoklu bölünmüş kolaj", gorsel_denetim.FOTO_EDITORU_ISTEM)

        # 3) _oto_zamanli_planla kartı doğru ID ve callback_data basmalı + oto_plan_iptal temizlenmeli
        taze_iso = datetime.now(timezone.utc).isoformat()
        with db._baglanti_al() as conn:
            cur = conn.execute(
                "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni, "
                "yayin_tarihi, eklenme_tarihi, onem_puani, paylasim_puani, kategori, durum, manset, slayt_yollari) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'emlak', 'onay_bekliyor', ?, ?)",
                ("Emlakkulisi", "Test Emlak Haberi", "https://emlak.test/99", "Özet", "Makale",
                 taze_iso, taze_iso, 8, 8, "Test Başlık", json.dumps(["s1.jpg", "s2.jpg"])),
            )
            hid = cur.lastrowid
            conn.commit()
        haber = db.haber_getir(hid)
        gonderilen = {}
        def sahte_mesaj(metin, **kw):
            gonderilen["metin"] = metin
            gonderilen["markup"] = kw.get("reply_markup")
            return 999
        with patch("src.telegram.akislar.onay_slayt.mevcut_slaytlar", return_value=["s1.jpg", "s2.jpg"]), \
             patch("src.telegram.akislar.onay_slayt.cdn_yukle", return_value=["https://cdn.test/1.jpg", "https://cdn.test/2.jpg"]), \
             patch("src.telegram.istemci.mesaj_gonder", side_effect=sahte_mesaj):
            ok = haber_oneri._oto_zamanli_planla(haber, ["K0 ✓"], dakika=30)
        self.assertTrue(ok)
        self.assertIn(f"#{hid}", gonderilen["metin"])
        buton_cbleri = [b["callback_data"] for b in gonderilen["markup"]["inline_keyboard"][0]]
        self.assertEqual(buton_cbleri[1], f"oto_plan_iptal:{hid}")
        self.assertTrue(buton_cbleri[0].startswith("onayla:haber:reels,"))
        self.assertIn("ses_muzikli", buton_cbleri[0])
        self.assertTrue(buton_cbleri[0].endswith(f":{hid}"))
        self.assertLessEqual(len(buton_cbleri[0].encode("utf-8")), 64)
        self.assertTrue(otomatik_onay.oto_planli_mi(999))

        yayin_calistir(["--tur", "haber", "--id", str(hid), "--mesaj-id", "999", "--hedef", "plan_iptal"])
        self.assertIsNone(db.haber_getir(hid)["planlanan_yayin"])
        self.assertFalse(otomatik_onay.oto_planli_mi(999))

        # 4) foto_degistir odak kilidini açmalı
        db.odak_kaydet(hid, 20, kilitle=True)
        self.assertEqual(db.haber_getir(hid)["odak_kilitli"], 1)
        with patch("src.telegram.akislar.onay.haber_onayina_sun", return_value=True), \
             patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 998}):
            yayin_calistir(["--tur", "haber", "--id", str(hid), "--hedef", "foto_degistir"])
        self.assertEqual(db.haber_getir(hid)["odak_kilitli"], 0)

    def test_gemini_kota_tasarrufu_ve_tukenmis_takibi(self):
        """Ücretsiz Gemini kotası korumaları: erken K0/ban elemesi, tekil K3, hızlı toplu puanlama, _TUKENMIS."""
        from src import capraz_denetim, dogrula, gorsel_denetim, haber_triyaj

        taze_iso = datetime.now(timezone.utc).isoformat()
        with db._baglanti_al() as conn:
            cur1 = conn.execute(
                "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni, "
                "yayin_tarihi, eklenme_tarihi, onem_puani, paylasim_puani, kategori, durum) "
                "VALUES ('AA', 'Siyasette yeni polemik ve parti tartışması', 'https://a.test/1', 'Özet', 'Makale', ?, ?, 9, 9, 'turkiye', 'yeni')",
                (taze_iso, taze_iso),
            )
            ban_id = cur1.lastrowid
            cur2 = conn.execute(
                "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni, "
                "yayin_tarihi, eklenme_tarihi, onem_puani, paylasim_puani, kategori, durum) "
                "VALUES ('TRT', 'Konut kredisi faiz oranlarında yeni adım', 'https://a.test/2', 'Özet', 'Makale', ?, ?, 8, 8, 'ekonomi', 'yeni')",
                (taze_iso, taze_iso),
            )
            puan_id_1 = cur2.lastrowid
            cur3 = conn.execute(
                "INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni, "
                "yayin_tarihi, eklenme_tarihi, onem_puani, paylasim_puani, kategori, durum) "
                "VALUES ('TRT', 'İmar yönetmeliğinde emsal karar açıklandı', 'https://a.test/3', 'Özet', 'Makale', ?, ?, 8, 0, 'emlak', 'yeni')",
                (taze_iso, taze_iso),
            )
            puan_id_2 = cur3.lastrowid
            conn.commit()

        try:
            # 1) _oto_yayin_degerlendir: ban/K0 varken triyaj ve konudan_uret HİÇ çağrılmamalı
            ban_satiri = db.haber_getir(ban_id)
            with patch("src.config.test_modu", return_value=False), \
                 patch("src.otomatik_onay.ban_riski_var_mi", return_value=(True, "siyaset")), \
                 patch.object(haber_triyaj, "triyaj_et") as mock_triyaj, \
                 patch.object(generate_text, "konudan_uret") as mock_uret:
                sonuc = haber_oneri._oto_yayin_degerlendir([ban_satiri])
            self.assertIsNone(sonuc)
            mock_triyaj.assert_not_called()
            mock_uret.assert_not_called()
            self.assertIn(ban_id, haber_oneri._oto_elendi_oku())

            # 2) katman3_llm_capraz 429 PerDay -> _TUKENMIS işaretler; sonraki çağrıda atlanır
            generate_text._TUKENMIS.clear()
            dogrula._K3_TEMIZ_ONBELLEK.clear()
            gunluk_429 = MagicMock(status_code=429)
            gunluk_429.json.return_value = {"error": {"message": "Quota exceeded GenerateRequestsPerDayPerProjectPerModel-FreeTier"}}
            ok_200 = MagicMock(status_code=200)
            ok_200.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"tutarli": true, "gerekce": "Tutarlı"}'}]}}]}
            h_k3 = {
                "id": puan_id_1,
                "manset": "Konut Kredisi Düzenlemesi",
                "orijinal_baslik": "Konut kredisi faiz oranlarında yeni adım",
                "makale_metni": "Bankalar konut kredisi faiz oranlarını güncelledi. " * 10,
                "orijinal_ozet": "Kredi düzenlemesi.",
            }
            cagrilar = []
            def sahte_post(url, headers=None, **kw):
                cagrilar.append(url)
                return gunluk_429 if len(cagrilar) == 1 else ok_200

            with patch("src.config.test_modu", return_value=False), \
                 patch("src.generate_text._anahtarlari_al", return_value=[("birincil", "k1")]), \
                 patch("src.otomatik_onay.requests.post", side_effect=sahte_post):
                ok_k3, _ = otomatik_onay.katman3_llm_capraz(h_k3, config.AYARLAR)
            self.assertTrue(ok_k3)
            self.assertGreaterEqual(len(generate_text._TUKENMIS), 1)
            self.assertEqual(len(cagrilar), 2)

            # 3) K3 az önce geçtiyse dogrula.icerigi_denetle(anlam=True) ikinci LLM çağrısı yapmamalı
            veri_kapi = {"manset": "Konut Kredisi Düzenlemesi", "spot": "Bankalar faiz oranlarını güncelledi."}
            with patch.object(capraz_denetim, "denetle") as mock_cd:
                dogrula.icerigi_denetle(veri_kapi, h_k3, anlam=True)
            mock_cd.assert_not_called()

            # 4) gorsel_denetim 429 PerDay -> _TUKENMIS işaretler
            generate_text._TUKENMIS.clear()
            with patch.object(gorsel_denetim, "_anahtarlar", return_value=["vk1"]), \
                 patch.object(gorsel_denetim.requests, "post", side_effect=[gunluk_429, ok_200]) as vpost:
                _res, _err = gorsel_denetim._gemini_json_cagir(
                    [{"text": "x"}], {"type": "object"}, ["gemini-3.8-flash", "gemini-3.6-flash"], ["vk1"]
                )
            self.assertTrue(any(m == "gemini-3.8-flash" for m, _ in generate_text._TUKENMIS))
            with patch.object(gorsel_denetim, "_anahtarlar", return_value=["vk1"]), \
                 patch.object(gorsel_denetim.requests, "post", return_value=ok_200) as vpost2:
                gorsel_denetim._gemini_json_cagir(
                    [{"text": "x"}], {"type": "object"}, ["gemini-3.8-flash", "gemini-3.6-flash"], ["vk1"]
                )
            self.assertNotIn("gemini-3.8-flash", vpost2.call_args[0][0])

            # 5) _toplu_gemini_puan_cagir önce MODELLER_HIZLI[0] kullanmalı (3.8-flash yerine)
            generate_text._TUKENMIS.clear()
            puan_200 = MagicMock(status_code=200)
            puan_200.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"puanlar": [{"no": 1, "puan": 8, "paylasim": 0}]}'}]}}]}
            with patch("src.config.test_modu", return_value=False), \
                 patch("src.generate_text._anahtarlari_al", return_value=[("birincil", "k1")]), \
                 patch.object(generate_text.requests, "post", return_value=puan_200) as ppost:
                generate_text._toplu_gemini_puan_cagir("puanla", config.AYARLAR)
            self.assertIn(generate_text.MODELLER_HIZLI[0], ppost.call_args[0][0])

            # 6) toplu_haberleri_puanla paylaşım=0 dönen/atlanan satırları paylasim_puani=1 yaparak döngüyü keser
            with patch("src.config.test_modu", return_value=False), \
                 patch("src.secim.oneri_adaylari", return_value=[db.haber_getir(puan_id_2)]), \
                 patch("src.generate_text.basliklari_puanla", return_value={puan_id_2: (8, 0)}):
                islenen = haber_oneri.toplu_haberleri_puanla(taze_saat=12)
            self.assertEqual(islenen, 1)
            self.assertEqual(db.haber_getir(puan_id_2)["paylasim_puani"], 1)

            # 7) K2 (ikinci kaynak) geçmezse K3/K5 LLM/Vision kotası HİÇ harcanmamalı
            k2_ret_haber = {
                "id": puan_id_2,
                "orijinal_baslik": "Konut kredisi oranlarında yeni adım",
                "manset": "Konut kredisi oranlarında yeni adım",
                "orijinal_ozet": "Özet " * 10,
                "makale_metni": "Resmi karar kapsamında konut kredisi detayları paylaşıldı. " * 6,
                "kategori": "EKONOMI",
                "onem_puani": 9,
                "paylasim_puani": 9,
                "agirlik": 5,
                "kaynak": "Zayıf Blog",
                "yayin_tarihi": taze_iso,
                "slayt_yollari": '["/tmp/a.jpg"]',
                "detay_metni": json.dumps({"manset": "Konut kredisi", "spot": "Özet", "format_turu": "dailybrief"}),
            }
            with db._baglanti_al() as conn:
                with patch.object(otomatik_onay, "katman3_llm_capraz") as mock_k3, \
                     patch.object(otomatik_onay, "katman_gorsel_guvenligi") as mock_k5:
                    ok_ret, rapor_ret = otomatik_onay.otomatik_yayinlanabilir(
                        conn, k2_ret_haber, config.AYARLAR, gorsel_kontrol=True
                    )
            self.assertFalse(ok_ret)
            self.assertTrue(any("K2 İkinci kaynak" in r for r in rapor_ret))
            mock_k3.assert_not_called()
            mock_k5.assert_not_called()

            # 8) Günlük oto-yayın üst tavanı (rutin + acil) dolunca onerileri_gonder toplu_haberleri_puanla çağırmamalı
            ust_tavan = haber_oneri.OTO_GUNLUK_AZAMI + int(config.ayar_al("haberler.oto_acil_ek_pay", 1) or 0)
            with patch.object(haber_oneri, "bekleyen_oto_planlari_yayinla", return_value=0), \
                 patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=ust_tavan), \
                 patch.object(haber_oneri, "toplu_haberleri_puanla") as mock_toplu, \
                 patch.object(haber_oneri, "_bugun_onerilen", return_value=haber_oneri.GUNLUK_AZAMI):
                oto_sonuc = haber_oneri.onerileri_gonder(tara=False, oto_yayin=True)
            self.assertEqual(oto_sonuc, 0)
            mock_toplu.assert_not_called()

            # 9) Öneri sınırı (25) dolsa bile oto-yayın kotası açıkken _oto_yayin_degerlendir çalışmalı
            with patch.object(haber_oneri, "bekleyen_oto_planlari_yayinla", return_value=0), \
                 patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=0), \
                 patch.object(haber_oneri, "toplu_haberleri_puanla", return_value=0), \
                 patch.object(haber_oneri, "_bugun_onerilen", return_value=haber_oneri.GUNLUK_AZAMI), \
                 patch.object(haber_oneri, "adaylari_sec", return_value=[{"id": puan_id_1, "onem_puani": 9}]) as mock_sec, \
                 patch.object(haber_oneri, "_oto_yayin_degerlendir", return_value={"id": puan_id_1}) as mock_oto_deg:
                oto_sonuc_2 = haber_oneri.onerileri_gonder(tara=False, oto_yayin=True)
            self.assertEqual(oto_sonuc_2, 0)
            mock_sec.assert_called_once()
            mock_oto_deg.assert_called_once()

            # 10) Makale gövdesi boş (/foto-galeri/ vb.) adaylarda Gemini harcanmaz, tam metinli adaya geçilir
            bos_hid = db.haber_kaydet(
                kaynak="Ekonomim",
                orijinal_baslik="Ekonomim foto galeri zam tahmini",
                orijinal_url="https://ekonomim.test/foto-galeri/1",
                yayin_tarihi=taze_iso,
                kategori="EKONOMI",
                onem_puani=10,
                orijinal_ozet="Kısa tanıtım.",
                makale_metni="",
                agirlik=8,
            )
            tam_hid = db.haber_kaydet(
                kaynak="CNN Türk Ekonomi",
                orijinal_baslik="Silivri konut projesi ihalesi tamamlandı",
                orijinal_url="https://cnnturk.test/haber/2",
                yayin_tarihi=taze_iso,
                kategori="EMLAK",
                onem_puani=9,
                orijinal_ozet="Özet",
                makale_metni="Silivri konut projesi kapsamında resmi ihale süreci sonuçlandı ve teslim takvimi açıklandı. " * 6,
                agirlik=8,
            )
            with patch("src.config.test_modu", return_value=False), \
                 patch("src.haber_oneri._acil_aninda_saat_uygun_mu", return_value=True), \
                 patch("src.telegram_bot.oto_yayin_modu_acik_mi", return_value=True), \
                 patch("src.telegram_bot.bot_duraklatildi_mi", return_value=(False, "")), \
                 patch("src.fetch_article.makale_metni_cek", return_value=""), \
                 patch("src.fetch_article.haber_gorsel_adaylari_cek", return_value=[]), \
                 patch("src.haber_triyaj.triyaj_et", return_value={"kod": "H", "baslik": "x", "_makale": "m"}) as m_triyaj, \
                 patch("src.generate_text.konudan_uret", return_value={"manset": "Silivri İhalesi", "spot": "Özet", "format_turu": "dailybrief", "caption_instagram": "C", "caption_threads": "T"}) as m_uret, \
                 patch("src.otomatik_onay.otomatik_yayinlanabilir", return_value=(True, ["✓ ok"])), \
                 patch("src.telegram_bot.haber_onayina_sun", return_value=True):
                secilen_oto = haber_oneri._oto_yayin_degerlendir([db.haber_getir(bos_hid), db.haber_getir(tam_hid)])
            self.assertIsNotNone(secilen_oto)
            self.assertEqual(secilen_oto["id"], tam_hid)
            self.assertEqual(m_triyaj.call_count, 1)
            self.assertEqual(m_uret.call_count, 1)
        finally:
            generate_text._TUKENMIS.clear()
            dogrula._K3_TEMIZ_ONBELLEK.clear()

    def test_canli_oto_yayin_engel_duzeltmeleri_ve_hata_izleme(self):
        """Ağırlık kaydı, K1 kısaltma açılımı, geçici K3 kara liste dışı, manual/oto sayacı, JSON list, IG hata kaydı."""
        import subprocess
        from src import dogrula, hata_bildir, instagram
        from src.yayin.baglam import Istek, YayinBaglami
        from src.yayin.ilerleme import Ilerleme
        from src.yayin.kanallar import ig as ig_kanal

        taze_iso = datetime.now(timezone.utc).isoformat()
        # 1) db.haber_kaydet agirlik saklar & katman2_ikinci_kaynak config yedek ağırlığını tanır
        h_trt = db.haber_kaydet(
            kaynak="TRT Haber Ekonomi",
            orijinal_baslik="Politika faizi düzenlemesi açıklandı",
            orijinal_url="https://trt.test/99",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=10,
            makale_metni="PPK toplantısında faiz kararı açıklandı. Yüzde 36 sabit bırakıldı. " * 6,
            agirlik=9,
        )
        h_eski_cnn = db.haber_kaydet(
            kaynak="CNN Türk Ekonomi",
            orijinal_baslik="Konut kredisi oranlarında yeni adım atıldı",
            orijinal_url="https://cnn.test/98",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=9,
            makale_metni="Yeni konut kredisi düzenlemesi yürürlüğe girdi. " * 6,
            agirlik=5,
        )
        self.assertEqual(db.haber_getir(h_trt)["agirlik"], 9)
        with db._baglanti_al() as conn:
            ok_trt, _ = otomatik_onay.katman2_ikinci_kaynak(conn, db.haber_getir(h_trt), config.AYARLAR)
            ok_cnn, _ = otomatik_onay.katman2_ikinci_kaynak(conn, db.haber_getir(h_eski_cnn), config.AYARLAR)
        self.assertTrue(ok_trt)
        self.assertTrue(ok_cnn)

        # 2) K1: Kaynakta "PPK" / "TÜİK" / "TOKİ" varken açılımları yalancı ad uyarısı üretmemeli + parti başkanı elenmeli
        veri_ppk = {
            "manset": "Merkez Bankası faiz kararı öncesi beklenti netleşti",
            "spot": "Para Politikası Kurulu toplantısı ve Türkiye İstatistik Kurumu verisi incelendi.",
            "caption_instagram": "Toplu Konut İdaresi başvuruları başladı.",
        }
        uy_ppk = dogrula.haber_kaynak_denetimi(veri_ppk, {"makale_metni": "PPK toplantısı, TÜİK verisi ve TOKİ başvurusu açıklandı."})
        self.assertEqual(uy_ppk, [])
        d_parti = haber_puanlama.degerlendir("Yeniden Refah Partisi Genel Başkanı Erbakan asgari ücret beklentisini açıkladı")
        self.assertFalse(d_parti.gecti)
        self.assertTrue(otomatik_onay.ban_riski_var_mi({"orijinal_baslik": "Yeniden Refah Partisi Genel Başkanı Erbakan konuştu"})[0])
        # Uydurma gerçek ad hala yakalanmalı
        veri_uydurma = {
            "manset": "Konut kararı",
            "spot": "Konut kararı Ahmet tarafından açıklandı.",
        }
        uy_uyd = dogrula.haber_kaynak_denetimi(veri_uydurma, {"makale_metni": "PPK toplantısı açıklandı."})
        self.assertTrue(any("Ahmet" in u for u in uy_uyd))

        # 3) _haber_hazirla_ve_dogrula elenen adaya son_dakika=1 yazmaz + geçici K3 hatası kara listeye atmaz
        h_aday = db.haber_kaydet(
            kaynak="TRT Haber Ekonomi",
            orijinal_baslik="Otoyol uzunluğu 2028 hedefi duyuruldu",
            orijinal_url="https://trt.test/101",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=8,
            makale_metni="Türkiye otoyol uzunluğu 2028 hedefi 4297 km olarak duyuruldu. " * 8,
            agirlik=9,
        )
        sahte_veri = {
            "manset": "Otoyol hedefi 4297 km",
            "spot": "Hedef duyuruldu.",
            "format_turu": "dailybrief",
            "caption_instagram": "Otoyol hedefi açıklandı.",
            "caption_threads": "Otoyol hedefi açıklandı.",
        }
        haber_oneri._oto_elendi_oku()
        with patch("src.config.test_modu", return_value=False), \
             patch("src.telegram_bot.oto_yayin_modu_acik_mi", return_value=True), \
             patch("src.telegram_bot.bot_duraklatildi_mi", return_value=(False, "")), \
             patch("src.haber_triyaj.triyaj_et", return_value={"kod": "H", "baslik": "x", "_makale": "m"}), \
             patch("src.generate_text.konudan_uret", return_value=sahte_veri), \
             patch("src.otomatik_onay.otomatik_yayinlanabilir", return_value=(False, ["✓ K0: ok", "✗ K3 Çapraz denetim: çapraz denetim yapılamadı (HTTP 429)"])):
            sonuc_oto = haber_oneri._oto_yayin_degerlendir([db.haber_getir(h_aday)])
        self.assertIsNone(sonuc_oto)
        self.assertEqual(db.haber_getir(h_aday)["son_dakika"], 0)
        self.assertNotIn(h_aday, haber_oneri._oto_elendi_oku())

        # 4) generate_text._json_coz liste sarmalını sözlüğe indirger ('list' setdefault çökmesini önler)
        self.assertEqual(generate_text._json_coz('[{"manset": "Test"}]'), {"manset": "Test"})
        self.assertIsNone(generate_text._json_coz('["sadece metin"]'))

        # 5) Instagram gerçek Graph API hatasını thread-yerel taşır ve ig kanal raporuna yansıtır
        err_resp = MagicMock(status_code=400)
        err_resp.text = '{"error":{"code":100,"error_subcode":2207026,"message":"Aspect ratio invalid"}}'
        err_resp.json.return_value = {"error": {"code": 100, "error_subcode": 2207026, "message": "Aspect ratio invalid"}}
        try:
            with patch("src.instagram._hesap_bilgileri", return_value=("acc", "tok")), \
                 patch("src.instagram.gorselleri_4_5_yap", side_effect=lambda u: u), \
                 patch("src.instagram.requests.post", return_value=err_resp):
                baglam = YayinBaglami(
                    istek=Istek(tur="haber", ref_id="1", hedef="ig", hedefler={"ig"}),
                    baslik="B", caption="C", public_urller=["https://a.test/1.jpg", "https://a.test/2.jpg"],
                )
                baglam.tek_sayfa = False
                ilerleme = Ilerleme(["instagram"], None, "B")
                sonuc_ig = ig_kanal.yayinla(baglam, ilerleme)
            self.assertIsNone(sonuc_ig.kimlik)
            self.assertTrue(any("2207026" in s.metin for s in sonuc_ig.satirlar))
            self.assertEqual(instagram.son_hata_nedeni(), "")
        finally:
            instagram._hata_notu_temizle()

        # 6) hata_bildir RAPOR_ISARET_YOLU sentinel atlamasında dahi hata_kayitlari DB'ye kaydedilmeli
        with db._baglanti_al() as conn:
            conn.execute("DELETE FROM hata_kayitlari")
            conn.commit()
        (Path(self.tmpdir.name) / "son_rapor_gonderildi.txt").write_text("2577", encoding="utf-8")
        (Path(self.tmpdir.name) / "son_hata.txt").write_text("Instagram HTTP 400 (100/2207026): Aspect ratio invalid", encoding="utf-8")
        res = subprocess.run(
            [sys.executable, "-c", (
                "import runpy, sys\n"
                "from pathlib import Path\n"
                "from unittest.mock import patch\n"
                "sys.argv = ['src.hata_bildir', '--islem', 'Yayınla', '--id', '2577']\n"
                f"with patch('src.db.DB_YOLU', Path({str(self.tmp_db)!r})), "
                f"patch('src.config.veri_yolu', side_effect=lambda ad: Path({str(self.tmpdir.name)!r}) / ad):\n"
                "    runpy.run_module('src.hata_bildir', run_name='__main__')\n"
            )],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("2207026", db.son_hata_metni() or "")

    def test_haberler_reels_ve_instabot_fon_muzigi_paritesi(self):
        """Haberler (otomatik ve manuel) gönderi değil Reels olarak yayınlanmalı ve Instabot fon müziği/miksi kullanılmalı."""
        import subprocess
        from src import facebook, instagram, ses, telegram_bot as tb
        from src.yayin.baglam import Istek, YayinBaglami
        from src.yayin.ilerleme import Ilerleme
        from src.yayin.kanallar import reels as reels_kanal
        from src.yayin import sonuc as yayin_sonuc

        # 1) Otomatik yayın: dailybrief/haber -> reels + ses_muzikli; b1 otorite ve sözlük -> ig
        with patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 777}), \
             patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="", stderr="")) as m_run:
            haber_kayit = {
                "manset": "İstanbul'dan Riyad ve Londra'ya yeni demir yolu projesi",
                "orijinal_url": "https://www.sabah.com.tr/ekonomi/demir-yolu",
                "detay_metni": json.dumps({"format_turu": "dailybrief", "bicim": "B5"}),
            }
            self.assertTrue(tb._oto_yayinla(2677, ["s1.jpg", "s2.jpg"], haber_kayit))
            komut_haber = m_run.call_args.args[0]
            hedef_haber = komut_haber[komut_haber.index("--hedef") + 1].split(",")
            self.assertIn("reels", hedef_haber)
            self.assertIn("ses_muzikli", hedef_haber)
            self.assertNotIn("ig", hedef_haber)

            otorite_kayit = {
                "manset": "Tapu kütüğüne güvenmek yetmez",
                "orijinal_url": "edm://konu/S1-027/123",
                "detay_metni": json.dumps({"format_turu": "b1", "bicim": "B1"}),
            }
            self.assertTrue(tb._oto_yayinla(2547, ["s1.jpg", "s2.jpg"], otorite_kayit))
            komut_oto = m_run.call_args.args[0]
            hedef_oto = komut_oto[komut_oto.index("--hedef") + 1].split(",")
            self.assertIn("ig", hedef_oto)
            self.assertNotIn("reels", hedef_oto)

        # 2) reels.yayinla -> upload_image.video_yukle + instagram.reels_yayinla + DagitimSonucu.ig_id + Telegram teslimi
        vid = Path(self.tmpdir.name) / "test_reels_sesli.mp4"
        vid.write_bytes(b"mp4-icerik")
        baglam = YayinBaglami(
            istek=Istek(tur="haber", ref_id="2677", hedef="reels,ses_muzikli", hedefler={"reels", "ses_muzikli"}),
            baslik="Yeni demir yolu",
            caption="Haber açıklaması",
            public_urller=["https://cdn.test/kapak_9_16.jpg"],
            detay={"format_turu": "dailybrief"},
            ses_modu="muzikli",
            ses_sonucu={"fon_muzik_atif": "Müzik: Breaking News 5 - Sascha Ende (CC BY 4.0)"},
            sesli_video_yolu=vid,
        )
        with patch("src.upload_image.video_yukle", return_value="https://cdn.test/reel.mp4") as m_vyukle, \
             patch("src.instagram.reels_yayinla", return_value="ig_reel_999") as m_ig_reel, \
             patch("src.telegram.medya_istek.video_gonder", return_value=42) as m_tg_vid:
            ks = reels_kanal.yayinla(baglam, Ilerleme(["reels"], None, "Yeni demir yolu"))
        m_vyukle.assert_called_once_with(vid)
        m_ig_reel.assert_called_once()
        self.assertIn("Sascha Ende", m_ig_reel.call_args.args[1])
        self.assertEqual(m_ig_reel.call_args.kwargs.get("kapak_url"), "https://cdn.test/kapak_9_16.jpg")
        self.assertEqual(ks.kimlik, "ig_reel_999")
        self.assertTrue(ks.ham.get("video_telegrama_gitti"))
        m_tg_vid.assert_called_once()
        toplam = yayin_sonuc.DagitimSonucu(kanallar={"reels": ks})
        self.assertEqual(toplam.ig_id, "ig_reel_999")
        self.assertTrue(toplam.herhangi_yayinda)

        # 3) Facebook video_reels 3 aşamalı yükleme (ve /videos yedeği)
        with patch("src.facebook._page_bilgileri", return_value=("fb_tok", "page_1")), \
             patch("src.facebook.requests.post", side_effect=[
                 MagicMock(status_code=200, json=lambda: {"video_id": "fbreel_77", "upload_url": "https://rupload.facebook.com/video-upload/fbreel_77"}),
                 MagicMock(status_code=200, text="ok"),
                 MagicMock(status_code=200, json=lambda: {"success": True}),
             ]) as m_fb_post:
            fb_id = facebook.video_yayinla(vid, description="FB Reel açıklaması")
        self.assertEqual(fb_id, "fbreel_77")
        self.assertEqual(m_fb_post.call_count, 3)

        # 4) Instabot 8 parçalık fon müziği eşleşmesi ve 0.55 + normalize=0 FFmpeg miksi
        self.assertEqual(ses.fon_muzigi_sec({"manset": "İstanbul'dan Riyad ve Londra'ya yeni demir yolu projesi"})["yol"].name, "driving_ambition.mp3")
        self.assertEqual(ses.fon_muzigi_sec({"manset": "TCMB faiz kararını açıkladı", "kategori": "ekonomi"})["yol"].name, "breaking_news_5.mp3")
        self.assertEqual(ses.fon_muzigi_sec({"manset": "Silivri açıklarında deprem uyarısı"})["yol"].name, "epical_drums_05.mp3")
        self.assertEqual(ses.fon_muzigi_sec({"manset": "SON DAKİKA: Önemli gelişme açıklandı", "onem_puani": 9})["yol"].name, "breaking_news_1.mp3")
        self.assertEqual(ses.fon_muzigi_sec({"manset": "Genel bilgilendirme başlığı"})["yol"].name, "haber_fon.mp3")

        ham_vid = Path(self.tmpdir.name) / "ham.mp4"
        ham_ses = Path(self.tmpdir.name) / "konusma.wav"
        ham_muz = Path(self.tmpdir.name) / "muzik.mp3"
        for p in (ham_vid, ham_ses, ham_muz):
            p.write_bytes(b"data")
        with patch("src.ses.subprocess.run") as m_ff:
            ses.sesli_video_hazirla(ham_vid, ses_dosyasi=ham_muz, konusma_sesi=ham_ses)
        ff_str = " ".join(m_ff.call_args.args[0])
        self.assertIn("volume=0.55", ff_str)
        self.assertIn("normalize=0,alimiter=limit=0.95", ff_str)

    def test_oto_kuyruk_tikanma_kardes_ve_etiket_duzeltmeleri(self):
        """Kota 50, dolu gövde/elenmemiş küme önceliği, 8+ kilit aşımı, kardes filtresi ve #EmlakVergisi."""
        import sqlite3
        from src import fetch_article
        from src.cizim import kardes

        self.assertEqual(haber_oneri.GUNLUK_AZAMI, 50)
        taze_iso = datetime.now(timezone.utc).isoformat()

        # 1) Kümede boş gövdeli/elenmiş yüksek puanlı kaynak, dolu gövdeli/elenmemiş kardeşi boğmamalı
        bos_id = db.haber_kaydet(
            kaynak="Ekonomim",
            orijinal_baslik="JPMorgan faiz tahminini açıkladı",
            orijinal_url="https://ekonomim.test/jpm",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=9,
            orijinal_ozet="Özet",
            makale_metni="",
            agirlik=7,
        )
        dolu_id = db.haber_kaydet(
            kaynak="Bloomberg HT",
            orijinal_baslik="JPMorgan faiz tahminini güncelledi",
            orijinal_url="https://bloomberg.test/jpm",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=9,
            orijinal_ozet="Detay",
            makale_metni="JPMorgan Türkiye faiz patikası değerlendirmesinde Mart ayı tahminini ayrıntılı raporladı. " * 8,
            agirlik=8,
        )
        db.haber_guncelle(bos_id, paylasim_puani=8)
        db.haber_guncelle(dolu_id, paylasim_puani=7)
        haber_oneri._oto_elendi_ekle(bos_id)
        tekil = haber_oneri._kume_tekillestir(
            [db.haber_getir(bos_id), db.haber_getir(dolu_id)],
            elendi_idler=haber_oneri._oto_elendi_oku(),
        )
        self.assertEqual(len(tekil), 1)
        self.assertEqual(tekil[0]["id"], dolu_id)
        self.assertEqual(tekil[0]["mutabakat"], 2)

        # 2) İlk 10 tekil aday elenmiş olsa bile 11. sağlam aday havuzdan yakalanmalı ve golge_karar yazılmalı
        with db._baglanti_al() as conn:
            conn.execute("DELETE FROM haberler")
            conn.commit()
        elendi_idler = []
        for idx in range(10):
            eid = db.haber_kaydet(
                kaynak=f"Ajans{idx}",
                orijinal_baslik=f"Benzersiz Konu {idx} Ekonomi Düzenlemesi",
                orijinal_url=f"https://ajans.test/{idx}",
                yayin_tarihi=taze_iso,
                kategori="EKONOMI",
                onem_puani=9,
                orijinal_ozet="Özet",
                makale_metni="",
                agirlik=8,
            )
            db.haber_guncelle(eid, paylasim_puani=8)
            haber_oneri._oto_elendi_ekle(eid)
            elendi_idler.append(eid)

        saglam_id = db.haber_kaydet(
            kaynak="TRT Haber Ekonomi",
            orijinal_baslik="Konut kredisi faiz düzenlemesi açıklandı",
            orijinal_url="https://trthaber.test/konut-kredisi",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=8,
            orijinal_ozet="Özet",
            makale_metni="Konut kredisi düzenlemesi kapsamında bankaların vade ve oran şartları resmen duyuruldu. " * 10,
            agirlik=8,
        )
        db.haber_guncelle(saglam_id, paylasim_puani=6)

        with patch("src.fetch_news.rss_tara", return_value=[]), \
             patch.object(haber_oneri, "toplu_haberleri_puanla", return_value=0), \
             patch.object(haber_oneri, "bekleyen_oto_planlari_yayinla", return_value=0), \
             patch.object(haber_oneri, "_oto_yayin_degerlendir", return_value=None) as mock_oto, \
             patch.object(haber_oneri, "_bugun_onerilen", return_value=haber_oneri.GUNLUK_AZAMI):
            haber_oneri.onerileri_gonder(tara=False, oto_yayin=True)
        havuz_giden = mock_oto.call_args.args[0]
        self.assertIn(saglam_id, [h["id"] for h in havuz_giden])

        # Boş gövdeden atlamada golge_karar kaydedilmeli
        bos_kontrol_id = db.haber_kaydet(
            kaynak="Ekonomim",
            orijinal_baslik="Boş gövde golge kontrolü",
            orijinal_url="https://ekonomim.test/foto-galeri/bos",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=8,
            orijinal_ozet="Kısa",
            makale_metni="",
            agirlik=8,
        )
        with patch("src.fetch_article.makale_metni_cek", return_value=""):
            self.assertIsNone(haber_oneri._haber_hazirla_ve_dogrula(bos_kontrol_id))
        self.assertIn("bos_govde", str((db.haber_getir(bos_kontrol_id) or {}).get("golge_karar") or ""))

        # Zenginleştirilmiş kardeş teyit metni K1/K3 uyumu için DB'ye geri yazılmalı
        kardes_kaynak_id = db.haber_kaydet(
            kaynak="Anadolu Ajansı Ekonomi",
            orijinal_baslik="Konut kredisi faiz düzenlemesi yürürlüğe girdi",
            orijinal_url="https://aa.test/konut-kredisi",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=8,
            orijinal_ozet="Ek ayrıntı",
            makale_metni="Anadolu Ajansı haberine göre konut kredisi vade üst sınırı güncellendi. " * 6,
            agirlik=9,
        )
        self.assertTrue(kardes_kaynak_id > 0)
        with patch("src.fetch_article.haber_gorsel_adaylari_cek", return_value=[]), \
             patch("src.haber_triyaj.triyaj_et", return_value={"kod": "H", "baslik": "Konut", "_makale": "ilk"}), \
             patch("src.generate_text.konudan_uret", return_value={
                 "manset": "Konut kredisi kararı", "spot": "Özet", "format_turu": "dailybrief",
                 "caption_instagram": "C", "caption_threads": "T",
             }) as mock_uret:
            guncel_saglam = haber_oneri._haber_hazirla_ve_dogrula(saglam_id)
        self.assertIsNotNone(guncel_saglam)
        self.assertIn("[ÇOKLU AJANS", mock_uret.call_args.args[0]["_makale"])
        self.assertIn("[ÇOKLU AJANS", guncel_saglam["makale_metni"])

        # 3) Kardeş eşleşmesi "Bakan" unvanıyla alakasız başka bakan haberini bağlamamalı
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute(
            """CREATE TABLE haberler (
                id INTEGER PRIMARY KEY, kaynak TEXT, agirlik INTEGER,
                orijinal_baslik TEXT, orijinal_ozet TEXT, orijinal_url TEXT,
                gorsel_url TEXT, makale_metni TEXT, eklenme_tarihi TEXT
            )"""
        )
        con.execute(
            "INSERT INTO haberler VALUES (1, 'Sabah', 7, 'Bakan Şimşek 2027 planını açıkladı', 'Mali disiplin ve enflasyon hedefi', 'https://sabah.test/1', '', 'Mehmet Şimşek metni', datetime('now'))"
        )
        con.execute(
            "INSERT INTO haberler VALUES (2, 'AA', 9, 'Bakan Uraloğlu hızlı tren planını açıkladı', 'Demir yolu hedefi ve bütçe', 'https://aa.test/2', '', 'Abdulkadir Uraloğlu hızlı tren', datetime('now'))"
        )
        self.assertEqual(
            kardes.kardes_kayitlar(con, {"id": 1, "orijinal_baslik": "Bakan Şimşek 2027 planını açıkladı", "orijinal_ozet": "Mali disiplin ve enflasyon hedefi"}, ozet_dahil=True),
            [],
        )
        con.close()

        # 4) Tam gövdeli makalede (>=650 krk) Google News teyit başlığı eklenmemeli & "vergi harcamaları" #EmlakVergisi olmamalı
        uzun_makale = "Hazine ve Maliye Bakanı vergi harcamalarını azaltma ve mali disiplin adımlarını paylaştı. " * 12
        with patch.object(kardes, "kardes_kayitlar", return_value=[]), \
             patch.object(fetch_article, "basindan_teyit_basliklari") as mock_gnews:
            zengin = generate_text._makaleye_teyit_ekle(
                baslik="Bakan Şimşek mali disiplin mesajı verdi",
                ozet="Özet",
                makale=uzun_makale,
                kaynak="TRT Haber Ekonomi",
                haber_id=999999,
            )
        mock_gnews.assert_not_called()
        self.assertEqual(zengin, uzun_makale.strip())

        cap_genel = generate_text.caption_zenginlestir("Vergi harcamaları azalacak.", manset="Mali disiplin sürecek")
        self.assertNotIn("#EmlakVergisi", cap_genel)
        cap_emlak = generate_text.caption_zenginlestir("Emlak vergisi ödeme takvimi açıklandı.", manset="Emlak vergisi ilk taksiti")
        self.assertIn("#EmlakVergisi", cap_emlak)

    def test_resumable_reels_ve_instabot_oto_paritesi(self):
        """CDN olmadığında Reels resumable upload; oto-haber 18 kota, 2. 9+ (5 dk), 12 saat 'onerildi' havuz kurtarma ve K2 kısa başlık."""
        import sqlite3
        from src import instagram
        from src.yayin.baglam import Istek, YayinBaglami
        from src.yayin.ilerleme import Ilerleme
        from src.yayin.kanallar import reels as reels_kanal

        # 1) CDN upload_image.video_yukle None döndüğünde reels.yayinla Meta Resumable Upload ile yayınlamalı
        vid = Path(self.tmpdir.name) / "resumable_test.mp4"
        vid.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"x" * 200)
        baglam = YayinBaglami(
            istek=Istek(tur="haber", ref_id="2940", hedef="reels,ses_muzikli", hedefler={"reels", "ses_muzikli"}),
            baslik="Asgari ücret gelişmesi",
            caption="Açıklama",
            public_urller=["https://cdn.test/kapak_9_16.jpg"],
            detay={"format_turu": "dailybrief"},
            ses_modu="muzikli",
            sesli_video_yolu=vid,
        )
        post_yanitlari = [
            MagicMock(status_code=200, json=lambda: {"id": "cnt_r_1", "uri": "https://rupload.facebook.com/ig-api-upload/v21.0/cnt_r_1"}),
            MagicMock(status_code=200, content=b'{"success": true}', json=lambda: {"success": True}),
            MagicMock(status_code=200, json=lambda: {"id": "ig_resumable_ok"}),
        ]
        get_fin = MagicMock(status_code=200, json=lambda: {"status_code": "FINISHED"})
        with patch("src.upload_image.video_yukle", return_value=None), \
             patch("src.instagram._hesap_bilgileri", return_value=("ig_acc_1", "tok_test")), \
             patch("src.instagram.requests.post", side_effect=post_yanitlari) as m_post, \
             patch("src.instagram.requests.get", return_value=get_fin), \
             patch("src.telegram.medya_istek.video_gonder", return_value=1):
            ks = reels_kanal.yayinla(baglam, Ilerleme(["reels"], None, "Asgari ücret gelişmesi"))

        self.assertEqual(ks.kimlik, "ig_resumable_ok")
        self.assertEqual(m_post.call_args_list[0].kwargs["data"]["upload_type"], "resumable")
        self.assertEqual(m_post.call_args_list[1].args[0], "https://rupload.facebook.com/ig-api-upload/v21.0/cnt_r_1")
        self.assertEqual(m_post.call_args_list[1].kwargs["headers"]["Authorization"], "OAuth tok_test")
        self.assertEqual(m_post.call_args_list[1].kwargs["headers"]["offset"], "0")
        self.assertEqual(m_post.call_args_list[1].kwargs["headers"]["file_size"], str(vid.stat().st_size))

        # 2) Rutin oto kota 3 (+1 acil = 4), manuel 18 + 'onerildi' havuzu 12 saat içinden kurtarılmalı + 2. 9+ haber 5 dk planlanmalı
        self.assertEqual(haber_oneri.OTO_GUNLUK_AZAMI, 3)
        self.assertEqual(int(config.ayar_al("haberler.gunluk_azami_oto", 0)), 3)
        self.assertEqual(int(config.ayar_al("haberler.oto_acil_ek_pay", 0)), 1)
        self.assertEqual(int(config.ayar_al("genel.son_dakika_gunluk_azami", 0)), 18)
        with db._baglanti_al() as conn:
            conn.execute("DELETE FROM haberler")
            conn.commit()
        taze_iso = datetime.now(timezone.utc).isoformat()
        h1_id = db.haber_kaydet(
            kaynak="TRT Haber Ekonomi",
            orijinal_baslik="Silivri sahil imar planı askıya çıktı",
            orijinal_url="https://trt.test/silivri-imar",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=9,
            orijinal_ozet="Detay",
            makale_metni="Silivri sahil imar planı kapsamında parsel koşulları açıklandı. " * 8,
            agirlik=9,
        )
        h2_id = db.haber_kaydet(
            kaynak="Anadolu Ajansı Ekonomi",
            orijinal_baslik="TOKİ 81 ilde yeni sosyal konut ihalesi başlattı",
            orijinal_url="https://aa.test/toki-ihale",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=9,
            orijinal_ozet="Detay",
            makale_metni="TOKİ tarafından 81 ilde sosyal konut ihale takvimi duyuruldu. " * 8,
            agirlik=9,
        )
        # h1 ve h2 daha önce önerilmiş olsa da ('onerildi') 12 saatlik oto havuzundan yakalanmalı
        db.haber_guncelle(h1_id, durum="onerildi", gorsel_url="https://cdn.test/1.jpg", gorsel_kaynagi="haber")
        db.haber_guncelle(h2_id, durum="onerildi", gorsel_url="https://cdn.test/2.jpg", gorsel_kaynagi="haber")

        planlananlar = []
        gunduz_utc = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)  # 14:00 TSİ
        with patch("src.fetch_news.rss_tara", return_value=[]), \
             patch.object(haber_oneri, "_simdi_utc", return_value=gunduz_utc), \
             patch.object(haber_oneri, "bekleyen_oto_planlari_yayinla", return_value=0), \
             patch.object(haber_oneri, "toplu_haberleri_puanla", return_value=0), \
             patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=1), \
             patch.object(haber_oneri, "_bugun_onerilen", return_value=haber_oneri.GUNLUK_AZAMI), \
             patch("src.config.test_modu", return_value=False), \
             patch("src.telegram_bot.oto_yayin_modu_acik_mi", return_value=True), \
             patch("src.telegram_bot.bot_duraklatildi_mi", return_value=(False, "")), \
             patch("src.haber_triyaj.triyaj_et", side_effect=lambda h, **kw: {"kod": "H", "baslik": h["orijinal_baslik"], "_makale": h["makale_metni"]}), \
             patch("src.generate_text.konudan_uret", side_effect=lambda b, **kw: {
                 "manset": b["baslik"], "spot": "Özet", "format_turu": "dailybrief",
                 "caption_instagram": "C", "caption_threads": "T",
             }), \
             patch("src.otomatik_onay.otomatik_yayinlanabilir", return_value=(True, ["✓ temiz"])), \
             patch("src.telegram_bot.haber_onayina_sun", return_value=True) as m_sun, \
             patch.object(haber_oneri, "_oto_zamanli_planla", side_effect=lambda h, r, dakika=30, etiket="": (planlananlar.append((int(h["id"]), dakika)) or True)):
            haber_oneri.onerileri_gonder(tara=False, oto_yayin=True)

        self.assertEqual(m_sun.call_count, 1)
        self.assertEqual(len(planlananlar), 1)
        self.assertEqual(planlananlar[0][1], 5)
        self.assertEqual({m_sun.call_args.args[0], planlananlar[0][0]}, {h1_id, h2_id})

        # 3) K2 ikinci kaynak kısa başlıklarda (TCMB, Mart, vb.) "başlık çok kısa" diye elenmemeli
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE haberler (id INTEGER PRIMARY KEY, kaynak TEXT, orijinal_baslik TEXT, yayin_tarihi TEXT, eklenme_tarihi TEXT)")
        con.execute("INSERT INTO haberler VALUES (1, 'Bloomberg HT', 'JPMorgan''dan TCMB için Mart tahmini', datetime('now'), datetime('now'))")
        con.execute("INSERT INTO haberler VALUES (2, 'Anadolu Ajansı Ekonomi', 'JPMorgan ekonomistlerinden TCMB Mart faiz tahmini', datetime('now'), datetime('now'))")
        ok_k2, neden_k2 = otomatik_onay.katman2_ikinci_kaynak(
            con,
            {"id": 1, "kaynak": "Bloomberg HT", "orijinal_baslik": "JPMorgan'dan TCMB için Mart tahmini", "agirlik": 7},
            config.AYARLAR,
        )
        con.close()
        self.assertTrue(ok_k2, neden_k2)

        # 4) bugunku > 0 iken bos_tur >= 1 7-puanlı doğrulamalı haberi açmalı (Instabot paritesi)
        yedi_id = db.haber_kaydet(
            kaynak="Sabah Ekonomi",
            orijinal_baslik="Havalimanı yolcu kapasitesi 2 milyona çıkacak",
            orijinal_url="https://sabah.test/havalimani",
            yayin_tarihi=taze_iso,
            kategori="EKONOMI",
            onem_puani=7,
            orijinal_ozet="Detay",
            makale_metni="Havalimanı kapasite artışı resmen duyuruldu. " * 10,
            agirlik=7,
        )
        yedi_aday = db.haber_getir(yedi_id)
        plan7 = []
        with patch("src.telegram_bot.oto_yayin_modu_acik_mi", return_value=True), \
             patch("src.telegram_bot.bot_duraklatildi_mi", return_value=(False, "")), \
             patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=1), \
             patch("src.otomatik_onay.bos_tur_sayaci_oku", return_value=1), \
             patch.object(haber_oneri, "_bekleyen_oto_plan_var_mi", return_value=False), \
             patch.object(haber_oneri, "_adayi_oto_sinavdan_gecir", return_value=(yedi_aday, ["✓ temiz"], True)), \
             patch.object(haber_oneri, "_oto_zamanli_planla", side_effect=lambda h, r, dakika=30, etiket="": (plan7.append((int(h["id"]), dakika)) or True)):
            res_yedi = haber_oneri._oto_yayin_degerlendir([yedi_aday])
        self.assertEqual(res_yedi, {"id": yedi_id, "mod": "planli", "puan": 7})
        self.assertEqual(plan7, [(yedi_id, 30)])

        # 5) K0 mükerrer denetimi 'türkiye' ve Google News 'Haberleri' ekini tek başına eşleştirmemeli (#2976)
        con_k0 = sqlite3.connect(":memory:")
        con_k0.row_factory = sqlite3.Row
        con_k0.execute("CREATE TABLE haberler (id INTEGER PRIMARY KEY, manset TEXT, durum TEXT, eklenme_tarihi TEXT)")
        con_k0.execute("INSERT INTO haberler VALUES (1, 'Türkiye genelinde fahiş konut kiraları mercek altında', 'yayinlandi', datetime('now'))")
        with patch("src.secim._instagram_gecmisi", return_value=[]):
            ok_k0, neden_k0 = otomatik_onay.katman0_mukerrer_denetimi(
                con_k0,
                {"id": 2, "orijinal_baslik": "TÜFE ile piyasa kiraları arasındaki makas sektörü etkiliyor - Türkiye İş Dünyası Haberleri"},
                config.AYARLAR,
            )
        con_k0.close()
        self.assertTrue(ok_k0, neden_k0)

        # 6) Beklenti/tahmin/toplantı başlangıcı/rutin ihale başlıkları 9-10 puana şişmemeli
        tahmin_h = {"id": 101, "orijinal_baslik": "Konut kredisi için kritik gün: Faiz görüşmeleri yarın başlıyor", "orijinal_ozet": "İlk toplantı öncesi 5 senaryo"}
        ihale_h = {"id": 102, "orijinal_baslik": "2026 YILI KAÇAK İNŞAATLARIN YIKILMASI İŞİ", "orijinal_ozet": "Belediye ihalesi"}
        karar_h = {"id": 103, "orijinal_baslik": "Konut kredisi faiz oranı 2027 belli oldu: %2,49 ile resmen açıklandı", "orijinal_ozet": "Resmi Gazete"}
        with patch("src.generate_text._toplu_gemini_puan_cagir", return_value={"puanlar": [
            {"no": 1, "puan": 10, "paylasim": 8},
            {"no": 2, "puan": 9, "paylasim": 7},
            {"no": 3, "puan": 10, "paylasim": 9},
        ]}):
            kalibre = generate_text.basliklari_puanla([tahmin_h, ihale_h, karar_h], config.AYARLAR)
        self.assertLessEqual(kalibre[101][0], 6)
        self.assertLessEqual(kalibre[102][0], 6)
        self.assertEqual(kalibre[103][0], 10)
        self.assertIn("beklenti", haber_puanlama.degerlendir(tahmin_h["orijinal_baslik"], "").bilesenler)
        self.assertIn("rutin_ihale", haber_puanlama.degerlendir("2026 YILI RUHSATSIZ KONUT İNŞAATLARININ YIKILMASI İŞİ", "").bilesenler)

    def test_oto_secilen_bir_numarali_haber_oneri_listesine_dusmez_ve_ek_foto_atilmaz(self):
        """Oto yayınlanan/planlanan 1 numaralı haber öneri listesinde tekrar sunulmaz ve ekstra aday fotoğrafı atılmaz."""
        taze_iso = datetime.now(timezone.utc).isoformat()
        bir_id = db.haber_kaydet(
            kaynak="Ekonomim",
            orijinal_baslik="TOKİ 81 ilde yeni sosyal konut başvurularını açtı",
            orijinal_url="https://ekonomim.test/toki-81-il",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=9,
            orijinal_ozet="Başvurular başladı.",
            makale_metni="TOKİ 81 ilde başvuru takvimini duyurdu. " * 10,
            agirlik=9,
        )
        db.haber_guncelle(bir_id, paylasim_puani=9, gorsel_url="https://cdn.test/toki.jpg", gorsel_kaynagi="haber")
        iki_id = db.haber_kaydet(
            kaynak="Dünya Gazetesi",
            orijinal_baslik="Konut kredisi faiz oranlarında yeni adım",
            orijinal_url="https://dunya.test/konut-kredi",
            yayin_tarihi=taze_iso,
            kategori="EMLAK",
            onem_puani=7,
            orijinal_ozet="Detaylar.",
            makale_metni="Konut kredisi oranları güncellendi. " * 10,
            agirlik=7,
        )
        db.haber_guncelle(iki_id, paylasim_puani=6, gorsel_url="https://cdn.test/kredi.jpg", gorsel_kaynagi="haber")

        def sahte_oto(oto_adaylar):
            for a in oto_adaylar:
                if int(a["id"]) == bir_id:
                    a["_oto_rozet"] = "⚡ OTO YAYIN (9+)"
                    return {"id": bir_id, "mod": "hemen", "puan": 9}
            return None

        with patch("src.fetch_news.rss_tara", return_value=[]), \
             patch.object(haber_oneri, "bekleyen_oto_planlari_yayinla", return_value=0), \
             patch.object(haber_oneri, "toplu_haberleri_puanla", return_value=0), \
             patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=0), \
             patch.object(haber_oneri, "_bugun_onerilen", return_value=0), \
             patch.object(haber_oneri, "_oto_yayin_degerlendir", side_effect=sahte_oto), \
             patch("src.telegram_bot.fotograf_gonder") as m_foto, \
             patch("src.telegram_bot.mesaj_gonder", return_value={"message_id": 555}) as m_mesaj, \
             patch("src.telegram_bot.durum_mesajini_temizle"):
            gonderilen = haber_oneri.onerileri_gonder(tara=False, oto_yayin=True)

        m_foto.assert_not_called()
        self.assertEqual(gonderilen, 1)
        self.assertIn("Konut kredisi", m_mesaj.call_args.args[0])
        self.assertNotIn("TOKİ 81 ilde", m_mesaj.call_args.args[0])

    def test_s4_gayrimenkul_filtresi_ve_prime_time_saat_kilidi(self):
        """Alakasız makro/pert/rekabet haberleri elenir veya <=4 kalır; prime-time dışı oto-plan 12:05/09:05 TSİ'ye kayar."""
        # 1) Alakasız S4 ve pert araç / rekabet / Fitch / cari denge / TL payı elenmeli veya <=4 kalmalı
        elenecekler = [
            ("Araç hasarlarında tazminat ve pert satışına düzenleme", "Sigorta şirketleri ağır hasarlı araçları emsallerine göre satamayacak."),
            ("Rekabet cezalarının alt sınırı yükseltildi", "Rekabetin Korunması Hakkında Kanun kapsamında yeniden değerleme oranı uygulandı."),
            ("Fitch'ten dünya ekonomisi için yeni büyüme tahmini", "Türkiye ekonomisinin 2026 büyüme beklentisi aşağı çekildi."),
            ("Cari işlemler hesabı ekimde 1 milyar 43 milyon dolar fazla verdi", "TCMB verilerine göre cari denge fazla verdi."),
            ("TCMB açıkladı: Yabancı yatırımcıdan 1,1 milyar dolarlık satış", "Hisse senedi ve Devlet İç Borçlanma Senedi (DİBS) satışı yapıldı."),
            ("TCMB'den bankalara TL payı hedefinde geçici esneklik", "Gerçek kişi TL mevduat payı hedeflerinde esneklik sağlandı."),
            ("Reel getiride mevduat faizi öne çıktı", "TÜFE ile indirgendiğinde kasımda en yüksek reel getiri mevduatta oldu."),
            ("Gözler Merkez Bankası'nın faiz kararında olacak", "Ekonomistlerin beklenti anketi açıklandı."),
            ("2027 bütçesi TBMM Genel Kurulu'nda", "Enflasyon hedefi sunuldu."),
        ]
        for baslik, ozet in elenecekler:
            d = haber_puanlama.degerlendir(baslik, ozet)
            self.assertTrue((not d.gecti) or d.puan <= 4, f"Alakasız haber yüksek puan aldı ({d.puan}, {d.bilesenler}): {baslik}")

        # 2) Gerçek gayrimenkul & kesin PPK kararı geçmeli
        d_toki = haber_puanlama.degerlendir("TOKİ 81 ilde yeni sosyal konut başvurularını açtı", "Taksitler %10 peşinatla 240 ay vade ile başlıyor.")
        self.assertTrue(d_toki.gecti and d_toki.puan >= 6, d_toki.ozet())
        d_ppk = haber_puanlama.degerlendir("Merkez Bankası politika faizini %36'da sabit tuttu", "TCMB PPK faiz kararı resmen açıklandı.")
        self.assertTrue(d_ppk.gecti and d_ppk.puan >= 6, d_ppk.ozet())

        # 3) Toplu kalibrasyon alakasız makroyu 4'e kırpar
        kal = generate_text._kalibre_onem_puani("Cari işlemler hesabı fazla verdi", "TCMB verisi", 9)
        self.assertLessEqual(kal, 4)

        # 4) Prime-time saat kilidi (16:00-23:30 TSİ normal, 09:00-23:30 TSİ acil)
        tr = timezone(timedelta(hours=3))
        sabah_08 = datetime(2026, 12, 14, 8, 15, tzinfo=tr).astimezone(timezone.utc)
        hedef_s, kaydi_s = haber_oneri.prime_time_hedef_hesapla(sabah_08, dakika=30, acil=False)
        self.assertTrue(kaydi_s)
        self.assertEqual((hedef_s.astimezone(tr).hour, hedef_s.astimezone(tr).minute), (16, 5))

        gece_23 = datetime(2026, 12, 14, 23, 40, tzinfo=tr).astimezone(timezone.utc)
        hedef_g, kaydi_g = haber_oneri.prime_time_hedef_hesapla(gece_23, dakika=30, acil=False)
        self.assertTrue(kaydi_g)
        self.assertEqual((hedef_g.astimezone(tr).day, hedef_g.astimezone(tr).hour, hedef_g.astimezone(tr).minute), (15, 16, 5))

        hedef_acil, kaydi_acil = haber_oneri.prime_time_hedef_hesapla(gece_23, dakika=5, acil=True)
        self.assertTrue(kaydi_acil)
        self.assertEqual((hedef_acil.astimezone(tr).day, hedef_acil.astimezone(tr).hour, hedef_acil.astimezone(tr).minute), (15, 9, 5))

        aksam_18 = datetime(2026, 12, 14, 18, 20, tzinfo=tr).astimezone(timezone.utc)
        hedef_o, kaydi_o = haber_oneri.prime_time_hedef_hesapla(aksam_18, dakika=30, acil=False)
        self.assertFalse(kaydi_o)
        self.assertEqual((hedef_o.astimezone(tr).hour, hedef_o.astimezone(tr).minute), (18, 50))
        self.assertTrue(haber_oneri._acil_aninda_saat_uygun_mu(aksam_18))
        self.assertTrue(haber_oneri._acil_aninda_saat_uygun_mu(datetime(2026, 12, 14, 23, 10, tzinfo=tr).astimezone(timezone.utc)))
        self.assertFalse(haber_oneri._acil_aninda_saat_uygun_mu(gece_23))


if __name__ == "__main__":
    unittest.main()
