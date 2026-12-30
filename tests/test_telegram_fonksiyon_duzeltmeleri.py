"""
tests/test_telegram_fonksiyon_duzeltmeleri.py — Telegram, Reels, Manuel Paket ve Worker/Python sözleşme düzeltmeleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from PIL import Image

from scripts import hazirla, slayt_islem
from src import db, generate_text, instagram, telegram_bot, youtube, facebook
from src.telegram import kartlar
from src.yayin import hedef, kayit, rapor, videolar
from src.yayin.aksiyonlar import foto, taslak, yonetim
from src.yayin.baglam import YayinBaglami
from src.yayin.ilerleme import Ilerleme
from src.yayin.kanallar import fb as fb_kanal, reels as reels_kanal
from src.yayin.sonuc import BILGI, DagitimSonucu


def _gecici_dosya(d: Path, ad: str, boyut=None) -> Path:
    p = d / ad
    p.parent.mkdir(parents=True, exist_ok=True)
    if boyut:
        Image.new("RGB", boyut, (20, 40, 60)).save(p, "JPEG")
    else:
        p.write_bytes(b"mp4-sahte")
    return p


class TestTelegramFonksiyonDuzeltmeleri(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tg_fix_"))
        self.db_yolu = self.tmp / "test.db"
        self.p_db = patch("src.db.DB_YOLU", self.db_yolu)
        self.p_db.start()
        db.tablolari_olustur()

    def tearDown(self):
        self.p_db.stop()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _haber_ekle(self, hid=5961, **ek):
        veri = {
            "id": hid,
            "kaynak": "NTV Ekonomi",
            "orijinal_baslik": "Konut kredisi faizi düştü",
            "orijinal_url": f"https://example.com/haber/{hid}",
            "eklenme_tarihi": "2026-12-30T00:00:00+00:00",
            "onem_puani": 9,
            "kategori": "FINANS",
            "manset": "Konut Kredisi Düştü",
            "ig_caption": "Detaylı açıklama",
            "threads_metin": "Threads metni",
            "durum": "onay_bekliyor",
            "detay_metni": json.dumps({
                "format_turu": "dailybrief",
                "manset": "Konut Kredisi Düştü",
                "etkilesim_sorusu": "Sizce ev alma zamanı mı?",
            }, ensure_ascii=False),
            **ek,
        }
        cols = ", ".join(veri)
        with db._baglanti_al() as conn:
            conn.execute(f"INSERT INTO haberler ({cols}) VALUES ({', '.join('?' for _ in veri)})", tuple(veri.values()))
            conn.commit()
        return db.haber_getir(hid)

    def test_duz_yayinla_ig_reels_telegrama_yt_ve_fb_sesli_ve_telegrama(self):
        slayt = _gecici_dosya(self.tmp, "s1.jpg", (1080, 1920))
        muzikli = _gecici_dosya(self.tmp, "muzikli.mp4")
        sesli = _gecici_dosya(self.tmp, "anlatimli_sesli.mp4")
        b = YayinBaglami(
            istek=hedef.istek_olustur("haber", "5961", "reels,fb,yt"),
            haber={"id": 5961, "manset": "Test Başlık", "kategori": "FINANS"},
            detay={"format_turu": "dailybrief", "etkilesim_sorusu": "Ne dersiniz?"},
            baslik="Test Başlık",
            caption="Test açıklama",
            slayt_yollari=[str(slayt)],
            public_urller=["https://cdn.example.com/s1.jpg"],
        )
        hedef.bayraklari_belirle(b)
        self.assertIsNone(b.ses_modu)

        with patch("src.video.slaytlardan_reels_uret", return_value=muzikli), \
             patch("src.ses.fon_muzigi_sec", return_value={"anahtar": "a", "ad": "Fon", "atif": "Müzik: Fon"}), \
             patch("src.ses.sesli_video_hazirla", return_value=muzikli), \
             patch("src.ses.anlatimli_video_uret", side_effect=lambda sl, veri=None, muzik=True, sonuc=None: (sonuc.update({"anlatim": True, "tts_motoru": "Gemini TTS"}) or sesli)):
            notlar = videolar.hazirla(b)

        self.assertEqual(b.muzikli_video_yolu, muzikli)
        self.assertEqual(b.sesli_video_yolu, sesli)
        self.assertTrue(any("Gemini TTS" in n.metin for n in notlar))

        ilerleme = Ilerleme(["reels", "facebook_reels", "youtube"], None, "Test Başlık")
        with patch("src.instagram.reels_yayinla") as ig_api, \
             patch("src.telegram.medya_istek.video_gonder") as tg_vid, \
             patch("src.telegram.istemci.mesaj_gonder") as tg_msg, \
             patch("src.facebook.video_yayinla", return_value="FBV1") as fb_vid, \
             patch("src.youtube.shorts_yukle", return_value={"durum": True, "video_id": "YT1", "url": "https://youtu.be/YT1"}) as yt_vid:
            rs = reels_kanal.yayinla(b, ilerleme)
            fb_s = fb_kanal.yayinla(b, ilerleme)
            from src.yayin.kanallar import yt as yt_kanal
            yt_s = yt_kanal.yayinla(b, ilerleme)

        ig_api.assert_not_called()
        self.assertTrue(rs.ham.get("manuel_teslim"))
        self.assertEqual(rs.satirlar[0].durum, BILGI)
        self.assertEqual(tg_vid.call_args_list[0].args[0], muzikli)
        self.assertIn("Test açıklama", tg_msg.call_args.args[0])
        self.assertEqual(fb_vid.call_args.args[0], sesli)
        self.assertEqual(yt_vid.call_args.args[0], sesli)

        # Rapor: seslendirmeli video da ayrı dosya olarak Telegram'a teslim edilmeli
        sonuc = DagitimSonucu(kanallar={"reels": rs, "facebook_reels": fb_s, "youtube": yt_s})
        with patch("src.telegram.sonuc_mesaji.sonucu_yaz"), \
             patch("src.telegram.temizlik.icerik_onceki_mesajlarini_temizle"), \
             patch("src.telegram.medya_istek.video_gonder") as tg_rapor_vid:
            rapor.gonder(b, sonuc, 1.5)
        tg_rapor_vid.assert_called_once()
        self.assertEqual(tg_rapor_vid.call_args.args[0], sesli)

    def test_sadece_reels_duz_yayinla_hata_olmaz_onay_bekler(self):
        muzikli = _gecici_dosya(self.tmp, "muzikli.mp4")
        haber = self._haber_ekle(5962)
        b = YayinBaglami(
            istek=hedef.istek_olustur("haber", "5962", "reels"),
            haber=haber,
            detay=json.loads(haber["detay_metni"]),
            baslik=haber["manset"],
            caption="Açıklama",
            muzikli_video_yolu=muzikli,
        )
        hedef.bayraklari_belirle(b)
        with patch("src.telegram.medya_istek.video_gonder"), patch("src.telegram.istemci.mesaj_gonder"):
            rs = reels_kanal.yayinla(b, Ilerleme(["reels"], None, "x"))
        sonuc = DagitimSonucu(kanallar={"reels": rs})
        kayit.veritabanini_guncelle(b, sonuc)
        self.assertEqual(db.haber_getir(5962)["durum"], "onay_bekliyor")
        self.assertEqual(rs.etiket, "📲 Telegram'a Teslim")

    def test_manuel_paket_video_soru_ve_dogru_butonlar(self):
        slayt = _gecici_dosya(self.tmp, "s1.jpg", (1080, 1920))
        muzikli = _gecici_dosya(self.tmp, "manuel.mp4")
        self._haber_ekle(5963, slayt_yollari=json.dumps([str(slayt)]), slayt_urlleri=json.dumps(["https://cdn.example.com/s1.jpg"]))
        istek = hedef.istek_olustur("haber", "5963", "manuel_paket")

        with patch("src.yayin.videolar.muzikli_video_hazirla", return_value=muzikli), \
             patch("src.telegram.medya_istek.video_gonder") as tg_vid, \
             patch("src.telegram.istemci.mesaj_gonder") as tg_msg, \
             patch("src.generate_text.caption_zenginlestir", side_effect=lambda c, **kw: f"{c} | SORU={kw.get('etkilesim_sorusu')}"):
            yonetim.manuel_paket(istek)

        tg_vid.assert_called_once()
        self.assertEqual(tg_vid.call_args.args[0], muzikli)
        metin = tg_msg.call_args.args[0]
        self.assertIn("SORU=Sizce ev alma zamanı mı?", metin)
        markup = tg_msg.call_args.kwargs["reply_markup"]["inline_keyboard"]
        cbler = [b.get("callback_data", "") for r in markup for b in r]
        self.assertTrue(any(c.startswith("onayla:haber:story,th,fb_reels,yt,li:5963") for c in cbler), cbler)
        self.assertTrue(any(c.startswith("onay_menu_don:1:") and "r" in c for c in cbler), cbler)

    def test_foto_adaylar_dict_reply_markup_ve_reels_taslagi_korunur(self):
        self._haber_ekle(5964, kategori="REELS", detay_metni=json.dumps({"format_turu": "reels"}))
        with patch("src.make_image.haber_dailybrief_slayti_ciz", side_effect=lambda h, cikti_yolu=None, **k: _gecici_dosya(Path(cikti_yolu).parent, Path(cikti_yolu).name, (1080, 1920))), \
             patch("src.telegram.album.slaytlari_gonder"), \
             patch("src.telegram.istemci.mesaj_gonder") as tg_msg:
            foto._adaylari_sun(db.haber_getir(5964), "5964")
        rm = tg_msg.call_args.kwargs.get("reply_markup")
        self.assertIsInstance(rm, dict)
        self.assertIn("inline_keyboard", rm)

        # foto ve taslak.metin tur='reels' iken yeni rastgele Reels üretmemeli
        istek_f = hedef.istek_olustur("reels", "5964", "foto_stok")
        with patch("src.telegram.akislar.onay.haber_onayina_sun") as sun, \
             patch("src.telegram.akislar.reels.reels_hazirla_ve_sun") as yeni_reels:
            foto.foto(istek_f)
            sun.assert_called_once_with(5964)
            yeni_reels.assert_not_called()

        istek_m = hedef.istek_olustur("reels", "5964", "metin_ozetle")
        with patch("src.generate_text.haber_metinleri_uret"), \
             patch("src.telegram.akislar.onay.haber_onayina_sun") as sun, \
             patch("src.telegram.akislar.reels.reels_hazirla_ve_sun") as yeni_reels:
            taslak.metin(istek_m)
            sun.assert_called_once_with(5964)
            yeni_reels.assert_not_called()

    def test_hazirla_format_degistir_dailybrief_ve_reels(self):
        for fmt in ("dailybrief", "reels"):
            with patch.object(sys, "argv", ["hazirla.py", "--format-degistir", "5961", "--format", fmt]), \
                 patch("src.telegram.akislar.otorite.format_degistir_ve_sun") as fdeg, \
                 patch("src.telegram.akislar.reels.reels_hazirla_ve_sun") as yeni_reels:
                hazirla.main()
            fdeg.assert_called_once_with(haber_id=5961, hedef_format=fmt)
            yeni_reels.assert_not_called()

    def test_incele_ve_kurtar_haber_icin_reels_secer_tiktok_kapali(self):
        self._haber_ekle(5965)
        _, butonlar = kartlar.icerik_incele_karti(5965)
        cb = butonlar["inline_keyboard"][0][0]["callback_data"]
        self.assertEqual(cb, "onayla:haber:reels,story,th,fb,yt,li:5965")

        b = YayinBaglami(istek=hedef.istek_olustur("haber", "5965", "kurtar"), haber=db.haber_getir(5965), detay={"format_turu": "dailybrief"})
        hedef.bayraklari_belirle(b)
        self.assertTrue(b.paylas_reels)
        self.assertFalse(b.paylas_ig)
        self.assertNotIn("tiktok", b.hedefler)

    def test_slayt_islem_id_manset_ve_onay_kaydi_korur(self):
        s1 = _gecici_dosya(self.tmp, "sl1.jpg", (1080, 1920))
        s2 = _gecici_dosya(self.tmp, "sl2.jpg", (1080, 1920))
        self._haber_ekle(5966, slayt_yollari=json.dumps([str(s1), str(s2)]))
        with patch.object(sys, "argv", ["slayt_islem.py", "--eylem", "slayt_carpici", "--sira", "1", "--id", "5966"]), \
             patch.object(slayt_islem, "slayt_carpici_yap", return_value="Yepyeni Çarpıcı Başlık"), \
             patch("src.yeni_formatlar.slaytlari_uret", return_value=[s1, s2]), \
             patch("src.upload_image.coklu_gorsel_yukle", return_value=["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg"]), \
             patch("src.telegram.album.medya_grubu_gonder"), \
             patch("src.telegram.istemci._bot_bilgileri", return_value=("tok", "-100123")), \
             patch("src.telegram.istemci.mesaj_gonder", return_value={"message_id": 777}) as tg_msg, \
             patch("src.db_senkron.hemen_kaydet"):
            slayt_islem.main()

        self.assertEqual(db.haber_getir(5966)["manset"], "Yepyeni Çarpıcı Başlık")
        self.assertIn("#5966", tg_msg.call_args.args[0])
        with db._baglanti_al() as conn:
            row = conn.execute("SELECT telegram_mesaj_id, tur FROM onay_istekleri WHERE referans_id = '5966'").fetchone()
        self.assertEqual((row["telegram_mesaj_id"], row["tur"]), (777, "haber"))

    def test_istemci_ham_liste_reply_markup_sarilir(self):
        with patch("src.telegram.istemci._istek", return_value={"message_id": 1}) as ist:
            telegram_bot.mesaj_gonder("deneme", butonlar=[[{"text": "Tamam", "callback_data": "noop"}]])
        self.assertEqual(ist.call_args.kwargs["reply_markup"], {"inline_keyboard": [[{"text": "Tamam", "callback_data": "noop"}]]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
