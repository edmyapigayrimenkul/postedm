"""
tests/test_kapak_maddeler_ve_erisim.py — Instabot 37a06137, 2f4cb313 ve 2cd7e0a7 uyarlama testleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import json
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from src import filtre, generate_text, haber_tasarim as ht, secim, ses


def _ornek_foto(boyut=(1600, 900), zemin=(55, 90, 125)) -> Image.Image:
    im = Image.new("RGB", boyut, zemin)
    d = ImageDraw.Draw(im)
    for x in range(0, boyut[0], 120):
        d.rectangle([x, int(boyut[1] * 0.35), x + 80, boyut[1]], fill=(90, 115, 145))
    d.rectangle([int(boyut[0] * 0.25), int(boyut[1] * 0.22), int(boyut[0] * 0.72), int(boyut[1] * 0.55)], fill=(210, 195, 175))
    return im


class TestKapakMaddelerVeErisim(unittest.TestCase):
    def test_kapak_maddeler_coz_ve_tekrar_filtresi(self):
        self.assertIsNone(filtre.kapak_maddeler_coz(None))
        self.assertIsNone(filtre.kapak_maddeler_coz("bozuk json"))
        self.assertIsNone(filtre.kapak_maddeler_coz({"giris": "Başlık", "maddeler": ["tek madde var"], "sonuc": ""}))

        ham = json.dumps({
            "giris": "Metrekare başına tutarlar:",
            "maddeler": [
                "- Kaloriferli konutlar: **26,81 TL**",
                "• Kerpiç/ahşap konutlar: **16,20 TL**",
                "* Yakıt bedeli ayrıca **tahsil edilecek**",
                "– Başvurular **e-Devlet** üzerinden",
                "Beşinci madde kırpılmalı",
            ],
            "sonuc": "100 m² lojman aylık kirası **2.681 TL** oluyor.",
        }, ensure_ascii=False)
        coz = filtre.kapak_maddeler_coz(ham)
        self.assertIsNotNone(coz)
        self.assertEqual(len(coz["maddeler"]), 4)
        self.assertTrue(coz["maddeler"][0].startswith("Kaloriferli konutlar:"))
        self.assertIn("26,81 ₺", coz["maddeler"][0])
        self.assertIn("2.681 ₺", coz["sonuc"])

        kapak_kok = filtre.kok_kumesi(" ".join([coz["giris"], *coz["maddeler"], coz["sonuc"]]))
        self.assertTrue(filtre.kapakla_tekrar_mi(
            "Kaloriferli konutlar için metrekare başına 26,81 ₺ ve yakıt bedeli ayrıca tahsil edilecek.",
            kapak_kok,
        ))
        self.assertFalse(filtre.kapakla_tekrar_mi(
            "Önceki yıl aynı dönemde enflasyon farkı yüzde yirmi beş oranında yansıtılmış ve yönetmelik değişmişti.",
            kapak_kok,
        ))

    def test_adaptif_b_ve_a_duzeni_ve_klasik_kanca(self):
        km = {
            "giris": "Yeni düzenleme kapsamında:",
            "maddeler": [
                "Kaloriferli konutlarda **26,81 ₺/m²** uygulanacak",
                "Kalorifersiz konutlarda **20,97 ₺/m²** belirlendi",
                "Yakıt bedeli kiracıdan ayrıca **tahsil edilecek**",
            ],
            "sonuc": "100 m² kaloriferli bir lojmanın kirası **2.681 ₺** oldu.",
        }
        # B düzeni: 16:9 HD foto
        arka_b = ht.fotograftan_arkaplan(_ornek_foto((1600, 900)), 1080, 1920, derin_kapak=True)
        self.assertTrue(arka_b.info.get("derin_b_uygun"))
        self.assertEqual(arka_b.info.get("foto_alt_px"), 1540)

        haber_b = {
            "id": 901,
            "manset": "2027 kamu lojman kiraları belli oldu",
            "spot": "Yeni tarife 15 Ocak'ta başlıyor.",
            "kaynak": "Resmî Gazete",
            "kategori": "EV_SAHIBI_VE_KIRACI",
            "kapak_maddeler": km,
            "kanca": "2.681 ₺ // KİRA",
        }
        with patch("src.hook_motoru.hook_uygula") as m_hook:
            kareler = list(ht.ana_kareleri_ciz(haber_b, foto=_ornek_foto((1600, 900)), kanca=True, tek_sayfa=True))
        self.assertEqual(len(kareler), 1)
        self.assertEqual(kareler[0].size, (1080, 1920))
        m_hook.assert_not_called()  # kapak_maddeler varken kanca basılmaz

        # A düzenine düşme: aşırı geniş/kısa panoramik foto
        arka_a = ht.fotograftan_arkaplan(_ornek_foto((2400, 500)), 1080, 1920, derin_kapak=True)
        self.assertFalse(arka_a.info.get("derin_b_uygun"))
        kare_a = ht.yaziyi_bas(arka_a, haber_b["manset"], "Resmî Gazete", ht.AYARLAR, haber=haber_b, tek_sayfa=True)
        self.assertEqual(kare_a.size, (1080, 1920))

        # Klasik mod: kapak_maddeler yok -> hook_uygula hâlâ çağrılır
        haber_k = {
            "id": 902,
            "manset": "Konut kredisi oranlarında yeni güncelleme",
            "spot": "Bankalar faiz tablolarını yeniledi.",
            "kaynak": "NTV",
            "kategori": "YATIRIM_VE_PIYASA",
            "kanca": "YENİ ORAN",
        }
        with patch("src.hook_motoru.hook_uygula", side_effect=lambda im, *a, **kw: im) as m_hook2:
            kare_k = list(ht.ana_kareleri_ciz(haber_k, foto=_ornek_foto((1600, 900)), kanca=True, tek_sayfa=True))
        self.assertEqual(len(kare_k), 1)
        m_hook2.assert_called_once()

    def test_caption_tekrar_kirpma_ve_gorunur_soru(self):
        km = {
            "giris": "Metrekare başına tutarlar:",
            "maddeler": [
                "Kaloriferli konutlarda **26,81 ₺/m²** uygulanacak",
                "Yakıt bedeli ayrıca **tahsil edilecek**",
            ],
            "sonuc": "100 m² kaloriferli lojman kirası **2.681 ₺** oldu.",
        }
        manset = "2027 kamu lojman kiraları açıklandı"
        soru = "100 m² lojman kirası 2.681 ₺, piyasaya göre adil mi?"
        uzun_ilk_paragraf = (
            "Geçen yıl yapılan düzenlemenin ardından bu yılki kamu konutları genel tebliği "
            "Resmî Gazete'de yayımlanarak tüm kamu kurumlarında uygulanmak üzere yürürlüğe girdi."
        )
        tekrar_paragraf = "Kaloriferli konutlarda 26,81 ₺ ve yakıt bedeli ayrıca tahsil edilecek."
        metin = f"{tekrar_paragraf}\n\n{uzun_ilk_paragraf}"

        bir = generate_text.caption_zenginlestir(
            metin,
            kategori_kodu="EV_SAHIBI_VE_KIRACI",
            platform="instagram",
            manset=manset,
            etkilesim_sorusu=soru,
            kapak_maddeler=km,
        )
        self.assertNotIn(tekrar_paragraf, bir)
        paragraflar = [p.strip() for p in bir.split("\n\n") if p.strip()]
        self.assertEqual(paragraflar[0], manset)
        self.assertEqual(paragraflar[1], soru)
        self.assertLess(len(paragraflar[0]) + len(paragraflar[1]), 140)
        iki = generate_text.caption_zenginlestir(
            bir,
            kategori_kodu="EV_SAHIBI_VE_KIRACI",
            platform="instagram",
            manset=manset,
            etkilesim_sorusu=soru,
            kapak_maddeler=km,
        )
        self.assertEqual(bir, iki)

        # Tüm paragraflar tekrarsa açıklama boş bırakılmaz
        sadece_tekrar = generate_text.caption_zenginlestir(
            tekrar_paragraf,
            kategori_kodu="EV_SAHIBI_VE_KIRACI",
            platform="instagram",
            manset=manset,
            kapak_maddeler=km,
        )
        self.assertIn("Kaloriferli konutlarda", sadece_tekrar)

        # _captionlari_zenginlestir kapak_maddeler'i normalize edip IG/FB'ye geçirir
        veri = {
            "bicim": "B5",
            "format_turu": "dailybrief",
            "kategori_kodu": "EV_SAHIBI_VE_KIRACI",
            "manset": manset,
            "caption_instagram": metin,
            "etkilesim_sorusu": soru,
            "kapak_maddeler": json.dumps(km, ensure_ascii=False),
        }
        generate_text._captionlari_zenginlestir(veri)
        self.assertIsInstance(veri["kapak_maddeler"], dict)
        self.assertNotIn(tekrar_paragraf, veri["caption_instagram"])
        self.assertNotIn(tekrar_paragraf, veri["caption_facebook"])

    def test_seslendirme_yalniz_baslik_ve_sonuc_okur(self):
        veri = {
            "format_turu": "dailybrief",
            "manset": "2027 kamu lojman kiraları belli oldu",
            "spot": "Yedek spot metni.",
            "kapak_maddeler": {
                "giris": "Metrekare başına tutarlar:",
                "maddeler": ["Kaloriferli: **26,81 ₺**", "Kalorifersiz: **20,97 ₺**"],
                "sonuc": "100 metrekare lojman kirası **2.681 ₺** oldu.",
            },
        }
        metin = ses.kapak_seslendirme_metni(veri)
        self.assertIn("2027 kamu lojman kiraları belli oldu", metin)
        self.assertIn("2.681 ₺", metin)
        self.assertNotIn("**", metin)
        self.assertNotIn("26,81", metin)  # maddeler okunmaz
        self.assertNotIn("Yedek spot", metin)
        acilis, devam = ses.kapak_seslendirme_parcalari(veri)
        self.assertTrue(acilis.startswith("2027 kamu lojman"))
        self.assertIn("2.681 ₺", devam)

        # sonuc boşsa spot yedeğine düşer
        veri_y = {**veri, "kapak_maddeler": {"giris": "", "maddeler": ["Madde bir uzun", "Madde iki uzun"], "sonuc": ""}}
        self.assertIn("Yedek spot metni", ses.kapak_seslendirme_metni(veri_y))

    def test_secim_merak_ve_kiyas_sinyalleri(self):
        lojman = {"orijinal_baslik": "2027 kamu lojman kiraları: 100 m² 2.681 ₺", "onem_puani": 8, "kategori": "emlak", "yayin_tarihi": None}
        yikim = {"orijinal_baslik": "Esenyurt'ta yanlış bina yıkıldı, inceleme başlatıldı", "onem_puani": 7, "kategori": "gundem_emlak", "yayin_tarihi": None}
        dolandir = {"orijinal_baslik": "Tapu dolandırıcılığı operasyonu", "onem_puani": 7, "kategori": "emlak", "yayin_tarihi": None}
        rutin = {"orijinal_baslik": "Sektörel çalıştay raporu yayımlandı", "onem_puani": 7, "kategori": "emlak", "yayin_tarihi": None}
        self.assertTrue(secim.cuzdan_soku_var_mi(lojman))
        self.assertTrue(secim.cuzdan_soku_var_mi(yikim))
        self.assertTrue(secim.cuzdan_soku_var_mi(dolandir))
        self.assertGreater(secim.gizli_oncelik(lojman), secim.gizli_oncelik(rutin))
        self.assertGreater(secim.gizli_oncelik(yikim), secim.gizli_oncelik(rutin))


if __name__ == "__main__":
    unittest.main(verbosity=2)
