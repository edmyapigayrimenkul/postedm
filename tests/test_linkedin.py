"""
tests/test_linkedin.py — LinkedIn modülü birim ve entegrasyon testleri.
"""

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import unittest
from unittest.mock import patch, MagicMock
from src import linkedin


class TestLinkedIn(unittest.TestCase):
    def test_kullanilabilir_mi(self):
        with patch("src.config.env_al") as mock_env:
            mock_env.side_effect = lambda k: "fake_token" if k == "LINKEDIN_ACCESS_TOKEN" else ("12345" if k == "LINKEDIN_ORGANIZATION_URN" else "")
            self.assertTrue(linkedin.kullanilabilir_mi())

        with patch("src.config.env_al") as mock_env:
            mock_env.return_value = ""
            self.assertFalse(linkedin.kullanilabilir_mi())

    def test_linkedin_metni_hazirla(self):
        haber = {
            "manset": "Milli Emlak Çatalca'da 49 Bin TL'ye Arazi Satışına Başladı",
            "kanca": "47 İLDE 383 PARSEL // RESMİ SATIŞTA",
            "spot": "Hazine arazileri uygun ödeme seçenekleri ve emlak vergisi muafiyetiyle satışa sunuldu.",
            "detay_maddeleri": [
                {"etiket": "01 // RESMİ GELİŞME", "metin": "Çevre ve Şehircilik Bakanlığı 47 ilde ihaleleri açtı."},
                {"etiket": "02 // BÖLGESEL PİYASA", "metin": "Çatalca ve Silivri fiyat dengesini doğrudan etkileyecek."}
            ],
            "uzman_notu": "İhaleye girmeden önce zemin durumunu ve kadastro yolunu bizzat kontrol edin."
        }
        metin = linkedin.linkedin_metni_hazirla(haber)
        self.assertIn("47 İLDE 383 PARSEL", metin)
        self.assertIn("Milli Emlak Çatalca", metin)
        self.assertIn("RESMİ GELİŞME: Çevre ve Şehircilik Bakanlığı", metin)
        self.assertIn("UZMAN DEĞERLENDİRMESİ", metin)
        self.assertIn("#GayrimenkulYatırımı", metin)
        self.assertNotIn("Silivri, Çatalca ve Trakya", metin)
        self.assertIn("edmyapigayrimenkul.com", metin)

    def test_paylas_metin(self):
        with patch("src.linkedin._hesap_bilgileri") as mock_hesap, \
             patch("requests.post") as mock_post:
            mock_hesap.return_value = ("fake_token", "urn:li:organization:12345")
            mock_resp = MagicMock()
            mock_resp.status_code = 201
            mock_resp.headers = {"x-restli-id": "urn:li:share:987654"}
            mock_post.return_value = mock_resp

            post_id = linkedin.paylas("Test LinkedIn Gönderisi")
            self.assertEqual(post_id, "urn:li:share:987654")

    def test_paylas_sadece_organization(self):
        # Kişisel URN ile veya URN olmadan paylaşım KESİNLİKLE reddedilmeli
        with patch("src.linkedin._hesap_bilgileri") as mock_hesap:
            mock_hesap.return_value = ("fake_token", "urn:li:person:12345")
            self.assertIsNone(linkedin.paylas("Test"))

        with patch("src.linkedin._hesap_bilgileri") as mock_hesap:
            mock_hesap.return_value = ("fake_token", "")
            self.assertIsNone(linkedin.paylas("Test"))

    def test_linkedin_token_durumu_ve_yenileme(self):
        from src import refresh_token

        with patch("src.linkedin._hesap_bilgileri", return_value=("", "urn:li:organization:1")):
            d_eksik = refresh_token.linkedin_token_durumu()
            self.assertFalse(d_eksik["ok"])

        with patch("src.linkedin._hesap_bilgileri", return_value=("tok", "urn:li:organization:123")), \
             patch("requests.get", return_value=MagicMock(status_code=200)):
            d_ok = refresh_token.linkedin_token_durumu()
            self.assertTrue(d_ok["ok"])
            self.assertEqual(d_ok["durum_kodu"], 200)

        with patch("src.linkedin._hesap_bilgileri", return_value=("tok", "urn:li:organization:123")), \
             patch("requests.get", return_value=MagicMock(status_code=401)):
            d_401 = refresh_token.linkedin_token_durumu()
            self.assertFalse(d_401["ok"])
            self.assertEqual(d_401["durum_kodu"], 401)

        with patch("src.linkedin._hesap_bilgileri", return_value=("tok", "urn:li:organization:123")), \
             patch("requests.get", side_effect=[MagicMock(status_code=403), MagicMock(status_code=401)]):
            d_403_401 = refresh_token.linkedin_token_durumu()
            self.assertFalse(d_403_401["ok"])

        with patch("src.config.env_al", side_effect=lambda k: {"LINKEDIN_CLIENT_ID": "cid", "LINKEDIN_CLIENT_SECRET": "sec", "LINKEDIN_REFRESH_TOKEN": "ref"}.get(k, "")), \
             patch("requests.post", return_value=MagicMock(status_code=200, json=lambda: {"access_token": "yeni_tok", "refresh_token": "yeni_ref"})), \
             patch("src.refresh_token.env_guncelle") as env_yaz:
            yeni = refresh_token.linkedin_token_yenile()
            self.assertEqual(yeni, "yeni_tok")
            self.assertEqual(env_yaz.call_count, 2)

    def test_jeton_yenile_main_linkedin_sorunlu_bayragi(self):
        from scripts import jeton_yenile

        ortak = (
            patch("scripts.jeton_yenile.refresh_token.meta_token_durumu", return_value={"gecerli": True, "mesaj": "kalıcı"}),
            patch("scripts.jeton_yenile._insights_durumu", return_value=True),
            patch("scripts.jeton_yenile.refresh_token.threads_token_yenile", return_value="th_yeni"),
            patch("scripts.jeton_yenile.refresh_token.threads_token_durumu", return_value={"gecerli": True, "mesaj": "aktif"}),
            patch("scripts.jeton_yenile._youtube_durumu", return_value={"gecerli": True, "mesaj": "aktif"}),
            patch("src.tiktok.token_yenile", return_value="tt_ok"),
            patch("scripts.jeton_yenile.refresh_token.github_secret_guncelle", return_value=True),
        )
        with ortak[0], ortak[1], ortak[2], ortak[3], ortak[4], ortak[5], ortak[6], \
             patch("scripts.jeton_yenile.refresh_token.linkedin_token_durumu", return_value={"ok": False, "durum_kodu": 401, "sebep": "401"}), \
             patch("scripts.jeton_yenile.refresh_token.linkedin_token_yenile", return_value=None), \
             patch("sys.argv", ["jeton_yenile.py", "--sessiz"]):
            self.assertEqual(jeton_yenile.main(), 1)

        with ortak[0], ortak[1], ortak[2], ortak[3], ortak[4], ortak[5], ortak[6], \
             patch("scripts.jeton_yenile.refresh_token.linkedin_token_durumu", return_value={"ok": False, "durum_kodu": 401, "sebep": "401"}), \
             patch("scripts.jeton_yenile.refresh_token.linkedin_token_yenile", return_value="li_yeni"), \
             patch("sys.argv", ["jeton_yenile.py", "--sessiz"]):
            self.assertEqual(jeton_yenile.main(), 0)


if __name__ == "__main__":
    unittest.main()
