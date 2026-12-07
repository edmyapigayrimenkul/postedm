"""tests/test_threads_zincir.py — Threads zinciri kaç parçanın GERÇEKTEN yayınlandığını söyler.

Gerçek olay (#241, 2026-09-23): 6 parçanın 5. ve 6.'sı "hazırlanamadı" ama rapor
"6 parçalı zincir paylaşıldı ✓" dedi; eksik kalanlar kapanış slaytlarıydı.
"""

import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")  # üretim .env/DB'sine dokunma — bkz. src/config.py

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import threads  # noqa: E402


class TestMetinDagitimiVeTamamlama(unittest.TestCase):
    def test_b5_haber_detay_paragraflari_ve_kaynak_zincire_dagitilir(self):
        detay_json = json.dumps(
            {
                "format_turu": "dailybrief",
                "bicim": "B5",
                "detay_yazisi": (
                    "**Merkez Bankası** kredi büyüme sınırlarında yeni düzenleme açıkladı.\n\n"
                    "Silivri ve Trakya genelindeki konut satışlarında **yüzde 15** artış gözlendi.\n\n"
                    "Uzmanlar ikinci yarıda finansman maliyetlerinin dengelenmesini bekliyor."
                ),
                "alinti": "Piyasada öngörülebilirlik güçleniyor — Ekonomist Görüşü",
                "neden_onemli": "Kredi erişimi doğrudan alıcı talebini belirliyor.",
                "sana_etkisi": "Silivri'de konut almayı planlayanlar için taksit hesabı değişiyor.",
                "sirada_ne_var": "Gelecek ay BDDK ek tebliği bekleniyor.",
            }
        )
        kayit = {
            "manset": "Konut Kredilerinde Yeni Düzenleme",
            "spot": "Bankacılık sektöründe konut finansmanına yönelik adımlar " * 10,
            "kaynak": "AA",
            "son_dakika": 1,
            "detay_metni": detay_json,
        }
        urller = [f"https://cdn.test/s{i}.jpg" for i in range(1, 6)]
        sayfalar = threads.metinleri_slaytlara_dagit(kayit, urller)
        self.assertEqual(len(sayfalar), 5)
        self.assertTrue(sayfalar[0]["metin"].startswith("🚨 SON DAKİKA | "))
        self.assertIn("Kaynak: AA", sayfalar[0]["metin"])
        self.assertIn("zincirde 🧵", sayfalar[0]["metin"])
        for s in sayfalar:
            self.assertLessEqual(len(s["metin"]), 480)
        for orta in sayfalar[1:-1]:
            self.assertNotIn("edmyapigayrimenkul.com", orta["metin"])
        self.assertIn("edmyapigayrimenkul.com", sayfalar[-1]["metin"])
        tum_metin = "\n".join(s["metin"] for s in sayfalar[1:])
        self.assertIn("Silivri", tum_metin)
        self.assertIn("Neden Önemli?", tum_metin)
        self.assertIn("Ne Anlama Geliyor?", tum_metin)

    def test_b5_edm_sahte_kaynak_yazilmaz_ve_orta_slayt_cta_tekrarlamaz(self):
        kayit = {
            "format_turu": "dailybrief",
            "bicim": "B5",
            "manset": "Silivri İmar Planı Güncellendi",
            "spot": "Kuzey akslarda yeni yapılaşma çerçevesi açıklandı.",
            "kaynak": "EDM Konu Bankası // S1-001",
            "detay_yazisi": "Yeni plan notları resmi askı sürecine çıktı.",
            "sana_etkisi": "Arsa maliklerinin imar durumu sorgulaması yapması öneriliyor.",
        }
        urller = [f"https://cdn.test/e{i}.jpg" for i in range(1, 5)]
        sayfalar = threads.metinleri_slaytlara_dagit(kayit, urller)
        self.assertEqual(len(sayfalar), 4)
        self.assertNotIn("Kaynak: EDM", sayfalar[0]["metin"])
        self.assertNotIn("edmyapigayrimenkul.com", sayfalar[1]["metin"])
        self.assertNotIn("edmyapigayrimenkul.com", sayfalar[2]["metin"])
        self.assertIn("edmyapigayrimenkul.com", sayfalar[3]["metin"])

    def test_b5_fazla_uzun_blok_paketlenir_son_analiz_kaybolmaz(self):
        kayit = {
            "format_turu": "dailybrief",
            "bicim": "B5",
            "manset": "Kira Endeksi Açıklandı",
            "spot": "Aylık artış sınırı belli oldu.",
            "kaynak": "TÜİK",
            "detay_yazisi": (
                ("Birinci detay paragrafı kira sözleşmelerindeki yenileme oranlarını açıklıyor. " * 3).strip()
                + "\n\n"
                + ("İkinci detay paragrafı ticari ve konut kiralarındaki farklı kuralları özetliyor. " * 3).strip()
            ),
            "neden_onemli": "Yenileme dönemindeki kiracı ve malikler için tavan hesaplaması netleşiyor. " * 3,
            "sana_etkisi": "ALTIN ETKI NOTU sözleşme yenileme tarihi gelen mülk sahipleri için geçerlidir.",
        }
        urller = [f"https://cdn.test/b{i}.jpg" for i in range(1, 5)]
        sayfalar = threads.metinleri_slaytlara_dagit(kayit, urller)
        self.assertEqual(len(sayfalar), 4)
        self.assertIn("ALTIN ETKI NOTU", "\n".join(s["metin"] for s in sayfalar[1:]))

    def test_yeni_formatlar_metin_dagitimi(self):
        urller3 = [f"https://cdn.test/y{i}.jpg" for i in range(1, 4)]
        nd = threads.metinleri_slaytlara_dagit(
            {
                "format_turu": "nedir_dogrusu",
                "manset": "Tahliye Taahhüdü",
                "yanlis_metin": "Aynı gün imzalanır.",
                "dogru_metin": "Teslimden sonraki tarihli olmalıdır.",
                "altin_kural": "Tarihsiz imza geçerlilik riski doğurur.",
            },
            urller3,
        )
        self.assertIn("Yaygın Yanlış", nd[1]["metin"])
        self.assertIn("Doğrusu", nd[2]["metin"])

        vaka = threads.metinleri_slaytlara_dagit(
            {
                "format_turu": "vaka",
                "manset": "Önalım Hakkı",
                "olay_detay": "Hisseli tapuda pay üçüncü kişiye satıldı.",
                "yargitay_hukmu": "Üç aylık hak düşürücü süre bildirimle başlar.",
                "cikarilacak_ders": "Noter bildirimi şarttır.",
            },
            urller3,
        )
        self.assertIn("Örnek Olay", vaka[1]["metin"])
        self.assertIn("Kanuna Göre Sonuç", vaka[2]["metin"])

        nc = threads.metinleri_slaytlara_dagit(
            {
                "format_turu": "net_cevap",
                "manset": "Kapora İadesi",
                "net_cevap": "Cayma akçesi yazılıysa şartlara göre değişir.",
                "aciklama": "TBK m. 177 uygulanır.",
                "tavsiye_metin": "Sözleşmede bağlanma/cayma ayrımı yazın.",
            },
            urller3,
        )
        self.assertIn("Net Cevap", nc[1]["metin"])
        self.assertIn("Resmi Adım", nc[2]["metin"])

    def test_zinciri_tamamla_eksik_halkalari_ekler(self):
        sayfalar = [{"gorsel_url": f"https://cdn/{i}.jpg", "metin": f"halka {i}"} for i in range(1, 6)]
        mevcut = [{"id": "r2", "timestamp": "2026-01-01T10:01:00"}, {"id": "r3", "timestamp": "2026-01-01T10:02:00"}]
        sayac = iter(["c4", "c5"])
        yayinlanan_id = iter(["p4", "p5"])
        payloadlar = []

        def fake_create(_url, payload):
            payloadlar.append(payload)
            return next(sayac)

        with patch.object(threads, "_hesap_bilgileri", return_value=("u1", "t1")), \
             patch.object(threads, "zincir_halkalari", return_value=mevcut), \
             patch.object(threads, "_konteyner_olustur", side_effect=fake_create), \
             patch.object(threads, "_konteyner_bekle", return_value=True), \
             patch.object(threads, "_yayina_al", side_effect=lambda *_a: next(yayinlanan_id)), \
             patch.object(threads.time, "sleep"):
            tamam, toplam = threads.zinciri_tamamla("kok1", sayfalar)

        self.assertEqual((tamam, toplam), (5, 5))
        self.assertEqual(len(payloadlar), 2)
        self.assertEqual(payloadlar[0]["reply_to_id"], "r3")
        self.assertEqual(payloadlar[0]["text"], "halka 4")
        self.assertEqual(payloadlar[1]["reply_to_id"], "p4")
        self.assertEqual(payloadlar[1]["text"], "halka 5")


