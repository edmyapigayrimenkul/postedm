"""
tests/test_gorsel_secim_instabot_paritesi.py — Instabot görsel seçim ve kalite motoru parite testleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw, ImageFilter

from src import (db, fetch_article, fetch_photo, fetch_stock, fetch_web_image,
                 gorsel_denetim, gorsel_kalite, haber_tasarim as ht)
from src.cizim import haber_arka_plan, kardes
from src.telegram.akislar import onay_slayt


def _keskin_foto(boyut=(1600, 900), renk=(30, 80, 130)) -> Image.Image:
    im = Image.new("RGB", boyut, renk)
    d = ImageDraw.Draw(im)
    for x in range(0, boyut[0], 40):
        d.rectangle([x, 0, x + 20, boyut[1]], fill=(min(255, renk[0] + 45), renk[1], max(0, renk[2] - 40)))
    for y in range(0, boyut[1], 60):
        d.line([(0, y), (boyut[0], y)], fill=(235, 235, 220), width=3)
    return im


def _jpeg_bayt(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


class TestGorselSecimInstabotParitesi(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="gorsel_parite_"))
        self.p_db = patch("src.db.DB_YOLU", self.tmp / "test.db")
        self.p_db.start()
        db.tablolari_olustur()

    def tearDown(self):
        self.p_db.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_hd_gorsel_url_coz_listesi(self):
        aa = fetch_article.hd_gorsel_url_coz_listesi("https://cdnuploads.aa.com.tr/uploads/thumbs_b_c_12345.jpg")
        self.assertEqual(aa[0], "https://cdnuploads.aa.com.tr/uploads/12345.jpg")
        self.assertEqual(aa[-1], "https://cdnuploads.aa.com.tr/uploads/thumbs_b_c_12345.jpg")

        trt = fetch_article.hd_gorsel_url_coz_listesi("https://trthaberstatic.cdn.wp.trt.com.tr/resimler/x_640x360.jpg")
        self.assertIn("https://trthaberstatic.cdn.wp.trt.com.tr/resimler/x_1920x1080.jpg", trt)

        ntv = fetch_article.hd_gorsel_url_coz_listesi("https://cdn.ntv.com.tr/foto.jpg?width=620&height=350")
        self.assertEqual(ntv[0], "https://cdn.ntv.com.tr/foto.jpg")

        wp = fetch_article.hd_gorsel_url_coz_listesi("https://site.com/wp-content/uploads/ev-300x200.jpg")
        self.assertEqual(wp[0], "https://site.com/wp-content/uploads/ev.jpg")

    def test_nazik_netlestirme_ve_cift_isleme_kilidi(self):
        foto = _keskin_foto((1200, 1600))
        with patch.object(gorsel_kalite, "kristal_netlestir", wraps=gorsel_kalite.kristal_netlestir) as kn:
            ilk = ht.fotograftan_arkaplan(foto, 1080, 1920)
            self.assertTrue(ilk.info.get("arkaplan_islendi"))
            ikinci = ht.fotograftan_arkaplan(ilk.copy(), 1080, 1920)
            self.assertTrue(ikinci.info.get("arkaplan_islendi"))
            self.assertEqual(kn.call_count, 1)

        with patch("src.gorsel_kalite.ImageFilter.UnsharpMask", wraps=ImageFilter.UnsharpMask) as um:
            gorsel_kalite.kristal_netlestir(foto)
        um.assert_called_once_with(radius=0.8, percent=45, threshold=4)

    def test_bolgesel_bokeh_netlik_ve_yapay_buyutme_suphesi(self):
        # Bokeh portre: çoğunluğu düz, merkez hücresi keskin -> yüksek bölgesel netlik
        bokeh = Image.new("RGB", (900, 600), (120, 120, 120))
        d = ImageDraw.Draw(bokeh)
        for i in range(320, 580, 16):
            d.rectangle([i, 120, i + 8, 380], fill=(240, 240, 240))
        self.assertGreater(gorsel_kalite.netlik_puani(bokeh), gorsel_kalite.ASGARI_NETLIK_PUANI)

        # Küçük resimden büyütülmüş (bloklu) 1280x720 görsel yakalanmalı
        kucuk = Image.new("RGB", (180, 100), (40, 60, 80))
        dk = ImageDraw.Draw(kucuk)
        for x in range(0, 180, 10):
            dk.rectangle([x, 0, x + 5, 100], fill=(200, 160, 80))
        bloklu = kucuk.resize((1280, 720), Image.NEAREST)
        self.assertTrue(gorsel_kalite.yapay_buyutme_suphesi(bloklu))

    def test_dhash_7_gun_tekrar_korumasi(self):
        foto = _keskin_foto((1280, 720))
        gorsel_kalite.son_kapak_aday_hash_kaydet(101, foto)
        gorsel_kalite.son_kapak_hash_onayla(101)
        tekrar, sebep = gorsel_kalite.gorsel_tekrar_mi(foto, haber_id=202)
        self.assertTrue(tekrar)
        self.assertIn("#101", sebep)
        # Aynı haberin kendisi tekrar sayılmaz
        self.assertFalse(gorsel_kalite.gorsel_tekrar_mi(foto, haber_id=101)[0])

    def test_ai_editor_bannerli_birincili_eleyip_kardesi_secer_ve_odak_yazar(self):
        birincil_foto = _keskin_foto((1280, 720), (150, 30, 30))
        kardes_foto = _keskin_foto((1600, 900), (30, 130, 60))
        haber = {
            "id": 303,
            "kaynak": "Yerel Site",
            "orijinal_baslik": "Silivri imar planı askıya çıktı",
            "orijinal_url": "https://yerel.example/imar",
            "gorsel_url": "https://yerel.example/banner.jpg",
            "kategori": "yerel_emlak",
        }
        with db._baglanti_al() as conn:
            conn.execute(
                "INSERT INTO haberler (id, kaynak, orijinal_baslik, orijinal_url, eklenme_tarihi, durum) VALUES (303, 'Yerel Site', 'Silivri', 'https://yerel.example/imar', '2026-12-30T00:00:00+00:00', 'onay_bekliyor')"
            )
            conn.commit()

        def sahte_indir(link, kaynak, azami=5, imzalar=None, ekstra_urller=None):
            if "yerel.example" in link:
                return [{"foto": birincil_foto, "kaynak": kaynak, "url": "https://yerel.example/banner.jpg", "alan": 1280 * 720}]
            return [{"foto": kardes_foto, "kaynak": "TRT Haber", "url": "https://trthaber.com/temiz.jpg", "alan": 1600 * 900}]

        with patch.object(haber_arka_plan, "_aday_havuzu_indir", side_effect=sahte_indir), \
             patch("src.cizim.haber_arka_plan.kardes_linkler", return_value=["https://www.trthaber.com/imar"]), \
             patch("src.cizim.kardes_foto.canli_kardes_linkler", return_value=[]), \
             patch("src.gorsel_denetim.en_iyi_gorseli_sec", side_effect=[
                 {"en_iyi_id": -1, "en_iyi_puan": 0, "odak_x_yuzde": 50, "degerlendirmeler": [{"id": 0, "yazili_banner_mi": True, "konu_uygun_mu": False, "puan": 2}]},
                 {"en_iyi_id": 0, "en_iyi_puan": 9, "odak_x_yuzde": 72, "degerlendirmeler": [{"id": 0, "yazili_banner_mi": False, "konu_uygun_mu": True, "puan": 9}]},
             ]):
            secilen = haber_arka_plan._ai_editor_en_iyi_gorsel(haber, haber["orijinal_url"])

        self.assertIs(secilen, kardes_foto)
        self.assertEqual(haber["gorsel_kaynagi"], "kardes_haber")
        self.assertEqual(haber["foto_atif"], "TRT Haber")
        self.assertEqual(haber["odak_x_yuzde"], 72)

    def test_fetch_photo_lisans_ve_puanlama(self):
        self.assertTrue(fetch_photo._lisans_uygun_mu("CC BY-SA 4.0"))
        self.assertFalse(fetch_photo._lisans_uygun_mu("CC BY-NC 4.0"))
        self.assertEqual(fetch_photo._aday_puani("Murat Kurum logo.png", 1600, 1200, "Murat Kurum"), -1)
        self.assertEqual(fetch_photo._aday_puani("Baska Biri portrait 2024.jpg", 1600, 1200, "Murat Kurum"), -1)
        tek = fetch_photo._aday_puani("Murat Kurum official portrait 2024.jpg", 1600, 2000, "Murat Kurum")
        cok = fetch_photo._aday_puani("Murat Kurum meets Ahmet Yilmaz summit 2024.jpg", 1600, 2000, "Murat Kurum")
        self.assertGreater(tek, cok)
        self.assertEqual(fetch_photo.aday_listesi_ara("Murat Kurum"), [])  # test modunda ağ yok

    def test_fetch_stock_puanlama_ve_original_url(self):
        dikey_iyi = {"id": 1, "width": 2000, "height": 2500, "src": {"original": "https://p.test/1_orig.jpg", "large2x": "https://p.test/1_l2x.jpg"}}
        yatay_orta = {"id": 3, "width": 2500, "height": 1400, "src": {"original": "https://p.test/3.jpg"}}
        yatay_kucuk = {"id": 2, "width": 800, "height": 450, "src": {"original": "https://p.test/2.jpg"}}
        self.assertGreaterEqual(fetch_stock._aday_puani(dikey_iyi), 45)
        self.assertGreater(fetch_stock._aday_puani(dikey_iyi), fetch_stock._aday_puani(yatay_orta))
        self.assertEqual(fetch_stock._aday_puani(yatay_kucuk), -1)

        img_bytes = _jpeg_bayt(_keskin_foto((1200, 1500)))
        r_api = MagicMock(status_code=200, json=lambda: {"photos": [dikey_iyi]})
        r_img = MagicMock(status_code=200, content=img_bytes)
        with patch("src.config.env_al", return_value="pexels-key"), \
             patch("src.fetch_stock.requests.get", side_effect=[r_api, r_api, r_img]) as m_get:
            yol = fetch_stock.stok_fotografi_ara("modern apartment", cikti_yolu=self.tmp / "p.jpg")
        self.assertEqual(yol, self.tmp / "p.jpg")
        self.assertEqual(m_get.call_args_list[-1].args[0], "https://p.test/1_orig.jpg")

    def test_fetch_web_image_akilli_sorgu_ve_kelime_ortusmesi(self):
        sorgular = fetch_web_image.akilli_haber_sorgulari({
            "orijinal_baslik": "SON DAKİKA: Silivri imar planı askıya çıktı",
            "gorsel_konu": "Silivri imar",
        })
        self.assertEqual(sorgular[0], "Silivri imar")
        self.assertFalse(any("son dakika" in s.lower() for s in sorgular))

    def test_onay_slayt_id_ve_url_aktarir_gorsel_kaynagi_dbde_kalir(self):
        haber = {
            "id": 404,
            "kaynak": "NTV Ekonomi",
            "orijinal_baslik": "Konut fiyatları",
            "orijinal_url": "https://ntv.com.tr/konut",
            "manset": "Konut fiyatları yükseldi",
            "kategori": "ekonomi",
            "detay_metni": json.dumps({"format_turu": "dailybrief", "manset": "Konut fiyatları yükseldi"}),
        }
        yakalanan = {}

        def sahte_uret(veri, **kw):
            yakalanan.update(veri)
            return [self.tmp / "s1.jpg"]

        with patch("src.yeni_formatlar.slaytlari_uret", side_effect=sahte_uret):
            onay_slayt.slaytlari_ciz(404, haber, json.loads(haber["detay_metni"]), "dailybrief")
        self.assertEqual(yakalanan.get("id"), 404)
        self.assertEqual(yakalanan.get("orijinal_url"), "https://ntv.com.tr/konut")

    def test_kardes_eslestirme_genel_terim_ve_kaynak_kuyrugunu_eler(self):
        # Vaka #6260: "Yapay zeka" veya yayıncı adı ("New Turk Post") üzerinden alakasız eşleşme olmamalı
        baslik = "Yapay zeka riskli binaları tespit edecek: Türkiye'nin kentsel dönüşüm haritasında değişim — New Turk Post - نيو ترك بوست"
        kelimeler, isimler = kardes.konu_imzasi(baslik)
        self.assertNotIn("yapay", isimler)
        self.assertNotIn("zeka", isimler)
        self.assertNotIn("post", isimler)
        self.assertNotIn("post", kelimeler)
        self.assertIn("kentsel", kelimeler)
        self.assertIn("dönüşüm", kelimeler)

        with db._baglanti_al() as conn:
            conn.executemany(
                "INSERT INTO haberler (id, kaynak, orijinal_baslik, orijinal_url, eklenme_tarihi, durum) VALUES (?, ?, ?, ?, datetime('now'), 'yeni')",
                [
                    (701, "AA", 'TCMB\'den "Yapay Zeka Yatırımları Türkiye\'nin Küresel İhracattaki Payını Nasıl Etkiliyor?" analizi', "https://aa.com.tr/yz-ihracat"),
                    (702, "Milliyet", "Yapay Zeka devleri Kongre karşısına çıkıyor: Musk, Zuckerberg, Altman", "https://milliyet.com.tr/yz-kongre"),
                    (703, "New Turk Post", "4 Ocak karar günü: Türkiye'de kira artışını belirleyecek tek rakam — New Turk Post", "https://newturkpost.com/kira"),
                    (704, "TRT Haber", "Kentsel dönüşüm kapsamında riskli binaların tespiti hızlanıyor", "https://trthaber.com/kentsel-donusum"),
                ],
            )
            conn.commit()
            bulunan = kardes.kardes_linkler(conn, {"id": 6260, "orijinal_baslik": baslik, "orijinal_url": "https://newturkpost.com/kd"})
        self.assertIn("https://trthaber.com/kentsel-donusum", bulunan)
        self.assertNotIn("https://aa.com.tr/yz-ihracat", bulunan)
        self.assertNotIn("https://milliyet.com.tr/yz-kongre", bulunan)
        self.assertNotIn("https://newturkpost.com/kira", bulunan)

    def test_ai_editor_karar2_none_olursa_kardes_fotoyu_reddeder(self):
        kardes_foto = _keskin_foto((1600, 900), (30, 130, 60))
        haber = {
            "id": 605,
            "kaynak": "Yerel Site",
            "orijinal_baslik": "Kentsel dönüşüm haritası değişiyor",
            "orijinal_url": "https://yerel.example/kd",
        }
        with patch.object(haber_arka_plan, "_aday_havuzu_indir", side_effect=[
            [],  # birincil sitede geçerli aday yok
            [{"foto": kardes_foto, "kaynak": "AA", "url": "https://aa.com.tr/x.jpg", "alan": 1600 * 900}],
        ]), \
             patch("src.cizim.haber_arka_plan.kardes_linkler", return_value=["https://aa.com.tr/x"]), \
             patch("src.cizim.kardes_foto.canli_kardes_linkler", return_value=[]), \
             patch("src.gorsel_denetim.en_iyi_gorseli_sec", return_value=None):
            secilen = haber_arka_plan._ai_editor_en_iyi_gorsel(haber, haber["orijinal_url"])
        self.assertIsNone(secilen)
        self.assertNotEqual(haber.get("gorsel_kaynagi"), "kardes_haber")

    def test_vision_503_modeli_atlar_ve_timeout_siniri_14(self):
        r503 = MagicMock(status_code=503, text="overloaded")
        r200 = MagicMock(status_code=200, text="ok")
        r200.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"konuyu_gosteriyor_mu": true, "baglam_uyuyor_mu": true, "filigran_veya_logo_var_mi": false, "fotografta_ne_var": "bina", "sebep": "ok"}'}]}}]}
        with patch.object(gorsel_denetim, "_anahtarlar", return_value=["k1", "k2"]), \
             patch("src.generate_text._anahtarlari_al", return_value=[("ANA", "k1"), ("YEDEK", "k2")]), \
             patch.object(gorsel_denetim.requests, "post", side_effect=[r503, r200]) as m_post:
            sonuc = gorsel_denetim.gorseli_denetle(
                _keskin_foto((400, 300)),
                "Kentsel dönüşüm",
                ayarlar={"gemini": {"zaman_asimi": 90}},
            )
        self.assertIsNotNone(sonuc)
        # 503 sonrası ikinci anahtarla aynı modeli denemeden doğrudan 2. modele geçmeli
        self.assertEqual(m_post.call_count, 2)
        self.assertIn(gorsel_denetim.MODELLER[0], m_post.call_args_list[0].args[0])
        self.assertIn(gorsel_denetim.MODELLER[1], m_post.call_args_list[1].args[0])
        self.assertLessEqual(m_post.call_args_list[0].kwargs["timeout"], 14)


if __name__ == "__main__":
    unittest.main(verbosity=2)
