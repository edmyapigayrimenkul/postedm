"""
tests/test_kanal_standartlari.py — Kanala Özel Standart Boyut, Video ve Ses Doğrulama Testleri

Kullanıcı İstekleri:
1. Her kanala standart tanımlı formatta paylaşım yapılır.
2. Instagram & TikTok: Reels seçilmediği sürece Carousel (tek sayfaysa Tekil Resim).
3. Reels seçilirse: IG ve TT video (Reels) olarak gider.
4. Story: Her zaman 9:16 Story formatında Instagram ve Facebook Story'ye iletilir.
5. Threads: Her zaman 4:5 fotoğraf ve zincir yapısında.
6. Facebook: Her zaman Reels (video) ve arkaplan sesli.
7. YouTube: Her zaman Shorts (video) ve arkaplan sesli.
"""

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from scripts import yayinla
from src import db


class TestKanalStandartlari(unittest.TestCase):

    def setUp(self):
        from PIL import Image
        self.dummy_video = KOK / "data/output/test_mock_video.mp4"
        self.dummy_video.parent.mkdir(parents=True, exist_ok=True)
        self.dummy_video.write_bytes(b"dummy video content")

        self.dummy_img = KOK / "data/output/test_mock_img.jpg"
        im = Image.new("RGB", (100, 100), color="blue")
        im.save(self.dummy_img, "JPEG")

        # Kanal yönlendirmesi testi; yayın kapısının kendisi test_sifir_tolerans'ta
        self._kapi = patch("src.telegram.akislar.kapi.yayin_kapisi", return_value=(True, []))
        self._kapi.start()

    def tearDown(self):
        self._kapi.stop()
        self.dummy_video.unlink(missing_ok=True)
        self.dummy_img.unlink(missing_ok=True)

    def test_coklu_slayt_standart_akis(self):
        """Reels seçilmediğinde: IG ve TT carousel, FB ve YT video(sesli), Story story, Threads zincir."""
        haber = {
            "id": 888,
            "manset": "Test Çoklu Slayt",
            "ig_caption": "Test açıklama",
            "detay_metni": json.dumps({"giris": "a"}),
            "slayt_yollari": json.dumps([str(self.dummy_img), str(self.dummy_img)]),
            "slayt_urlleri": json.dumps(["https://cdn.com/1.jpg", "https://cdn.com/2.jpg"]),
        }
        with (
            patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "haber", "--id", "888", "--hedef", "hepsi"]),
            patch.object(yayinla.db, "haber_getir", return_value=haber),
            patch.object(yayinla.db, "haber_guncelle"),
            patch.object(yayinla.db, "onay_istegi_sonuclandir"),
            patch.object(yayinla.upload_image, "gorsel_yukle", return_value="https://cdn.example.com/story.jpg"),
            patch.object(yayinla.instagram, "carousel_yayinla", return_value="ig-c123") as ig_carousel,
            patch.object(yayinla.instagram, "tekil_gorsel_yayinla") as ig_tekil,
            patch.object(yayinla.instagram, "story_yayinla", return_value="ig-s123") as ig_story,
            patch.object(yayinla.tiktok, "foto_yayinla", return_value={"durum": True, "publish_id": "tt-p123"}) as tt_foto,
            patch.object(yayinla.threads, "zincir_paylas_sonuc", return_value={"kok_id": "th-z123", "yayinlanan": 2, "toplam": 2, "eksik": []}) as th_zincir,
            patch.object(yayinla.video, "slaytlardan_reels_uret", return_value=self.dummy_video),
            patch.object(yayinla.ses, "sesli_video_hazirla", return_value=self.dummy_video) as ses_hazirla,
            patch.object(yayinla.facebook, "paylas", return_value="fb-p123") as fb_paylas,
            patch.object(yayinla.facebook, "story_yayinla", return_value="fb-s123") as fb_story,
            patch.object(yayinla.youtube, "shorts_yukle", return_value={"durum": True, "url": "https://youtu.be/x"}) as yt_shorts,
            patch.object(yayinla.linkedin, "paylas", return_value="li-p123") as li_paylas,
            patch("src.telegram.istemci.mesaj_gonder"),
            patch("src.telegram.medya_istek.video_gonder") as tg_video,
            patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
        ):
            yayinla.main()

            # 1. Instagram carousel gitmeli, tekil çağrılmamalı
            ig_carousel.assert_called_once()
            ig_tekil.assert_not_called()

            # 2. TikTok fotoğraf carousel gitmeli
            tt_foto.assert_called_once()

            # 3. Threads zincir paylaşımı gitmeli
            th_zincir.assert_called_once()

            # 4. Story Instagram ve Facebook'a gitmeli
            ig_story.assert_called_once()
            fb_story.assert_called_once()

            # 5. Facebook standart gönderi gitmeli (Reels seçilmediği için)
            fb_paylas.assert_called_once()

            # 6. YouTube Shorts her zaman gitmeli
            yt_shorts.assert_called_once()

            # 7. Video için fon sesi mikslenmeli
            ses_hazirla.assert_called()

    def test_tek_sayfa_standart_akis(self):
        """Tek sayfa olduğunda: IG, TT ve FB standart resim/albüm, YT video(sesli)."""
        haber = {
            "id": 889,
            "manset": "Test Tek Sayfa",
            "ig_caption": "Tek sayfa açıklama",
            "detay_metni": json.dumps({"giris": "tek"}),
            "slayt_yollari": json.dumps([str(self.dummy_img)]),
            "slayt_urlleri": json.dumps(["https://cdn.com/tek.jpg"]),
        }
        with (
            patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "haber", "--id", "889", "--hedef", "hepsi"]),
            patch.object(yayinla.db, "haber_getir", return_value=haber),
            patch.object(yayinla.db, "haber_guncelle"),
            patch.object(yayinla.db, "onay_istegi_sonuclandir"),
            patch.object(yayinla.upload_image, "gorsel_yukle", return_value="https://cdn.example.com/story.jpg"),
            patch.object(yayinla.instagram, "tekil_gorsel_yayinla", return_value="ig-tek-123") as ig_tekil,
            patch.object(yayinla.instagram, "carousel_yayinla") as ig_carousel,
            patch.object(yayinla.instagram, "story_yayinla", return_value="ig-s-tek") as ig_story,
            patch.object(yayinla.tiktok, "foto_yayinla", return_value={"durum": True, "publish_id": "tt-tek-123"}) as tt_foto,
            patch.object(yayinla.threads, "paylas", return_value="th-tek-123") as th_paylas,
            patch.object(yayinla.video, "slaytlardan_reels_uret", return_value=self.dummy_video),
            patch.object(yayinla.ses, "sesli_video_hazirla", return_value=self.dummy_video),
            patch.object(yayinla.facebook, "paylas", return_value="fb-p-tek") as fb_paylas,
            patch.object(yayinla.facebook, "story_yayinla", return_value="fb-s-tek") as fb_story,
            patch.object(yayinla.youtube, "shorts_yukle", return_value={"durum": True, "url": "https://youtu.be/y"}) as yt_shorts,
            patch.object(yayinla.linkedin, "paylas", return_value="li-p123") as li_paylas,
            patch("src.telegram.istemci.mesaj_gonder"),
            patch("src.telegram.medya_istek.video_gonder") as tg_video,
            patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
        ):
            yayinla.main()

            # IG tekil resim gitmeli
            ig_tekil.assert_called_once()
            ig_carousel.assert_not_called()

            # TikTok foto gitmeli
            tt_foto.assert_called_once()

            # Threads tekil paylaşım gitmeli
            th_paylas.assert_called_once()

            # Story Instagram ve Facebook'a gitmeli
            ig_story.assert_called_once()
            fb_story.assert_called_once()

            # FB standart gönderi, YT Shorts video olarak devam etmeli
            fb_paylas.assert_called_once()
            yt_shorts.assert_called_once()

    def test_reels_secildiginde_ig_ve_tt_video_olur(self):
        """Reels seçildiğinde: IG reels teslim edilir ve TT video yüklenir."""
        haber = {
            "id": 890,
            "manset": "Test Reels Modu",
            "ig_caption": "Reels açıklama",
            "detay_metni": json.dumps({"giris": "reels"}),
            "slayt_yollari": json.dumps(["data/output/s1.jpg", "data/output/s2.jpg"]),
            "slayt_urlleri": json.dumps(["https://cdn.com/1.jpg", "https://cdn.com/2.jpg"]),
        }
        with (
            patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "haber", "--id", "890", "--hedef", "reels,tiktok,facebook,youtube,ses_muzikli"]),
            patch.object(yayinla.db, "haber_getir", return_value=haber),
            patch.object(yayinla.db, "haber_guncelle"),
            patch.object(yayinla.db, "onay_istegi_sonuclandir"),
            patch.object(yayinla.instagram, "carousel_yayinla") as ig_carousel,
            patch.object(yayinla.instagram, "tekil_gorsel_yayinla") as ig_tekil,
            patch.object(yayinla.instagram, "reels_yayinla", return_value="ig-reel-890") as ig_reels,
            patch.object(yayinla.upload_image, "video_yukle", return_value="https://cdn.com/v890.mp4") as vid_yukle,
            patch("src.telegram.medya_istek.video_gonder") as tg_video,
            patch.object(yayinla.tiktok, "video_yukle", return_value={"durum": True, "publish_id": "tt-vid-123"}) as tt_video,
            patch.object(yayinla.tiktok, "foto_yayinla") as tt_foto,
            patch.object(yayinla.video, "slaytlardan_reels_uret", return_value=self.dummy_video),
            patch.object(yayinla.ses, "anlatimli_video_uret", return_value=self.dummy_video),
            patch.object(yayinla.ses, "sesli_video_hazirla", return_value=self.dummy_video),
            patch.object(yayinla.facebook, "video_yayinla", return_value="fb-v-reels") as fb_video,
            patch.object(yayinla.youtube, "shorts_yukle", return_value={"durum": True, "url": "https://youtu.be/z"}) as yt_shorts,
            patch("src.telegram.istemci.mesaj_gonder"),
            patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
        ):
            yayinla.main()

            # IG Carousel ve tekil çağrılmamalı; Reels API'den yayınlanmalı ve Telegram'a da teslim edilmeli
            ig_carousel.assert_not_called()
            ig_tekil.assert_not_called()
            vid_yukle.assert_called_once()
            ig_reels.assert_called_once()
            tg_video.assert_called_once()

            # TikTok fotoğraf değil video yüklenmeli
            tt_foto.assert_not_called()
            tt_video.assert_called_once()

            # FB ve YT video gitmeli
            fb_video.assert_called_once()
            yt_shorts.assert_called_once()

    def test_reels_modunda_threads_onceden_yuklenmis_4_5_kullanir(self):
        """Reels modunda (9:16) Threads'e önceden üretilmiş 4:5 slayt URL'leri iletilmeli."""
        haber = {
            "id": 891,
            "manset": "Test Reels Threads 4:5",
            "ig_caption": "Reels açıklama",
            "detay_metni": json.dumps({
                "giris": "reels",
                "slayt_4x5_urlleri": ["https://cdn.com/feed_4x5_1.jpg", "https://cdn.com/feed_4x5_2.jpg"],
            }),
            "slayt_yollari": json.dumps(["data/output/reels_9x16_1.jpg", "data/output/reels_9x16_2.jpg"]),
            "slayt_urlleri": json.dumps(["https://cdn.com/reels_9x16_1.jpg", "https://cdn.com/reels_9x16_2.jpg"]),
        }
        with (
            patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "reels", "--id", "891", "--hedef", "threads"]),
            patch.object(yayinla.db, "haber_getir", return_value=haber),
            patch.object(yayinla.db, "haber_guncelle"),
            patch.object(yayinla.db, "onay_istegi_sonuclandir"),
            patch.object(yayinla.threads, "zincir_paylas_sonuc", return_value={"kok_id": "th-chain-45", "yayinlanan": 2, "toplam": 2, "eksik": []}) as th_zincir,
            patch("src.telegram.istemci.mesaj_gonder"),
            patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
        ):
            yayinla.main()

            th_zincir.assert_called_once()
            gonderilen_sayfalar = th_zincir.call_args[0][0]
            gonderilen_urller = [s["gorsel_url"] for s in gonderilen_sayfalar]
            # 9:16 URL'ler DEĞİL, 4:5 URL'ler gitmiş olmalı
            self.assertEqual(gonderilen_urller, ["https://cdn.com/feed_4x5_1.jpg", "https://cdn.com/feed_4x5_2.jpg"])

    def test_reels_modunda_4_5_yoksa_native_besleme_uretir(self):
        """Reels modunda 4:5 URL yoksa make_image olcu='besleme' ile 4:5 üretilip Threads'e iletilmeli."""
        haber = {
            "id": 892,
            "manset": "Test Native Besleme 4:5",
            "ig_caption": "Reels açıklama",
            "detay_metni": json.dumps({"manset": "Test", "spot": "Spot"}),
            "slayt_yollari": json.dumps(["data/output/reels_9x16_1.jpg", "data/output/reels_9x16_2.jpg"]),
            "slayt_urlleri": json.dumps(["https://cdn.com/reels_9x16_1.jpg", "https://cdn.com/reels_9x16_2.jpg"]),
        }
        mock_besleme_yollari = [Path("data/output/threads_4x5_1.jpg"), Path("data/output/threads_4x5_2.jpg")]
        with (
            patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "reels", "--id", "892", "--hedef", "threads"]),
            patch.object(yayinla.db, "haber_getir", return_value=haber),
            patch.object(yayinla.db, "haber_guncelle"),
            patch.object(yayinla.db, "onay_istegi_sonuclandir"),
            patch("src.make_image.otorite_gonderi_slaytlari_uret", return_value=mock_besleme_yollari) as mock_make_image,
            patch.object(yayinla.upload_image, "coklu_gorsel_yukle", return_value=["https://cdn.com/yeni_4x5_1.jpg", "https://cdn.com/yeni_4x5_2.jpg"]),
            patch.object(yayinla.threads, "zincir_paylas_sonuc", return_value={"kok_id": "th-chain-native", "yayinlanan": 2, "toplam": 2, "eksik": []}) as th_zincir,
            patch("src.telegram.istemci.mesaj_gonder"),
            patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
        ):
            yayinla.main()

            # make_image Threads için olcu="besleme" (4:5) ile çağrılmış olmalı
            mock_make_image.assert_any_call({"manset": "Test", "spot": "Spot"}, cikti_onek="threads_4x5_892", olcu="besleme")

            # Threads 4:5 URL'leri iletilmiş olmalı
            th_zincir.assert_called_once()
            gonderilen_sayfalar = th_zincir.call_args[0][0]
            gonderilen_urller = [s["gorsel_url"] for s in gonderilen_sayfalar]
            self.assertEqual(gonderilen_urller, ["https://cdn.com/yeni_4x5_1.jpg", "https://cdn.com/yeni_4x5_2.jpg"])

    def test_threads_4x5_yerel_dosyadan_public_url_iletir(self):
        """Gerçek 4:5 yerel görselde gorselleri_4_5_yap yerel yol dönse bile Threads'e HTTP URL gitmeli."""
        from PIL import Image

        img_4x5 = KOK / "data/output/test_th_4x5.jpg"
        Image.new("RGB", (1080, 1350), color="navy").save(img_4x5, "JPEG")
        try:
            haber = {
                "id": 893,
                "manset": "Threads Gerçek 4:5 Testi",
                "ig_caption": "Açıklama",
                "detay_metni": json.dumps({"giris": "a"}),
                "slayt_yollari": json.dumps([str(img_4x5)]),
                "slayt_urlleri": json.dumps(["https://cdn.com/4x5_ok.jpg"]),
            }
            with (
                patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "haber", "--id", "893", "--hedef", "threads"]),
                patch.object(yayinla.db, "haber_getir", return_value=haber),
                patch.object(yayinla.db, "haber_guncelle"),
                patch.object(yayinla.db, "onay_istegi_sonuclandir"),
                patch.object(yayinla.threads, "paylas", return_value="th-ok-893") as th_paylas,
                patch("src.telegram.istemci.mesaj_gonder"),
                patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
            ):
                yayinla.main()
            th_paylas.assert_called_once()
            self.assertEqual(th_paylas.call_args.args[1], ["https://cdn.com/4x5_ok.jpg"])
        finally:
            img_4x5.unlink(missing_ok=True)

    def test_threads_4x5_public_url_yoksa_cdn_yukler(self):
        """public_urller boşsa Threads yerel 4:5 görseli upload_image üzerinden CDN'e yüklemeli."""
        from PIL import Image

        img_4x5 = KOK / "data/output/test_th_cdn_4x5.jpg"
        Image.new("RGB", (1080, 1350), color="green").save(img_4x5, "JPEG")
        try:
            haber = {
                "id": 894,
                "manset": "Threads CDN Fallback Testi",
                "ig_caption": "Açıklama",
                "detay_metni": json.dumps({"giris": "a"}),
                "slayt_yollari": json.dumps([str(img_4x5)]),
                "slayt_urlleri": json.dumps([]),
            }
            with (
                patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "haber", "--id", "894", "--hedef", "threads"]),
                patch.object(yayinla.db, "haber_getir", return_value=haber),
                patch.object(yayinla.db, "haber_guncelle"),
                patch.object(yayinla.db, "onay_istegi_sonuclandir"),
                patch.object(yayinla.upload_image, "gorsel_yukle", return_value="https://cdn.com/yuklenen_4x5.jpg") as yukle,
                patch.object(yayinla.threads, "paylas", return_value="th-ok-894") as th_paylas,
                patch("src.telegram.istemci.mesaj_gonder"),
                patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
            ):
                yayinla.main()
            yukle.assert_called_once()
            th_paylas.assert_called_once()
            self.assertEqual(th_paylas.call_args.args[1], ["https://cdn.com/yuklenen_4x5.jpg"])
        finally:
            img_4x5.unlink(missing_ok=True)

    def test_linkedin_reels_9x16_gorseli_4x5_kirpar(self):
        """LinkedIn Reels modunda 9:16 görseli 4:5'e (1080x1350) kırparak iletmeli."""
        from PIL import Image

        img_9x16 = KOK / "data/output/test_li_9x16.jpg"
        kirpilmis = KOK / "data/output/linkedin_4x5_895_0.jpg"
        Image.new("RGB", (1080, 1920), color="red").save(img_9x16, "JPEG")
        try:
            haber = {
                "id": 895,
                "manset": "LinkedIn 9:16 Testi",
                "ig_caption": "Açıklama",
                "detay_metni": json.dumps({"giris": "reels", "spot": "Özet"}),
                "slayt_yollari": json.dumps([str(img_9x16)]),
                "slayt_urlleri": json.dumps(["https://cdn.com/r916.jpg"]),
            }
            with (
                patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "reels", "--id", "895", "--hedef", "linkedin"]),
                patch.object(yayinla.db, "haber_getir", return_value=haber),
                patch.object(yayinla.db, "haber_guncelle"),
                patch.object(yayinla.db, "onay_istegi_sonuclandir"),
                patch("src.linkedin.kullanilabilir_mi", return_value=True),
                patch.object(yayinla.linkedin, "paylas", return_value="li-ok-895") as li_paylas,
                patch("src.telegram.istemci.mesaj_gonder"),
                patch("src.telegram.sonuc_mesaji.sonucu_yaz"),
            ):
                yayinla.main()
            li_paylas.assert_called_once()
            dosyalar = li_paylas.call_args.kwargs.get("dosya_yollari")
            self.assertEqual(dosyalar, [str(kirpilmis)])
            with Image.open(dosyalar[0]) as sonuc_im:
                self.assertEqual(sonuc_im.size, (1080, 1350))
        finally:
            img_9x16.unlink(missing_ok=True)
            kirpilmis.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
