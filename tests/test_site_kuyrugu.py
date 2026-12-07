"""Site ilan kuyruğunun dış platformlara çıkmadan çalışan sözleşme testleri."""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

KOK = Path(__file__).resolve().parent.parent
BETIK_YOLU = KOK / "scripts" / "site_kuyrugunu_isle.py"
OZELLIK = importlib.util.spec_from_file_location("site_kuyrugunu_isle", BETIK_YOLU)
assert OZELLIK and OZELLIK.loader
site_kuyrugu = importlib.util.module_from_spec(OZELLIK)
OZELLIK.loader.exec_module(site_kuyrugu)

YAYIN_BETIK_YOLU = KOK / "scripts" / "yayinla.py"
YAYIN_OZELLIGI = importlib.util.spec_from_file_location("yayinla", YAYIN_BETIK_YOLU)
assert YAYIN_OZELLIGI and YAYIN_OZELLIGI.loader
yayinla = importlib.util.module_from_spec(YAYIN_OZELLIGI)
YAYIN_OZELLIGI.loader.exec_module(yayinla)

from PIL import Image
from src import db
from src.yayin import onayli_ilan


class TestSiteKuyrugu(unittest.TestCase):
    def test_anahtar_olmadan_api_acilmaz(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "OIDC"):
                site_kuyrugu._ayarlar()

    def test_json_olmayan_yanit_bos_kuyruk_sayilmaz(self) -> None:
        """HTML ya da boş gövde "kuyruk boş" değil, bir arızadır — sessizce yutulmamalı."""
        for govde in ("<!DOCTYPE html><title>EDM</title>", ""):
            cevap = Mock(status_code=200, text=govde, headers={"content-type": "text/html"})
            cevap.raise_for_status = Mock()
            cevap.json.side_effect = ValueError("json değil")
            with patch.object(site_kuyrugu.requests, "get", return_value=cevap), \
                 patch.dict(site_kuyrugu.os.environ, {"POSTEDM_API_ANAHTARI": "a"}):
                with self.assertRaises(RuntimeError):
                    site_kuyrugu.siradaki_isi_al()

    def test_bos_kuyruk_204_ile_sessizce_biter(self) -> None:
        cevap = Mock(status_code=204)
        with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test-anahtari"}, clear=True):
            with patch.object(site_kuyrugu.requests, "get", return_value=cevap) as istek:
                self.assertIsNone(site_kuyrugu.siradaki_isi_al())
        self.assertEqual(istek.call_args.kwargs["headers"]["X-Postedm-Anahtari"], "test-anahtari")

    def test_github_actions_oidc_jetonu_kisa_omurlu_kimlik_olarak_kullanilir(self) -> None:
        oidc = Mock()
        oidc.json.return_value = {"value": "github-oidc-jetonu"}
        site_kuyrugu._OIDC_JETONU = None
        with patch.dict(os.environ, {
            "ACTIONS_ID_TOKEN_REQUEST_URL": "https://token.actions.example/id",
            "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "runner-istek-jetonu",
        }, clear=True):
            with patch.object(site_kuyrugu.requests, "get", return_value=oidc) as istek:
                _, basliklar = site_kuyrugu._ayarlar()
        self.assertEqual(basliklar, {"Authorization": "Bearer github-oidc-jetonu"})
        self.assertEqual(istek.call_args.kwargs["params"]["audience"], "edm-postedm-site")

    def _paket(self, *, mod="deneme", platformlar=("ig",), bicim="gonderi"):
        return {"surum": 2, "mod": mod, "kuyrukId": 42, "islemJetonu": "test-islem-jetonu",
                "ilanId": "elle-test", "bicim": bicim, "platformlar": list(platformlar),
                "gorselAdresi": "https://edmyapigayrimenkul.com/api/postedm/kuyruk?dosya=test",
                "metin": "EDM: satılık daire\n#Silivri" if bicim != "hikaye" else ""}

    def test_deneme_kuyrugu_gorseli_bayt_bayt_dogrular_ve_platforma_cikmaz(self):
        gorsel = io.BytesIO()
        Image.new("RGB", (1080, 1350)).save(gorsel, format="JPEG")
        baytlar = gorsel.getvalue()
        paket = self._paket()
        paket["gorselOzeti"] = hashlib.sha256(baytlar).hexdigest()
        cevap = Mock(status_code=200, headers={"Content-Type": "image/jpeg"})
        cevap.iter_content.return_value = [baytlar]
        from unittest.mock import MagicMock
        govde = MagicMock()
        govde.__enter__.return_value = cevap
        with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test"}, clear=True), \
                patch.object(site_kuyrugu.requests, "get", return_value=govde), \
                patch.object(site_kuyrugu, "sonucu_yaz") as sonuc, \
                patch.object(onayli_ilan, "gonder") as gonder:
            self.assertTrue(site_kuyrugu.isi_isle(paket, "deneme"))
            gonder.assert_not_called()
            self.assertEqual(sonuc.call_args.args[:2], (paket, "kuru"))
            self.assertFalse(json.loads(sonuc.call_args.kwargs["sonuc"])["disPlatformCagrisi"])
            paket["gorselOzeti"] = "0" * 64
            self.assertFalse(site_kuyrugu.isi_isle(paket, "deneme"))
            self.assertEqual(sonuc.call_args.args[:2], (paket, "hata"))
            gonder.assert_not_called()

    def test_onayli_icerik_aynen_iletilir_ve_bir_kanal_hatasi_yeniden_gonderilmez(self):
        paket = self._paket(mod="onayli", platformlar=("ig", "facebook"))
        with patch.object(site_kuyrugu, "gorseli_dogrula",return_value=123), \
                patch.object(site_kuyrugu, "sonucu_yaz") as sonuc, \
                patch.object(onayli_ilan, "gonder", side_effect=[OSError("ağ"), "fb-42"]) as gonder:
            self.assertFalse(site_kuyrugu.isi_isle(paket, "onayli"))
        self.assertEqual([args.args for args in gonder.call_args_list], [
            ("ig", paket["gorselAdresi"], paket["metin"]), ("facebook", paket["gorselAdresi"], paket["metin"]),
        ])
        self.assertEqual(sonuc.call_args.args[1], "hata")
        kanallar = json.loads(sonuc.call_args.args[2])
        self.assertFalse(kanallar[0].get("yenidenDenenebilir", False))
        self.assertEqual(kanallar[1], {"kanal": "facebook", "kimlik": "fb-42"})

    def test_yayin_isteginden_onceki_hata_yalniz_ilgili_kanali_yeniden_denemeye_acar(self):
        paket = self._paket(mod="onayli", platformlar=("ig", "facebook"))
        with patch.object(site_kuyrugu, "gorseli_dogrula", return_value=123), \
                patch.object(site_kuyrugu, "sonucu_yaz") as sonuc, \
                patch.object(onayli_ilan.instagram, "_hesap_bilgileri", return_value=("", "")), \
                patch.object(onayli_ilan.facebook, "_page_bilgileri", return_value=("test", "123")), \
                patch.object(onayli_ilan.config, "env_al", return_value=""), \
                patch.object(onayli_ilan, "_yaz", return_value={"post_id": "fb-42"}) as yaz:
            self.assertFalse(site_kuyrugu.isi_isle(paket, "onayli"))
        yaz.assert_called_once()
        self.assertEqual(json.loads(sonuc.call_args.args[2]), [
            {"kanal": "ig", "hata": "hesap", "yenidenDenenebilir": True},
            {"kanal": "facebook", "kimlik": "fb-42"},
        ])

    def test_hazirlik_kapisi_ve_is_grubu(self):
        paket = self._paket()
        with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test"}, clear=True), \
                patch.object(site_kuyrugu.requests, "options", return_value=Mock(status_code=401)), \
                patch.object(site_kuyrugu, "siradaki_isi_al") as sahiplen:
            with self.assertRaisesRegex(RuntimeError, "doğrulanamadı"):
                site_kuyrugu.main(kuru_calisma=True)
            sahiplen.assert_not_called()
        with patch.dict(os.environ, {"EDM_SITE_API_ANAHTARI": "test"}, clear=True), \
                patch.object(site_kuyrugu.requests, "options", return_value=Mock(status_code=204, headers={"X-EDM-Yayin-Sozlesmesi": "2"})), \
                patch.object(site_kuyrugu, "siradaki_isi_al", side_effect=[paket, paket, None]) as sahiplen, \
                patch.object(site_kuyrugu, "isi_isle", return_value=True) as isle:
            self.assertEqual(site_kuyrugu.main(kuru_calisma=True), 0)
            self.assertEqual([c.args for c in sahiplen.call_args_list], [("deneme",)] * 3)
            self.assertEqual(isle.call_count, 2)

    def test_video_bicimi_dik_gorsel_yerine_yayinlanmaz(self):
        with patch.object(site_kuyrugu, "gorseli_dogrula") as dogrula, \
                patch.object(site_kuyrugu, "sonucu_yaz") as sonuc:
            self.assertFalse(site_kuyrugu.isi_isle(self._paket(platformlar=("youtube",)), "deneme"))
            dogrula.assert_not_called()
            self.assertEqual(sonuc.call_args.args[1], "hata")

    def test_carousel_onizleme_sirasini_tum_kanallara_aynen_iletir(self):
        paket=self._paket(mod="onayli",platformlar=("ig","threads","facebook"),bicim="carousel")
        paket["dosyalar"]=[
            {"gorselAdresi":f"{paket['gorselAdresi']}-{i}","gorselOzeti":str(i),"tur":"image/jpeg"}
            for i in range(10)
        ]
        with patch.object(site_kuyrugu,"gorseli_dogrula",return_value=1024) as dogrula, \
                patch.object(site_kuyrugu,"sonucu_yaz") as sonuc, \
                patch.object(onayli_ilan,"gonder",return_value="yayinda") as gonder:
            self.assertTrue(site_kuyrugu.isi_isle(paket,"onayli"))
        self.assertEqual(dogrula.call_count,10)
        self.assertEqual(sonuc.call_args.args[1],"yayinlandi")
        self.assertTrue(all(c.args[1]==[d["gorselAdresi"] for d in paket["dosyalar"]] for c in gonder.call_args_list))

    def test_instagram_carousel_eksi_bir_fotografla_yayinlanmaz(self):
        with patch.object(onayli_ilan.instagram,"_hesap_bilgileri",return_value=("test","test")), \
                patch.object(onayli_ilan,"_yaz",side_effect=[{"id":"1"},{}]) as yaz:
            with self.assertRaisesRegex(onayli_ilan.KanalHazirlikHatasi,"kimliği"):
                onayli_ilan.gonder("ig",["a","b"],"EDM")
        self.assertEqual(yaz.call_count,2)
        self.assertTrue(all(a.args[0].endswith("/media") for a in yaz.call_args_list))

    def test_instagram_reels_onayli_mp4_adresini_dogrudan_yayinlar(self):
        with patch.object(onayli_ilan.instagram,"_hesap_bilgileri",return_value=("test","test")), \
                patch.object(onayli_ilan.instagram,"_konteyner_durumu_bekle",return_value=True), \
                patch.object(onayli_ilan,"_yaz",side_effect=[{"id":"hazir"},{"id":"yayinda"}]) as yaz:
            self.assertEqual(onayli_ilan.gonder("ig_reels","https://example.invalid/onay.mp4","EDM"),"yayinda")
        self.assertEqual(yaz.call_args_list[0].args[2]["media_type"],"REELS")
        self.assertEqual(yaz.call_args_list[0].args[2]["video_url"],"https://example.invalid/onay.mp4")
        self.assertEqual(yaz.call_args_list[0].args[2]["caption"],"EDM")
        self.assertTrue(yaz.call_args_list[1].args[0].endswith("/media_publish"))

    def test_facebook_gonderiminde_onayli_metin_korunur_ve_ag_hatasi_tekrar_edilmez(self):
        paket = self._paket()
        with patch.object(onayli_ilan.facebook, "_page_bilgileri", return_value=("test", "123")), \
                patch.object(onayli_ilan.config, "env_al", return_value=""), \
                patch.object(onayli_ilan.requests, "post", side_effect=TimeoutError) as post:
            with self.assertRaises(TimeoutError):
                onayli_ilan.gonder("facebook", paket["gorselAdresi"], paket["metin"])
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["data"]["caption"], paket["metin"])

    def test_null_fiyat_ve_m2_sqlite_kaydini_bozmaz(self) -> None:
        eski_yol = db.DB_YOLU
        with tempfile.TemporaryDirectory() as gecici:
            try:
                db.DB_YOLU = Path(gecici) / "kuyruk.db"
                db.tablolari_olustur()
                db.ilan_kaydet_veya_guncelle({
                    "id": "elle-null",
                    "baslik": "Fiyatı görüşmede",
                    "fiyat": None,
                    "m2": None,
                    "ozellikler": {},
                    "gorseller": [],
                })
                kayit = db.ilan_getir("elle-null")
                self.assertIsNotNone(kayit)
                self.assertEqual(kayit["fiyat"], 0)
                self.assertEqual(kayit["m2"], 0)
            finally:
                db.DB_YOLU = eski_yol

    def test_bir_platform_patlayinca_diger_platform_yine_islenir(self) -> None:
        with tempfile.TemporaryDirectory() as gecici:
            yollar = []
            for ad in ("kapak.jpg", "detay.jpg", "kapanis.jpg"):
                yol = Path(gecici) / ad
                yol.write_bytes(b"test")
                yollar.append(yol)
            ilan = {"id": "elle-kismi", "baslik": "Kısmi yayın testi", "kaynak_url": "https://example.com/ilan"}
            dummy_video = Path(gecici) / "video.mp4"
            dummy_video.write_bytes(b"dummy video")
            with (
                patch.object(yayinla.sys, "argv", ["yayinla.py", "--tur", "ilan", "--id", "elle-kismi", "--hedef", "ig,facebook", "--yeniden-ciz"]),
                patch.object(yayinla.db, "ilan_getir", return_value=ilan),
                patch("src.make_image.ilan_kapak_slayti_ciz", return_value=yollar[0]),
                patch("src.make_image.ilan_detay_slayti_ciz", return_value=yollar[1]),
                patch("src.make_image.ilan_kapanis_slayti_ciz", return_value=yollar[2]),
                patch.object(yayinla.upload_image, "coklu_gorsel_yukle", return_value=["https://cdn.example.com/1.jpg", "https://cdn.example.com/2.jpg", "https://cdn.example.com/3.jpg"]),
                patch.object(yayinla.instagram, "carousel_yayinla", side_effect=RuntimeError("Instagram kapalı")),
                patch.object(yayinla.instagram, "tekil_gorsel_yayinla", side_effect=RuntimeError("Instagram kapalı")),
                patch.object(yayinla.video, "slaytlardan_reels_uret", return_value=dummy_video),
                patch.object(yayinla.ses, "sesli_video_hazirla", return_value=dummy_video),
                patch("src.facebook.paylas", return_value="fb-123") as facebook_paylas,
                patch.object(yayinla.facebook, "paylas", facebook_paylas),
                patch("src.telegram.istemci.mesaj_gonder"),
                patch("src.telegram.istemci._istek"),  # canlı durum/sonuç mesajları da istemciden geçer: ağ kapısı kapalı
                patch.object(yayinla.db, "ilan_paylasildi_isaretle") as isaretle,
            ):
                with self.assertRaisesRegex(RuntimeError, "Bir veya daha fazla"):
                    yayinla.main()
            facebook_paylas.assert_called_once()
            isaretle.assert_called_once_with("elle-kismi")


if __name__ == "__main__":
    unittest.main()