class TestZincirSonucu(unittest.TestCase):
    def _calistir(self, hazir_olanlar):
        sayfalar = [{"gorsel_url": f"https://cdn/{i}.jpg", "metin": f"parça {i}"} for i in range(1, 7)]
        sayac = iter(range(1, 100))
        with patch.object(threads, "_hesap_bilgileri", return_value=("u1", "t1")), \
             patch.object(threads, "_konteyner_olustur", side_effect=lambda url, p: f"c{next(sayac)}"), \
             patch.object(threads, "_konteyner_bekle", side_effect=lambda cid, tok: int(cid[1:]) in hazir_olanlar), \
             patch.object(threads, "_yayina_al", side_effect=lambda cid, u, t: f"p{cid[1:]}"), \
             patch.object(threads.time, "sleep"):
            return threads.zincir_paylas_sonuc(sayfalar)

    def test_eksik_parcalar_raporlanir(self):
        s = self._calistir({1, 2, 3, 4})
        self.assertEqual(s["kok_id"], "p1")
        self.assertEqual((s["yayinlanan"], s["toplam"], s["eksik"]), (4, 6, [5, 6]))

    def test_tam_zincir(self):
        s = self._calistir({1, 2, 3, 4, 5, 6})
        self.assertEqual((s["yayinlanan"], s["eksik"]), (6, []))

    def test_geriye_uyumlu_arayuz_kok_kimligi_doner(self):
        with patch.object(threads, "zincir_paylas_sonuc", return_value={"kok_id": "k", "yayinlanan": 1, "toplam": 2, "eksik": [2]}):
            self.assertEqual(threads.zincir_paylas([{}]), "k")


if __name__ == "__main__":
    unittest.main()
