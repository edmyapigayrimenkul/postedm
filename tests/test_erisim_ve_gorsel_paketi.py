"""
tests/test_erisim_ve_gorsel_paketi.py — 28 Ara 2026 erişim, puanlama, zoompan video,
görünür etkileşim sorusu, akıllı etiket ve görsel çekicilik paketi testleri.
"""

from __future__ import annotations

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from src import (
    config,
    db,
    filtre,
    generate_text,
    haber_oneri,
    haber_puanlama,
    haber_tasarim,
    hook_motoru,
    secim,
    video,
)


class TestSiklikAralikVePrimeTime(unittest.TestCase):
    def test_oto_kota_ve_manuel_limit_ayrimi(self):
        self.assertEqual(int(config.ayar_al("haberler.gunluk_azami_oto", 0)), 3)
        self.assertEqual(int(config.ayar_al("haberler.oto_acil_ek_pay", 0)), 1)
        self.assertEqual(int(config.ayar_al("genel.son_dakika_gunluk_azami", 0)), 18)
        self.assertEqual(int(config.ayar_al("haberler.gunluk_toplam_oneri_azami", 0)), 50)
        self.assertEqual(float(config.ayar_al("haberler.oto_min_aralik_saat", 0)), 2.5)

    def test_prime_time_aksam_2330_penceresi(self):
        # 22:30 TSİ = 19:30 UTC -> 23:00 TSİ artık pencere içinde (kaydırılmamalı)
        simdi_utc = datetime(2026, 12, 28, 19, 30, tzinfo=timezone.utc)
        hedef, kaydirildi = haber_oneri.prime_time_hedef_hesapla(simdi_utc, dakika=30, acil=False)
        self.assertFalse(kaydirildi)
        self.assertEqual(hedef, simdi_utc + timedelta(minutes=30))

        # 23:15 TSİ + 30 dk = 23:45 TSİ -> ertesi gün 16:05 TSİ'ye kaydırılmalı
        gece_utc = datetime(2026, 12, 28, 20, 15, tzinfo=timezone.utc)
        hedef_g, kaydirildi_g = haber_oneri.prime_time_hedef_hesapla(gece_utc, dakika=30, acil=False)
        self.assertTrue(kaydirildi_g)
        self.assertEqual(hedef_g.astimezone(haber_oneri.TR).hour, 16)

    def test_son_oto_yayin_saat_farki_edm_slotlarini_saymaz(self):
        con = sqlite3.connect(":memory:")
        con.execute(
            "CREATE TABLE haberler (id INTEGER PRIMARY KEY, durum TEXT, kaynak TEXT, "
            "yayin_zamani TEXT, yayin_tarihi TEXT, gonderim_zamani TEXT)"
        )
        simdi = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        # 10 dk önce EDM slotu, 4 saat önce gerçek haber
        con.execute(
            "INSERT INTO haberler VALUES (1, 'yayinlandi', 'EDM Konu Bankası // S1-001', ?, NULL, NULL)",
            ((simdi - timedelta(minutes=10)).isoformat(),),
        )
        con.execute(
            "INSERT INTO haberler VALUES (2, 'yayinlandi', 'TRT Haber Ekonomi', ?, NULL, NULL)",
            ((simdi - timedelta(hours=4)).isoformat(),),
        )
        fark = haber_oneri.son_oto_yayin_saat_farki(con, simdi_utc=simdi)
        con.close()
        self.assertAlmostEqual(fark, 4.0, places=2)

    def test_rutin_tavan_doluyken_yalniz_9_plus_gecer(self):
        taze = datetime.now(timezone.utc).isoformat()
        h8 = {
            "id": 9001, "onem_puani": 8, "orijinal_baslik": "TOKİ konut projesi yeni takvim",
            "makale_metni": "Detay " * 60, "yayin_tarihi": taze,
        }
        with patch("src.telegram_bot.oto_yayin_modu_acik_mi", return_value=True), \
             patch("src.telegram_bot.bot_duraklatildi_mi", return_value=(False, "")), \
             patch.object(haber_oneri, "bugunku_haber_oto_sayisi", return_value=3), \
             patch.object(haber_oneri, "_oto_elendi_oku", return_value=set()), \
             patch("src.otomatik_onay.bos_tur_sayaci_oku", return_value=1), \
             patch.object(haber_oneri, "_adayi_oto_sinavdan_gecir") as m_sinav:
            sonuc = haber_oneri._oto_yayin_degerlendir([h8])
        self.assertIsNone(sonuc)
        m_sinav.assert_not_called()


