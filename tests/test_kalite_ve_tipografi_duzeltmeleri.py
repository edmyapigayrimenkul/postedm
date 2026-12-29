"""
tests/test_kalite_ve_tipografi_duzeltmeleri.py — Haber seçimi, mahkeme ilanı elemesi,
tipografik satır/kelime kesimi, boş CDN URL koruması ve kelime sınırı etiket testleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw

from src import (
    config,
    fetch_news,
    generate_text,
    haber_puanlama,
    haber_tasarim,
    instagram,
    otomatik_onay,
    secim,
    yeni_formatlar,
)
from src.cizim import bilesenler, fontlar, sabitler, tipografi
from src.yayin import baglam as yayin_baglam, icerik as yayin_icerik, ilerleme as yayin_ilerleme, sonuc as yayin_sonuc
from src.yayin.kanallar import ig as kanal_ig


class TestK0MukerrerDuzeltmesi(unittest.TestCase):
    def test_instagram_gecmisi_timestamp_ve_kisa_manset_filtreler(self):
        simdi = datetime.now(timezone.utc)
        taze_ts = (simdi - timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        eski_ts = (simdi - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        sahte_cevap = MagicMock(
            status_code=200,
            json=lambda: {
                "data": [
                    {
                        "timestamp": taze_ts,
                        "caption": (
                            "🔴 TCMB politika faizini sabit bıraktı. Karar metninde konut piyasası ve satışları hakkında "
                            "ayrıntılı değerlendirmeler yer aldı ve bankacılık sektörü buna tepki verdi.\n\n"
                            "İkinci paragraf 2026 yılı konut fiyatlarında yeni beklentiler ve kira artışları.\n#Ekonomi"
                        ),
                    },
                    {
                        "timestamp": eski_ts,
                        "caption": "🔴 Beş gün önceki konut fiyatlarında reel düşüş ve satışları değerlendirmesi.",
                    },
                ]
            },
        )
        with patch("src.instagram._hesap_bilgileri", return_value=("123", "tok")), \
             patch("src.instagram.requests.get", return_value=sahte_cevap):
            sonuc_dict = instagram.son_yayinlanan_basliklar({"secim": {"gecmis_konu_gun": 2}})
            sonuc_saat = instagram.son_yayinlanan_basliklar(adet=25, max_yas_saat=48)

        self.assertEqual(sonuc_dict, ["TCMB politika faizini sabit bıraktı."])
        self.assertEqual(sonuc_saat, ["TCMB politika faizini sabit bıraktı."])

    def test_ortak_kelime_ayni_kokten_cift_saymaz(self):
        ortak = secim.ortak_kelime({"satışları", "satışlarda"}, {"satışa"})
        self.assertEqual(len(ortak), 1)

    def test_katman0_farkli_emlak_haberlerini_gecirir_ayni_haberi_reddeder(self):
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE haberler (id INTEGER PRIMARY KEY, manset TEXT, durum TEXT, eklenme_tarihi TEXT)")
        con.execute(
            "INSERT INTO haberler VALUES (1, 'TCMB kasım ayı konut fiyat endeksi açıklandı: Reel bazda %8,1 düşüş', "
            "'yayinlandi', datetime('now'))"
        )
        con.execute(
            "INSERT INTO haberler VALUES (2, 'TCMB bankalara TL mevduat hedefinde 100 baz puan indirim yaptı', "
            "'yayinlandi', datetime('now'))"
        )

        with patch("src.secim._instagram_gecmisi", return_value=[]):
            # Farklı kurumsal emlak haberi (TÜİK Konut Satışları vs TCMB Konut Fiyat Endeksi) geçmeli
            ok_tuik, n_tuik = otomatik_onay.katman0_mukerrer_denetimi(
                con,
                {"id": 10, "orijinal_baslik": "TÜİK Kasım konut satışları %11,4 geriledi: Satışlarda yıl sonu yavaşlaması"},
                config.AYARLAR,
            )
            # Birebir aynı haberin ikinci kaynaktan kopyası reddedilmeli
            ok_kopya, n_kopya = otomatik_onay.katman0_mukerrer_denetimi(
                con,
                {"id": 11, "orijinal_baslik": "TCMB konut fiyat endeksini açıkladı: Konut fiyatlarında reel düşüş"},
                config.AYARLAR,
            )
        con.close()
        self.assertTrue(ok_tuik, n_tuik)
        self.assertFalse(ok_kopya, n_kopya)


class TestMahkemeIlaniElemesi(unittest.TestCase):
    def test_resmi_mahkeme_ve_icra_ilanlari_elenir_emsal_karar_gecer(self):
        for baslik, ozet in (
            ("T.C. SERİK 3. ASLİYE HUKUK MAHKEMESİNDEN", "Antalya Serik 243 ada 2 parsel tescil davasında 3 ay süre"),
            ("T.C. İstanbul Anadolu 15. ASLİYE HUKUK MAHKEMESİNDEN", "Esas No : 2026/123 İlanen tebligat yerine geçerlidir"),
            ("İstanbul 4. İcra Müdürlüğünden taşınmaz satış ilanı", "Parsel ihalesi duyurusu"),
        ):
            self.assertIsNotNone(fetch_news.baslik_elenmeli(baslik), baslik)
            d = haber_puanlama.degerlendir(baslik, ozet)
            self.assertFalse(d.gecti, f"Elenecek ilan geçti: {baslik} -> {d.ozet()}")

        d_emsal = haber_puanlama.degerlendir(
            "Yargıtay'dan milyonlarca kiracıyı ilgilendiren tahliye taahhütnamesi kararı",
            "Yargıtay 3. Hukuk Dairesi yeni emsal kararında kira sözleşmesi tarihine dikkat çekti.",
        )
        self.assertTrue(d_emsal.gecti, d_emsal.red_sebebi)


class TestTipografiVeSatirBolme(unittest.TestCase):
    def setUp(self):
        self.img = Image.new("RGB", (1080, 1350))
        self.draw = ImageDraw.Draw(self.img)

    def test_dailybrief_baslik_kelimeyi_ortadan_kesmez(self):
        alan_w = 1080 - 2 * 64
        manset = "Ümraniye-Ataşehir-Göztepe metrosu yılbaşına kadar ücretsiz olacak"
        font, satirlar, _ = haber_tasarim._basligi_yerlestir(manset, self.draw, alan_w, 520)
        # Bütün kelimeler korunmalı ("Gözt / epe" olmamalı)
        birlesik = " ".join(satirlar)
        self.assertIn("Ümraniye-Ataşehir-Göztepe", birlesik)
        for s in satirlar:
            self.assertLessEqual(self.draw.textlength(s, font=font), alan_w)

    def test_cok_uzun_tireli_kelime_tire_sonrasindan_bolunur(self):
        alan_w = 520
        manset = "İstanbul-Ümraniye-Ataşehir-Göztepe-Kadıköy hattında yeni dönem"
        font, satirlar, _ = haber_tasarim._basligi_yerlestir(manset, self.draw, alan_w, 520)
        # Hiçbir satır kelimenin harf ortasında bitmemeli (tire sınırlarından bölünebilir)
        izinli_parcalar = {alt for kelime in manset.split() for alt in kelime.split("-") if alt}
        for s in satirlar:
            self.assertTrue(
                all(alt in izinli_parcalar for k in s.split() for alt in k.rstrip("-").split("-") if alt),
                f"Kelime ortasından bölünme: {satirlar}",
            )
            self.assertLessEqual(self.draw.textlength(s, font=font), alan_w)

    def test_cizim_kelimeyi_bol_ve_dinamik_font_boyutu(self):
        f_uzun = fontlar._font_yukle(sabitler.FONT_SANS_BOLD, 48)
        parcalar = tipografi._kelimeyi_bol("Ümraniye-Ataşehir-Göztepe", f_uzun, 520, self.draw)
        self.assertGreater(len(parcalar), 1)
        self.assertTrue(parcalar[0].endswith("-"), parcalar)

        alan = self.draw.textbbox((0, 0), "Sorumluluklarından", font=fontlar._font_yukle(sabitler.FONT_SANS_MEDIUM, 40))[2] + 6
        f_son, satirlar = fontlar._sigdir_font("Sorumluluklarından", sabitler.FONT_SANS_MEDIUM, 60, 20, alan, 3, self.draw)
        self.assertEqual(satirlar, ["Sorumluluklarından"])
        self.assertLessEqual(f_son.size, 40)

    def test_rozet_kelime_sinirinda_kirpar(self):
        bw = bilesenler._rozet_ciz(self.draw, 64, 60, "GAYRİMENKUL MEVZUATI VE TAPU HUKUKU UYGULAMALARI", max_w=340)
        self.assertLessEqual(bw, 340)

    def test_yeni_formatlar_dort_satirlik_maddeyi_sigdirir(self):
        with tempfile.TemporaryDirectory() as tmp:
            yol = Path(tmp) / "test_uygulama.jpg"
            uzun_madde = (
                "Kat malikleri kurulu kararı olmadan ortak bahçe veya çatı terasında kalıcı değişiklik yapılması "
                "halinde diğer malikler sulh hukuk mahkemesinden eski hale getirme talep edebilir."
            )
            cikti = yeni_formatlar.uret_sozluk_detay(
                cikti_yolu=yol,
                terim="Ortak Alan Müdahalesi",
                kategori="Mülkiyet",
                maddeler=[
                    {"no": "1", "baslik": "OYBİRLİĞİ ŞARTI:", "aciklama": uzun_madde},
                    {"no": "2", "baslik": "TAHLİYE SÜRESİ:", "aciklama": "İhtar sonrası makul süre tanınır."},
                ],
                uygulama_notu="Kat Mülkiyeti Kanunu md. 19 uyarınca uygulama örneği.",
            )
            self.assertTrue(Path(cikti).exists())


class TestBosCdnVeEtiketKorumasi(unittest.TestCase):
    def test_ig_bos_public_url_ile_cokmez(self):
        istek = yayin_baglam.Istek(tur="haber", ref_id="4305", hedef="ig", hedefler={"ig"})
        b = yayin_baglam.YayinBaglami(istek=istek, baslik="Test", caption="Test", slayt_yollari=["/yok.jpg"], public_urller=[], tek_sayfa=True)
        il = yayin_ilerleme.Ilerleme(["instagram"], mesaj_id=None, baslik="Test")
        sonuc = kanal_ig.yayinla(b, il)
        self.assertEqual(sonuc.etiket, "❌ Hata")
        self.assertEqual(sonuc.satirlar[0].durum, yayin_sonuc.HATA)
        self.assertIn("CDN", sonuc.satirlar[0].metin)

    def test_gorselleri_hazirla_yerel_dosya_yoksa_detaydan_cizer(self):
        with tempfile.TemporaryDirectory() as tmp:
            sahte_jpg = Path(tmp) / "slayt_1.jpg"
            sahte_jpg.write_bytes(b"jpg")
            istek = yayin_baglam.Istek(tur="haber", ref_id="4305", hedef="ig", hedefler={"ig"})
            b = yayin_baglam.YayinBaglami(
                istek=istek,
                haber={"id": 4305, "detay_metni": json.dumps({"format_turu": "net_cevap"})},
                detay={"format_turu": "net_cevap"},
                slayt_yollari=["/olmayan/runner/yolu.jpg"],
                public_urller=[],
            )
            with patch.object(yayin_icerik, "slaytlari_detaydan_ciz", return_value=[str(sahte_jpg)]) as p_ciz, \
                 patch("src.upload_image.coklu_gorsel_yukle", return_value=["https://cdn.example/1.jpg"]) as p_yukle:
                yayin_icerik.gorselleri_hazirla(b)
            p_ciz.assert_called_once()
            p_yukle.assert_called_once_with([str(sahte_jpg)])
            self.assertEqual(b.public_urller, ["https://cdn.example/1.jpg"])

    def test_varsa_kelimesi_arsa_etiketine_eslesmez(self):
        etiketler = generate_text.konu_etiketleri("Kiracı açısından ÖNEMLİ SEBEP varsa kira sözleşmesi feshedilir", azami=3)
        self.assertNotIn("#ArsaYatırımı", etiketler)
        self.assertIn("#KiraSözleşmesi", etiketler)

        cagri = generate_text._kapanis_cagrisi("önemli sebep varsa feshedilir", "S2")
        self.assertNotIn("Arsaya", cagri)

        arsa_etiketler = generate_text.konu_etiketleri("Silivri'de imarlı arsada yapılaşma şartı", azami=3)
        self.assertIn("#ArsaYatırımı", arsa_etiketler)


if __name__ == "__main__":
    unittest.main()
