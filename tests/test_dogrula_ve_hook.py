"""
tests/test_dogrula_ve_hook.py — Boş övgü, zayıf vurgu ve kanca (hook) kapıları testi.
"""

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import unittest
from src import dogrula, hook_motoru


class TestDogrulaVeHook(unittest.TestCase):
    def test_bos_ovgu_ve_toren_dili(self):
        # Duygu atfı ve tören dili
        self.assertTrue(dogrula.bos_ovgu_mu("Tüm Türkiye'de büyük bir coşku ve gurur kaynağı oldu."))
        self.assertTrue(dogrula.bos_ovgu_mu("Tarihinin en büyük başarısı olarak kayda geçiyor."))
        self.assertTrue(dogrula.bos_ovgu_mu("Bölgenin parlayan yıldızı olarak yatırımcıların gözdesi haline geldi."))

        # Somut sayı içeren olgusal tanımlar elenmez
        self.assertFalse(dogrula.bos_ovgu_mu("Tarihinin en büyük ihalesi 450 milyon TL bedelle tamamlandı."))
        self.assertFalse(dogrula.bos_ovgu_mu("Silivri'de 35 parsel için imar planı askıya çıktı."))

        # ovguyu_ele fonksiyonu
        self.assertEqual(dogrula.ovguyu_ele("Büyük bir gurur kaynağı oldu."), "")
        self.assertEqual(dogrula.ovguyu_ele("Silivri 142 ada için askı süresi başladı."), "Silivri 142 ada için askı süresi başladı.")

    def test_vurgu_zayif_mi(self):
        # 1. Çıplak tek haneli sayı
        self.assertEqual(dogrula.vurgu_zayif_mi("3", "gün"), "çıplak tek haneli sayı")
        self.assertEqual(dogrula.vurgu_zayif_mi("8", "katlı bina"), "çıplak tek haneli sayı")

        # Güçlü iki/üç haneli veya oran/para
        self.assertIsNone(dogrula.vurgu_zayif_mi("30", "GÜN"))
        self.assertIsNone(dogrula.vurgu_zayif_mi("%25", "ORAN"))
        self.assertIsNone(dogrula.vurgu_zayif_mi("142", "ADA"))

        # 2. Etiket sayı ekiyle başlıyor
        self.assertEqual(dogrula.vurgu_zayif_mi("38", "yaşındaki mülk sahibi"), "etiket rakama yapışan ekle başlıyor")
        self.assertEqual(dogrula.vurgu_zayif_mi("15", "katlı bina inşaatı"), "etiket rakama yapışan ekle başlıyor")

        # 3. Etiket fiille bitiyor
        self.assertEqual(dogrula.vurgu_zayif_mi("15", "itiraz süresi bitti"), "etiket cümle parçası (fiille bitiyor)")
        self.assertEqual(dogrula.vurgu_zayif_mi("500", "bin TL ceza kesildi"), "etiket cümle parçası (fiille bitiyor)")

    def test_hook_olustur_bos_ovgu_ve_zayif_vurgu_eleme(self):
        haber = {
            "baslik": "Silivri Alibey Mahallesi Yeni İmar Planı",
            "spot": "3 günlük itiraz süresi başladı ve tarihin en büyük başarısı olarak kayda geçiyor.",
            "kategori": "İMAR",
            "detay_maddeleri": [
                {"etiket": "GURUR", "metin": "Tüm bölge halkı için büyük bir gurur ve sevinç kaynağı oldu."},
                {"etiket": "YASAL SÜREÇ", "metin": "Askı süresi boyunca Çevre ve Şehircilik Müdürlüğüne itiraz yapılabilir."}
            ]
        }
        hook = hook_motoru.hook_olustur(haber)
        # 3 günlük vurgu çıplak tek haneli sayı olduğu için stat_punch "3 GÜN" OLMAMALI!
        # İlk detay maddesi de boş övgü olduğu için elenip 2. detay maddesi kicker/t1/t2 olmalı.
        self.assertNotEqual(hook.get("num_txt"), "3")
        self.assertIn("YASAL SÜREÇ", hook.get("kicker", ""))


