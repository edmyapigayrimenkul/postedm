"""
tests/test_youtube_meta.py
YouTube metadata ve emlak ofisi kimliği testleri.
"""

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import youtube


class TestYouTubeMeta(unittest.TestCase):
    @patch("src.youtube.projeleri_getir", return_value=[{"proje_no": 1, "client_id": "c1", "client_secret": "s1", "refresh_token": "r1"}])
    @patch("src.youtube.access_token_al", return_value="sahte_token")
    @patch("src.youtube.gunluk_yukleme_sayisi_al", return_value=0)
    @patch("src.youtube.gunluk_yukleme_sayisi_artir")
    @patch("src.youtube.youtube_icin_sesli_video_hazirla")
    @patch("requests.post")
    def test_hukuk_kelimesi_arindirma_ve_emlak_etiketleri(self, mock_post, mock_ses, mock_artir, mock_sayi, mock_token, mock_projeler):
        mock_ses.return_value = MagicMock(stat=MagicMock(return_value=MagicMock(st_size=1024)))
        mock_init_resp = MagicMock(status_code=200, headers={"Location": "https://upload.url"})
        mock_post.return_value = mock_init_resp

        with patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "stat", return_value=MagicMock(st_size=1024)), \
             patch.object(Path, "read_bytes", return_value=b"x" * 1024), \
             patch("builtins.open", MagicMock()), \
             patch("requests.put", return_value=MagicMock(status_code=200, json=lambda: {"id": "vid123"})):
            res = youtube.shorts_yukle(
                "video.mp4",
                baslik="Hukuk Bülteni // Hukuki Danışmanlık",
                aciklama="Hukuki Vaka analizi ve Hukuk Bürosu bilgilendirmesi.",
                etiketler=["Hukuk", "Avukat", "Dava", "Silivri", "Arsa"],
            )

        self.assertTrue(res.get("durum"))
        # post çağrısındaki payload'ı incele
        args, kwargs = mock_post.call_args
        payload = json.loads(kwargs["data"])
        snippet = payload["snippet"]

        # 1. Başlıkta Hukuk Bülteni yerine Emlak Bülteni, Gayrimenkul Danışmanlığı olmalı
        self.assertNotIn("Hukuk Bülteni", snippet["title"])
        self.assertIn("Emlak Bülteni", snippet["title"])

        # 2. Açıklamada Hukuk Bürosu yerine Emlak Ofisi olmalı
        self.assertNotIn("Hukuk Bürosu", snippet["description"])
        self.assertIn("Emlak Ofisi", snippet["description"])
        self.assertIn("EDM Yapı & Gayrimenkul", snippet["description"])

        # 3. Etiketlerde Hukuk, Avukat, Dava silinmiş olmalı; Emlak ve Arsa kalmalı, açıklama etiketleri eklenmeli
        tags = snippet["tags"]
        self.assertNotIn("Hukuk", tags)
        self.assertNotIn("Avukat", tags)
        self.assertNotIn("Dava", tags)
        self.assertIn("Emlak", tags)
        self.assertIn("Gayrimenkul", tags)
        self.assertIn("Arsa", tags)
        self.assertIn("Silivri", tags)
        self.assertEqual(snippet.get("defaultAudioLanguage"), "tr")
        self.assertLessEqual(len(tags), 15)

    @patch("src.youtube.projeleri_getir", return_value=[{"proje_no": 1, "client_id": "c1", "client_secret": "s1", "refresh_token": "r1"}])
    @patch("src.youtube.access_token_al", return_value="sahte_token")
    @patch("src.youtube.gunluk_yukleme_sayisi_al", return_value=0)
    @patch("src.youtube.gunluk_yukleme_sayisi_artir")
    @patch("src.youtube.youtube_icin_sesli_video_hazirla")
    @patch("requests.post")
    def test_youtube_publish_at_isinma_baslik_kirpma_ve_aciklama_etiketleri(
        self, mock_post, mock_ses, mock_artir, mock_sayi, mock_token, mock_projeler
    ):
        from src.yayin.baglam import Istek, YayinBaglami
        from src.yayin.ilerleme import Ilerleme
        from src.yayin.kanallar import yt as yt_kanal
        from src.yayin.sonuc import YAYINDA

        mock_ses.return_value = MagicMock(stat=MagicMock(return_value=MagicMock(st_size=1024)))
        mock_post.return_value = MagicMock(status_code=200, headers={"Location": "https://upload.url"})

        with patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "stat", return_value=MagicMock(st_size=1024)), \
             patch.object(Path, "read_bytes", return_value=b"x" * 1024), \
             patch("requests.put", return_value=MagicMock(status_code=200, json=lambda: {"id": "vid_warm"})), \
             patch("src.youtube.db.ayar_oku", return_value="OTOMATIK"):
            uzun_baslik = "Silivri Bölgesinde Yeni İmar Planı Askıya Çıktı ve Arsa Yatırımcıları İçin Kritik Süreç Resmen Başladı"
            res = youtube.shorts_yukle(
                "video.mp4",
                baslik=uzun_baslik,
                aciklama="Kısa analiz #SilivriImar #ArsaYatirimi #HukukBurosu\n\nedmyapigayrimenkul.com",
            )

        payload = json.loads(mock_post.call_args.kwargs["data"])
        self.assertEqual(payload["status"]["privacyStatus"], "private")
        self.assertTrue(payload["status"]["publishAt"].endswith("Z"))
        self.assertIn("TSİ", res["publish_at_tsi"])
        self.assertTrue(payload["snippet"]["title"].endswith("#Shorts"))
        self.assertLessEqual(len(payload["snippet"]["title"]), 100)
        self.assertIn("SilivriImar", payload["snippet"]["tags"])
        self.assertIn("ArsaYatirimi", payload["snippet"]["tags"])
        self.assertFalse(any("hukuk" in t.lower() for t in payload["snippet"]["tags"]))

        # KAPALI ayarında anında public
        with patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "stat", return_value=MagicMock(st_size=1024)), \
             patch.object(Path, "read_bytes", return_value=b"x" * 1024), \
             patch("requests.put", return_value=MagicMock(status_code=200, json=lambda: {"id": "vid_pub"})), \
             patch("src.youtube.db.ayar_oku", return_value="KAPALI"):
            res_kapali = youtube.shorts_yukle("video.mp4", baslik="Kısa Başlık", aciklama="Özet")
        payload_kapali = json.loads(mock_post.call_args.kwargs["data"])
        self.assertEqual(payload_kapali["status"]["privacyStatus"], "public")
        self.assertNotIn("publishAt", payload_kapali["status"])
        self.assertNotIn("publish_at_tsi", res_kapali)

        # yt.yayinla planlı sonuçta YAYINDA + saat etiketi üretmeli
        with tempfile.NamedTemporaryFile(suffix=".mp4") as tf:
            tf.write(b"v")
            tf.flush()
            b = YayinBaglami(istek=Istek(tur="haber", ref_id="1", hedef="yt", hedefler={"yt"}), baslik="Başlık", caption="Cap", sesli_video_yolu=Path(tf.name))
            with patch("src.yayin.kanallar.yt.youtube.shorts_yukle", return_value={"durum": True, "url": "https://youtu.be/w", "publish_at_tsi": "19:15 TSİ"}):
                ks = yt_kanal.yayinla(b, Ilerleme(["youtube"], None, "Başlık"))
        self.assertEqual(ks.satirlar[0].durum, YAYINDA)
        self.assertIn("Planlandı (19:15 TSİ", ks.satirlar[0].metin)

    def test_youtube_azami_gunluk_video_sifir_kotayi_kapatir(self):
        with patch("src.config.ayar_al", return_value=0):
            self.assertEqual(youtube.azami_gunluk_video(), 0)
        with patch("src.config.ayar_al", return_value=12):
            self.assertEqual(youtube.azami_gunluk_video(), 12)
        with patch("src.config.ayar_al", return_value=0), \
             patch("src.youtube.projeleri_getir", return_value=[{"proje_no": 1, "client_id": "c1", "client_secret": "s1", "refresh_token": "r1"}]), \
             patch("src.youtube.access_token_al", return_value="tok"), \
             patch("src.youtube.gunluk_yukleme_sayisi_al", return_value=25), \
             patch("src.youtube.gunluk_yukleme_sayisi_artir"), \
             patch("src.youtube.youtube_icin_sesli_video_hazirla", return_value=Path("x.mp4")), \
             patch("src.youtube.db.ayar_oku", return_value="KAPALI"), \
             patch("requests.post", return_value=MagicMock(status_code=200, headers={"Location": "https://upload.url"})), \
             patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "stat", return_value=MagicMock(st_size=512)), \
             patch.object(Path, "read_bytes", return_value=b"v" * 512), \
             patch("requests.put", return_value=MagicMock(status_code=200, json=lambda: {"id": "vid_nolimit"})):
            res = youtube.shorts_yukle("video.mp4", baslik="Kota Testi", aciklama="Test")
        self.assertTrue(res["durum"])
        self.assertEqual(res["video_id"], "vid_nolimit")

    def test_youtube_baslik_optimizasyonu_ve_konu_oncelikli_etiketler(self):
        """Kapak vurgusundaki orta-cümle BÜYÜK HARF sakinleştirilir; konu etiketleri sabitlerden önce gelir."""
        self.assertEqual(
            youtube.baslik_optimize_et("Ruhsatsız yapıda BİR AY İÇİNDE bina yıktırılır"),
            "Ruhsatsız yapıda bir ay içinde bina yıktırılır",
        )
        self.assertEqual(
            youtube.baslik_optimize_et("TOKİ ve TCMB kararları konut piyasasını nasıl etkiler"),
            "TOKİ ve TCMB kararları konut piyasasını nasıl etkiler",
        )

        with patch("src.youtube.projeleri_getir", return_value=[{"proje_no": 1, "client_id": "c1", "client_secret": "s1", "refresh_token": "r1"}]), \
             patch("src.youtube.access_token_al", return_value="tok"), \
             patch("src.youtube.gunluk_yukleme_sayisi_al", return_value=0), \
             patch("src.youtube.gunluk_yukleme_sayisi_artir"), \
             patch("src.youtube.youtube_icin_sesli_video_hazirla", return_value=Path("x.mp4")), \
             patch("src.youtube.db.ayar_oku", return_value="KAPALI"), \
             patch("requests.post", return_value=MagicMock(status_code=200, headers={"Location": "https://upload.url"})) as mock_post, \
             patch.object(Path, "exists", return_value=True), \
             patch.object(Path, "stat", return_value=MagicMock(st_size=512)), \
             patch.object(Path, "read_bytes", return_value=b"v" * 512), \
             patch("requests.put", return_value=MagicMock(status_code=200, json=lambda: {"id": "vid_seo"})):
            res = youtube.shorts_yukle(
                "video.mp4",
                baslik="Ev alırken NOTER SÖZLEŞMESİ yoksa ödeme yok",
                aciklama="TOKİ sosyal konut ve satış vaadi sözleşmesi rehberi.",
            )
        self.assertTrue(res["durum"])
        payload = json.loads(mock_post.call_args.kwargs["data"])
        self.assertEqual(payload["snippet"]["title"], "Ev alırken noter sözleşmesi yoksa ödeme yok #Shorts")
        tags = payload["snippet"]["tags"]
        # Konu etiketleri (TOKİ, SosyalKonut, SatışVaadi) genel sabit etiketlerden önce gelmeli
        self.assertEqual(tags[0], "Shorts")
        self.assertIn("TOKİ", tags[:5])
        self.assertLess(tags.index("TOKİ"), tags.index("Emlak"))


if __name__ == "__main__":
    unittest.main()
