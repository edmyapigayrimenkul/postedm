"""tests/test_altyapi_ve_olcum_paketi.py — 2. analiz turu düzeltme testleri."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("POSTEDM_TEST_MODU", "1")

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from PIL import Image

from scripts import metrik_topla
from src import db, haber_oneri, haber_tasarim, instagram, youtube
from src.telegram.akislar import reels as reels_akis


class TestAltyapiVeOlcumPaketi(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_db = Path(self.tmpdir.name) / "test_altyapi.db"
        self.db_patch = patch("src.db.DB_YOLU", self.tmp_db)
        self.db_patch.start()
        db.tablolari_olustur()

    def tearDown(self):
        self.db_patch.stop()
        self.tmpdir.cleanup()

    def test_zengin_rss_ozeti_bos_govdeyi_kurtarir_kisa_ozet_atlanir(self):
        zengin_ozet = (
            "Çevre, Şehircilik ve İklim Değişikliği Bakanlığı, orman vasfını yitiren 2B arazilerinde "
            "2026 yılında 57 bin 798 hak sahibini daha tapularına kavuşturdu. Bugüne kadar tapu almasının "
            "önündeki engeller kaldırılan toplam kişi sayısı 5 milyonu aştı ve yeni başvurular e-Devlet üzerinden alınıyor."
        )
        hid_ok = db.haber_kaydet(
            kaynak="Ekonomim",
            orijinal_baslik="2B arazilerinde 5 milyon kişiyi ilgilendiren tapu gelişmesi",
            orijinal_url="https://www.ekonomim.com/ekonomi/2b-test-1",
            orijinal_ozet=zengin_ozet,
            makale_metni="",
            yayin_tarihi=datetime.now(timezone.utc).isoformat(),
            kategori="emlak",
            onem_puani=9,
        )
        hid_kisa = db.haber_kaydet(
            kaynak="Test",
            orijinal_baslik="Kısa özetli haber",
            orijinal_url="https://ornek.test/kisa-1",
            orijinal_ozet="Kısa bilgi metni.",
            makale_metni="",
            yayin_tarihi=datetime.now(timezone.utc).isoformat(),
            kategori="emlak",
            onem_puani=8,
        )

        with patch("src.haber_oneri._oneri_genis_ozet"), \
             patch("src.haber_triyaj.triyaj_et", return_value=None):
            haber_oneri._haber_hazirla_ve_dogrula(hid_ok)
            haber_oneri._haber_hazirla_ve_dogrula(hid_kisa)

        # Zengin özet bos_govde ile elenmemeli (triyaj_yok'a kadar ilerledi)
        self.assertEqual(db.haber_getir(hid_ok)["golge_karar"], "oto_atla | triyaj_yok")
        # Kısa özet eskisi gibi bos_govde ile atlanmalı
        self.assertTrue(str(db.haber_getir(hid_kisa)["golge_karar"]).startswith("oto_atla | bos_govde:"))

    def test_reels_zamanli_aralik_3_gun_ve_elle_bypass(self):
        with patch("src.telegram.akislar.zamanli._tr_bugun", return_value="2026-12-28"):
            self.assertTrue(reels_akis.reels_zamanli_gunu_mu())
            reels_akis.reels_zamanli_isaretle()
            self.assertFalse(reels_akis.reels_zamanli_gunu_mu())

        with patch("src.telegram.akislar.zamanli._tr_bugun", return_value="2026-12-30"):
            self.assertFalse(reels_akis.reels_zamanli_gunu_mu())
            # Zamanlı tur sessizce atlanır (True döner, üretim yapmaz)
            with patch("src.telegram.akislar.reels.reels_hazirla_ve_sun") as mock_uret:
                self.assertTrue(reels_akis.reels_slotu_hazirla_ve_sun(oto_yayin=True))
                mock_uret.assert_not_called()
            # Elle tetikleme (oto_yayin=None/False) aralığa takılmaz
            with patch("src.telegram.akislar.havuz.havuzdan_sun", return_value=None), \
                 patch("src.telegram.akislar.reels.reels_hazirla_ve_sun", return_value=True) as mock_uret, \
                 patch("src.konu_bankasi.reels_format_kaydet"):
                self.assertTrue(reels_akis.reels_slotu_hazirla_ve_sun(oto_yayin=None))
                mock_uret.assert_called_once()

        with patch("src.telegram.akislar.zamanli._tr_bugun", return_value="2026-12-31"):
            self.assertTrue(reels_akis.reels_zamanli_gunu_mu())

    def test_youtube_video_metrikleri_ve_metrik_topla(self):
        sahte_resp = MagicMock(status_code=200)
        sahte_resp.json.return_value = {
            "items": [{
                "id": "yt123",
                "statistics": {"viewCount": "412", "likeCount": "19", "commentCount": "3"},
            }]
        }
        with patch("src.youtube.access_token_al", return_value="tok"), \
             patch("src.youtube.requests.get", return_value=sahte_resp):
            veri = youtube.video_metrikleri_al(["yt123", "yt123"])
        self.assertEqual(veri["yt123"]["views"], 412)
        self.assertEqual(veri["yt123"]["likes"], 19)
        self.assertEqual(veri["yt123"]["comments"], 3)

        hid = db.haber_kaydet(
            kaynak="Test",
            orijinal_baslik="YouTube metrik testi",
            orijinal_url="https://ornek.test/yt-1",
            yayin_tarihi=datetime.now(timezone.utc).isoformat(),
            onem_puani=8,
        )
        db.haber_guncelle(hid, durum="yayinlandi", youtube_video_id="yt123", yayin_zamani="2026-12-26T10:00:00+00:00")
        with patch("scripts.metrik_topla.youtube.video_metrikleri_al", return_value=veri), \
             patch("src.db.wal_bosalt"):
            adet = metrik_topla.metrikleri_topla(haber_id_filtre=hid)
        self.assertEqual(adet, 1)
        kayitlar = db.haber_metrikleri_getir(hid)
        self.assertEqual(len(kayitlar), 1)
        self.assertEqual(kayitlar[0]["platform"], "youtube")
        self.assertEqual(kayitlar[0]["reach"], 412)
        self.assertEqual(kayitlar[0]["likes"], 19)

    def test_fotografi_sec_gorsel_kaynagi_db_yazar(self):
        hid = db.haber_kaydet(
            kaynak="Test",
            orijinal_baslik="Görsel kaynak testi",
            orijinal_url="https://ornek.test/gk-1",
            yayin_tarihi=datetime.now(timezone.utc).isoformat(),
            onem_puani=8,
        )
        haber = db.haber_getir(hid)
        haber["saf_editoryal"] = True
        sonuc = haber_tasarim.fotografi_sec(haber, None, Path(self.tmpdir.name))
        self.assertIsNone(sonuc)
        self.assertEqual(db.haber_getir(hid)["gorsel_kaynagi"], "saf_editoryal")

        sahte_img = Image.new("RGB", (600, 400), (120, 130, 140))
        haber2 = db.haber_getir(hid)
        haber2["foto_kaynak"] = "stok"
        with patch("src.haber_tasarim._stok_fotografi_sec") as mock_stok:
            def _sec(h, sira=0):
                h["gorsel_kaynagi"] = "pexels"
                return sahte_img
            mock_stok.side_effect = _sec
            haber_tasarim.fotografi_sec(haber2, None, Path(self.tmpdir.name))
        self.assertEqual(db.haber_getir(hid)["gorsel_kaynagi"], "pexels")

    def test_instagram_bos_liste_ve_2207052_cdn_failover(self):
        with patch("src.instagram._hesap_bilgileri", return_value=("acc", "tok")), \
             patch("src.instagram.gorselleri_4_5_yap", return_value=[]):
            self.assertIsNone(instagram.carousel_yayinla(["https://i.ibb.co/a.jpg"], "kap"))
            self.assertIn("geçerli görsel", instagram.son_hata_nedeni())
            self.assertIsNone(instagram.tekil_gorsel_yayinla("https://i.ibb.co/a.jpg", "kap"))

        r_fail = MagicMock(status_code=400, text='{"error":{"code":9004,"error_subcode":2207052,"message":"uri"}}')
        r_fail.json.return_value = {"error": {"code": 9004, "error_subcode": 2207052, "message": "uri"}}
        r_ok = MagicMock(status_code=200)
        r_ok.json.return_value = {"id": "cnt_99"}
        with patch("src.instagram._hesap_bilgileri", return_value=("acc", "tok")), \
             patch("src.instagram.gorselleri_4_5_yap", return_value=["https://i.ibb.co/eski.jpg"]), \
             patch("src.instagram.upload_image.url_yedek_cdnye_tasi", return_value="https://files.catbox.moe/yeni.jpg") as mock_tasi, \
             patch("src.instagram.requests.post", side_effect=[r_fail, r_ok]) as mock_post, \
             patch("src.instagram._konteyner_durumu_bekle", return_value=True), \
             patch("src.instagram._yayina_al", return_value="ig_ok"):
            self.assertEqual(instagram.tekil_gorsel_yayinla("https://i.ibb.co/eski.jpg", "deneme"), "ig_ok")
            mock_tasi.assert_called_once_with("https://i.ibb.co/eski.jpg")
            self.assertEqual(mock_post.call_args_list[1].kwargs["data"]["image_url"], "https://files.catbox.moe/yeni.jpg")


if __name__ == "__main__":
    unittest.main()
