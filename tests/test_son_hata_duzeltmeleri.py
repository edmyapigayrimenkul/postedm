"""
tests/test_son_hata_duzeltmeleri.py — LinkedIn hata görünürlüğü / 401 yenileme ve Cloudflare WAF önbelleği testleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import unittest
from unittest.mock import MagicMock, patch

from src import fetch_article, linkedin
from src.yayin.baglam import Istek, YayinBaglami
from src.yayin.ilerleme import Ilerleme
from src.yayin.kanallar import li


class TestSonHataDuzeltmeleri(unittest.TestCase):
    def tearDown(self):
        fetch_article.waf_onbellek_temizle()
        linkedin._hata_kaydet("")

    def test_linkedin_hata_nedeni_ve_401_yenileme(self):
        r401 = MagicMock(status_code=401, text='{"message":"Expired token"}')
        r401.json.return_value = {"message": "Expired token"}
        r403 = MagicMock(status_code=403, text='{"message":"Forbidden scope"}')
        r403.json.return_value = {"message": "Forbidden scope"}
        r201 = MagicMock(status_code=201, headers={"x-restli-id": "urn:li:share:999"}, text="")

        # 1) HTTP 403 -> detaylı sebep son_hata_nedeni()'ye yazılır
        with patch.object(linkedin, "_hesap_bilgileri", return_value=("tok_eski", "urn:li:organization:123")), \
             patch.object(linkedin.requests, "post", return_value=r403):
            self.assertIsNone(linkedin.paylas("Kurumsal analiz metni"))
        self.assertIn("HTTP 403", linkedin.son_hata_nedeni())
        self.assertIn("Forbidden scope", linkedin.son_hata_nedeni())

        # 2) HTTP 401 + başarılı yenileme (canlı mod) -> tek sefer yeniden dener ve yayınlar
        with patch("src.config.test_modu", return_value=False), \
             patch.object(linkedin, "_hesap_bilgileri", return_value=("tok_eski", "urn:li:organization:123")), \
             patch("src.refresh_token.linkedin_token_yenile", return_value="tok_yeni") as m_yenile, \
             patch("src.refresh_token.github_secret_guncelle", return_value=True), \
             patch.object(linkedin.requests, "post", side_effect=[r401, r201]) as m_post:
            pid = linkedin.paylas("Kurumsal analiz metni")
        self.assertEqual(pid, "urn:li:share:999")
        m_yenile.assert_called_once()
        self.assertEqual(m_post.call_count, 2)
        self.assertEqual(m_post.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer tok_yeni")

        # 3) li.yayinla son_hata_nedeni() varsa rapora yazar, yoksa 'Hata oluştu' der
        baglam = YayinBaglami(
            istek=Istek(tur="haber", ref_id="1", hedef="linkedin", hedefler={"linkedin"}),
            haber={"manset": "Test"},
        )
        ilerleme = Ilerleme(hedef_kanallar=["linkedin"], mesaj_id=None, baslik="Test")
        with patch.object(linkedin, "kullanilabilir_mi", return_value=True), \
             patch.object(linkedin, "paylas", return_value=None), \
             patch.object(linkedin, "son_hata_nedeni", return_value="HTTP 401 — jeton süresi dolmuş"):
            sonuc = li.yayinla(baglam, ilerleme)
        self.assertIn("HTTP 401", sonuc.satirlar[0].metin)

        with patch.object(linkedin, "kullanilabilir_mi", return_value=True), \
             patch.object(linkedin, "paylas", return_value=None), \
             patch.object(linkedin, "son_hata_nedeni", return_value=""):
            sonuc_bos = li.yayinla(baglam, ilerleme)
        self.assertIn("Hata oluştu", sonuc_bos.satirlar[0].metin)

    def test_fetch_article_cf_mitigated_alan_adi_onbellegi(self):
        waf = MagicMock(status_code=403, headers={"cf-mitigated": "challenge"})
        with patch.object(fetch_article.requests, "get", return_value=waf) as m_get, \
             patch.object(fetch_article, "_curl_cffi_getir", return_value=None) as m_cffi:
            self.assertIsNone(fetch_article._sayfayi_getir("https://www.ekonomim.com/haber-1"))
            self.assertIsNone(fetch_article._sayfayi_getir("https://ekonomim.com/haber-2"))
        # İkinci URL aynı alan adından geldiği için ağ isteği atılmamalı
        self.assertEqual(m_get.call_count, 1)
        self.assertEqual(m_cffi.call_count, 1)

        fetch_article.waf_onbellek_temizle()
        with patch.object(fetch_article.requests, "get", return_value=waf) as m_get2, \
             patch.object(fetch_article, "_curl_cffi_getir", return_value=None):
            self.assertIsNone(fetch_article._sayfayi_getir("https://www.ekonomim.com/haber-3"))
        self.assertEqual(m_get2.call_count, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