class TestGayrimenkulCipasiVePuanlama(unittest.TestCase):
    def test_konu_disi_ve_kuru_bultenler_dusurulur_emlak_gecer(self):
        dislananlar = [
            ("Ticari taksi işletmeleri için KDV oranı %1,5 olarak belirlendi", "Vergi düzenlemesi"),
            ("Faizsiz evlilik kredisinde yeni tutarlar 300 bin liraya yükseltildi", "Gençlik fonu"),
            ("Makine ve teçhizata yapılan yatırım harcamaları 3,5 trilyon lirayı geçti", "TÜİK raporu"),
            ("Aidsiz kredi kartı sunmayan kuruluşlara 127 milyon lira ceza", "Tüketici kanunu"),
            ("OSB ve endüstri bölgelerinin 2027 elektrik dağıtım tarifeleri netleşti", "EPDK kararı"),
            ("Yargıtay'dan emsal karar: İzinsiz fotoğraf paylaşımı suç sayıldı", "Sosyal medya davası"),
        ]
        for baslik, ozet in dislananlar:
            puan = generate_text._kalibre_onem_puani(baslik, ozet, 9)
            self.assertLessEqual(puan, 5, f"Konu dışı yüksek kaldı ({puan}): {baslik}")

        gecenler = [
            ("81 ilde 5 milyon kişiye 2B tapusu yolu açıldı", "Milli Emlak kadastro çalışması"),
            ("TOKİ bu yıl 199.623 konutu hak sahiplerine teslim etti", "Sosyal konut"),
            ("İzmir'de Yarısı Bizden kampanyası 1 milyon 875 bin ₺ destekle başladı", "Kentsel dönüşüm"),
            ("TCMB politika faizini %45'te sabit bıraktı", "PPK faiz kararı açıklandı"),
        ]
        for baslik, ozet in gecenler:
            puan = generate_text._kalibre_onem_puani(baslik, ozet, 9)
            self.assertEqual(puan, 9, f"Geçerli emlak haberi düşürüldü ({puan}): {baslik}")

    def test_gizli_oncelik_cuzdan_soku_ve_kuru_bulten_ayrimi(self):
        taze = datetime.now(timezone.utc).isoformat()
        iyi = {"onem_puani": 8, "paylasim_puani": 7, "ig_baslik": "81 ilde 2B tapusu başvuruları açıldı", "kategori": "S1", "yayin_tarihi": taze}
        kuru = {"onem_puani": 8, "paylasim_puani": 7, "ig_baslik": "Kurum: Kalkınma Yolu mutabakat zaptı imzalandı", "kategori": "S3", "yayin_tarihi": taze}
        self.assertGreater(secim.gizli_oncelik(iyi), secim.gizli_oncelik(kuru))


class TestVideoZoompan(unittest.TestCase):
    def test_tek_kare_hafif_hareket_uret_gecerli_mp4(self):
        # Düz tek renk kareyi H.264 4 KB'ye sıkıştırır; gerçek fotoğraf dokusuyla test edilir
        from PIL import ImageDraw
        kare = Image.new("RGB", (1080, 1920), (24, 30, 42))
        d = ImageDraw.Draw(kare)
        for i in range(0, 1920, 40):
            d.rectangle([(i % 900, i), (i % 900 + 180, i + 28)], fill=((i * 3) % 255, (i * 7) % 255, (i * 11) % 255))
        with tempfile.TemporaryDirectory() as tmp:
            cikti = Path(tmp) / "zoompan.mp4"
            ok = video._tek_kare_hafif_hareket_uret(kare, cikti, sure_sn=1.2, fps=15, zoom_orani=0.035)
            self.assertTrue(ok)
            self.assertTrue(cikti.exists())
            self.assertGreater(cikti.stat().st_size, 10_000)


class TestCaptionGorunurSoruVeEtiket(unittest.TestCase):
    def test_kisa_soru_ilk_paragrafta_ve_ulusal_etiket_sirasinda(self):
        metin = (
            "TOKİ 81 ilde yeni sosyal konut projesini %10 peşinatla açıkladı.\n\n"
            "Başvurular e-Devlet üzerinden alınacak ve 240 ay vade uygulanacak."
        )
        soru = "Peşinat oranı mı, taksit tutarı mı sizin için daha belirleyici?"
        sonuc = generate_text.caption_zenginlestir(
            metin, kategori_kodu="S4", platform="instagram", etkilesim_sorusu=soru
        )
        paragraflar = [p.strip() for p in sonuc.split("\n\n") if p.strip()]
        self.assertEqual(paragraflar[1], soru)
        # Ulusal haberde #TOKİ ve #SosyalKonut, #Silivri'den önce gelmeli
        self.assertLess(sonuc.index("#TOKİ"), sonuc.index("#Silivri"))
        # İdempotent olmalı
        self.assertEqual(sonuc, generate_text.caption_zenginlestir(sonuc, kategori_kodu="S4", platform="instagram", etkilesim_sorusu=soru))


class TestGorselCilaVeTipografi(unittest.TestCase):
    def test_filtre_iki_nokta_boslugu_url_ve_saati_bozmaz(self):
        self.assertEqual(filtre.tipografi_temizle("duyurdu:'Yarısı Bizden'"), "duyurdu: 'Yarısı Bizden'")
        self.assertEqual(filtre.tipografi_temizle("Saat 14:30 ve https://edmyapigayrimenkul.com"), "Saat 14:30 ve https://edmyapigayrimenkul.com")

    def test_hook_ozet_tekrarini_eler_ve_kicker_hapi_cizer(self):
        self.assertFalse(hook_motoru._ozetten_farkli_mi("48 AY", "YAPILANDIRMA", "BDDK 48 ay yapılandırma imkanı getirdi"))
        self.assertTrue(hook_motoru._ozetten_farkli_mi("125 BİN ₺", "TAŞINMA DESTEĞİ", "İzmir'de Yarısı Bizden kampanyası başladı"))

        img = Image.new("RGB", (1080, 1920), (220, 220, 225))
        cizili = hook_motoru.ciz_minimal_vurgu(img, 74, 520, "KENTSEL DÖNÜŞÜM", "125 BİN ₺", "TAŞINMA DESTEĞİ")
        self.assertEqual(cizili.size, (1080, 1920))

    def test_haber_tasarim_yeni_kadife_gecis_sabitleri(self):
        self.assertEqual(haber_tasarim.FOTO_HEDEF_ALT, 1340)
        self.assertEqual(haber_tasarim.FOTO_AZAMI_BUYUTME, 2.05)


if __name__ == "__main__":
    unittest.main()