class TestKancaKesilmez(unittest.TestCase):
    """Kanca kaynaktan alınır ve KESİLMEZ: ilk sekiz kelimede kesilen cümle
    kaynağın söylemediği bir iddia olur; "…" ile kırpılan kanca da öyle."""

    def test_uzun_madde_cumlesi_kanca_olmaz(self):
        haber = {
            "manset": "Selimpaşa'da plan değişikliği askıya çıktı",
            "kategori": "ARSA_VE_IMAR",
            "detay_maddeleri": [{"etiket": "NE DEĞİŞTİ", "metin":
                "Plan notlarında emsal değeri yalnızca ticari alanlar için ve yalnızca yeni başvurularda güncellendi."}],
        }
        self.assertIsNone(hook_motoru.hook_olustur(haber))

    def test_madde_kancasinin_etiketi_maddenin_kendisidir(self):
        haber = {
            "manset": "Selimpaşa'da plan değişikliği askıya çıktı",
            "kategori": "ARSA_VE_IMAR",
            "detay_maddeleri": [{"etiket": "NE DEĞİŞTİ", "metin": "Plan notlarında emsal değeri güncellendi."}],
        }
        hook = hook_motoru.hook_olustur(haber)
        self.assertEqual(hook["kicker"], "NE DEĞİŞTİ")
        self.assertNotIn("●", hook["kicker"])

    def test_sayi_kancasi_cumleyi_kesmez(self):
        haber = {
            "manset": "Silivri'de plan askıda",
            "spot": "Plan 30 gün boyunca askıda kalacak ve bu sürede malikler itirazlarını belediyenin imar müdürlüğüne yazılı olarak iletebilecek.",
            "kategori": "ARSA_VE_IMAR",
        }
        hook = hook_motoru.hook_olustur(haber)
        self.assertFalse(hook and hook.get("format") == "stat_punch",
                         "cümlenin ilk sekiz kelimesi kanca yapılmamalı")

        haber["spot"] = "Değişiklik 30 gün boyunca askıda kalacak."
        hook = hook_motoru.hook_olustur(haber)
        self.assertEqual(hook["format"], "stat_punch")
        self.assertEqual(hook["num_txt"], "30")
        self.assertEqual(f'{hook["t1"]} {hook["t2"]}', "BOYUNCA ASKIDA KALACAK")

    def test_sigmayan_kanca_basilmaz(self):
        from PIL import Image
        zemin = Image.new("RGB", (1080, 1350), (20, 20, 24))
        sonuc = hook_motoru.ciz_minimal_vurgu(zemin, 60, 700, "NE DEĞİŞTİ",
                                             "ÇOKUZUNBİRKELİME" * 6, "İKİNCİ SATIR")
        self.assertEqual(sonuc.tobytes(), zemin.tobytes(), "sığmayan kanca kırpılıp basılmamalı")


    def test_kanca_manset_tekrar_engeli(self):
        # Kanca ve manşet aynı kelimeleri içeriyorsa kanca reddedilmeli
        haber = {
            "manset": "Kemerburgaz 3. Etap Projesinde Sözleşme İmzalandı",
            "kanca": "KEMERBURGAZ 3. ETAP // İMZALAR ATILDI",
            "spot": "Emlak Konut GYO Eyüpsultan projesinde yüklenici ile anlaştı.",
        }
        hook = hook_motoru.hook_olustur(haber)
        if hook:
            self.assertNotEqual(f"{hook.get('t1', '')} {hook.get('t2', '')}".strip(), "KEMERBURGAZ 3. ETAP İMZALAR ATILDI")

    def test_kurumsal_edm_cta_yerel_bag_sayilmaz(self):
        """EDM Yapı'nın Silivri ve Trakya kurumsal kapanış imzası zorlama yerel bağ değildir.
        Gövdedeki uydurma yerel bağlar ise yakalanmaya devam eder."""
        brief = {"mevzuat": "Takasbank Protokolü", "yerel": None, "veri_kaynagi": None}
        # 1. Kurumsal CTA içeren genel içerik: YEREL BAĞ uyarısı çıkmamalı
        temiz_veri = {
            "manset": "Tapu takas sistemi",
            "spot": "Takasbank ile güvenli alım satım rehberi.",
            "slayt_4_cta": {
                "slogan_parca_1": "Yatırım", "slogan_vurgu": "ORTAĞINIZ",
                "aciklama": "Silivri ve Trakya genelindeki tüm gayrimenkul alım satım işlemlerinizde güvenli protokollerle yanınızdayız.",
                "kaydet_metni": "Kaydedin."
            }
        }
        uyarilar = dogrula.denetle(temiz_veri, brief)
        self.assertFalse(any("YEREL BAĞ" in u for u in uyarilar), uyarilar)

        # 2. Gövdede zorlama yerel bağ olan içerik: YEREL BAĞ uyarısı yakalanmalı
        zorlama_veri = {
            "manset": "Silivri'de tapu takas sistemi",
            "spot": "Takasbank ile güvenli alım satım rehberi.",
            "slayt_4_cta": {"slogan_parca_1": "Yatırım", "slogan_vurgu": "ORTAĞINIZ"}
        }
        uyarilar_zorlama = dogrula.denetle(zorlama_veri, brief)
        self.assertTrue(any("YEREL BAĞ" in u for u in uyarilar_zorlama), uyarilar_zorlama)

    def test_sifir_sayisi_ve_kalin_isim_duzeltmeleri(self):
        """'sıfır' sayılmalı ve '**İsim**' yıldızları özel isim denetiminde sahte alarm vermemeli."""
        self.assertIn("0", dogrula.sayi_esdegerleri("Hissede değişim sıfır seviyesinde kaldı."))
        isimler = dogrula._ozel_isimler("Tapuda **Kaşıkçı** tarafından başvuru yapıldı.")
        self.assertIn("Kaşıkçı", isimler)
        self.assertFalse(any("*" in ad for ad in isimler), isimler)

    def test_coklu_kaynak_celiskisi_ve_tarihsel_mac_istisnasi(self):
        """Ek ajans teyidiyle çelişen skor/yaş durdurulur; ayrı cümledeki geçmiş maç sahte alarm üretmez."""
        kaynak_blok = (
            "Fernando Muslera Palmeiras'a 2-0 yenildikleri finalin ardından emekli oldu. "
            "38 yaşındaki kaleci 2021 sezonunda Manisaspor'u 4-0 yendikleri maçta da oynamıştı.\n\n"
            "[ÇOKLU AJANS / KARDEŞ KAYNAK TEYİDİ]:\n"
            "--- KAYNAK: Ekonomim (ağırlık 8) ---\n"
            "Muslera 40 yaşında veda etti; Palmeiras karşısında alınan 1-0 yenilgi son maçı oldu.\n\n"
            "--- KAYNAK: AA Spor (ağırlık 9) ---\n"
            "Estudiantes Palmeiras'a 1-0 yenildi, 40 yaşındaki Fernando Muslera kariyerini noktaladı."
        )
        haber = {
            "kaynak": "Habertürk Spor",
            "agirlik": 7,
            "kategori": "spor",
            "orijinal_baslik": "Muslera emekli oldu",
            "orijinal_ozet": "Tecrübeli kaleci veda etti.",
            "makale_metni": kaynak_blok,
        }
        brief = dogrula.haberden_brief(haber)

        # Vaka A: Yanlış skor (2-0) + eski yaş (38) yazılmışsa ⛔ KAYNAK ÇELİŞKİSİ üretilmeli
        hatali = {
            "manset": "Muslera emekli oldu",
            "spot": "Palmeiras karşısında alınan 2-0 yenilgi son maçı oldu.",
            "detay_yazisi": "38 yaşındaki kaleci kariyerini noktaladı.",
            "caption_instagram": "Muslera 2-0 sonrası veda etti.",
        }
        uyarilar_a = dogrula.denetle(hatali, brief)
        self.assertTrue(dogrula.kritik_var(uyarilar_a), uyarilar_a)
        self.assertTrue(any("KAYNAK ÇELİŞKİSİ" in u for u in uyarilar_a), uyarilar_a)

        # Vaka B: Çoğunluğa uyulup 1-0 ve 40 yaş yazılmışsa (geçmiş Manisaspor 4-0 cümlesi yüzünden bloklanmaz)
        dogru = {
            "manset": "Muslera emekli oldu",
            "spot": "Palmeiras karşısında alınan 1-0 yenilgi son maçı oldu.",
            "detay_yazisi": "40 yaşındaki kaleci Manisaspor'u 4-0 yendikleri maçta da forma giymişti.",
            "caption_instagram": "Muslera 1-0 sonrası veda etti.",
            "kaynak_celiskisi": "Birincil kaynak 2-0 ve 38 yaş yazsa da AA Spor ve Ekonomim 1-0 ve 40 yaş veriyor.",
        }
        uyarilar_b = dogrula.denetle(dogru, brief)
        self.assertFalse(any("KAYNAK ÇELİŞKİSİ" in u for u in uyarilar_b), uyarilar_b)

    def test_hook_kirmizi_plaka_dikey_ortalama_ve_stat_etiket_ayrimi(self):
        """Kırmızı plaka beyaz metni dikey simetrik ortalamalı; stat_punch alt etiketi plakaya binmemeli."""
        import numpy as np
        from PIL import Image
        from src import hook_motoru

        tuval = Image.new("RGB", (1080, 500), (18, 22, 30))
        res_min = hook_motoru.ciz_minimal_vurgu(tuval, 74, 60, "", "SON BAŞVURU", "15 OCAK 2027", stil="plaka")
        arr = np.array(res_min)
        # Kırmızı plaka piksellerini ve içindeki beyaz metin piksellerini bul
        kirmizi = (arr[:, :, 0] > 200) & (arr[:, :, 1] < 40) & (arr[:, :, 2] < 40)
        ys_k, xs_k = np.where(kirmizi)
        k_ust, k_alt = int(ys_k.min()), int(ys_k.max())
        k_sol, k_sag = int(xs_k.min()), int(xs_k.max())
        ic_kutu = arr[k_ust:k_alt + 1, k_sol:k_sag + 1]
        beyaz = (ic_kutu[:, :, 0] > 220) & (ic_kutu[:, :, 1] > 220) & (ic_kutu[:, :, 2] > 220)
        ys_b = np.where(beyaz)[0]
        ust_bosluk = int(ys_b.min())
        alt_bosluk = (ic_kutu.shape[0] - 1) - int(ys_b.max())
        self.assertLessEqual(abs(ust_bosluk - alt_bosluk), 2, f"üst={ust_bosluk} alt={alt_bosluk}")

        # stat_punch alt etiketi plakanın altına taşmalı, kırmızı kutu içine girmemeli
        res_stat = hook_motoru.ciz_stat_punch(tuval, 74, 60, "%25", "SINIR", "YASAL TAVAN", "KİRA", "DETAY")
        arr_s = np.array(res_stat)
        kirmizi_s = (arr_s[:, :, 0] > 200) & (arr_s[:, :, 1] < 40) & (arr_s[:, :, 2] < 40)
        sk_alt = int(np.where(kirmizi_s)[0].max())
        alti_kirec = (arr_s[sk_alt + 4:, 74:360, 0] > 180) & (arr_s[sk_alt + 4:, 74:360, 1] > 180)
        self.assertTrue(bool(alti_kirec.any()), "stat_punch alt etiketi kırmızı kutunun altında görünmeli")


if __name__ == "__main__":
    unittest.main()
