"""
tests/test_derin_kazima_stres.py — Derin Haber Kazıma, Çoklu Görsel ve Stres/Sabotaj Testleri.
"""

import base64
import json
import os
os.environ.setdefault("POSTEDM_TEST_MODU", "1")

import requests
import unittest
from unittest.mock import patch, MagicMock
from bs4 import BeautifulSoup
from src import fetch_article, fetch_news


class TestDerinKazimaStres(unittest.TestCase):
    def test_paragraf_baslik_ve_liste_toplama(self):
        """Alt başlıklar (h2, h3) ve madde imleri (li) gövdeye düzgün dahil ediliyor mu?"""
        html = """
        <article>
            <h2>Milli Emlak İhale Şartları Açıklandı</h2>
            <p>Çevre ve Şehircilik Bakanlığı 47 ilde 383 arsa için satış takvimini belirledi.</p>
            <h3>Ödeme Kolaylıkları ve Vergiler</h3>
            <ul>
                <li>Peşin ödemede yüzde 20 indirim sağlanacak.</li>
                <li>Satın alınan araziler 5 yıl süreyle emlak vergisinden muaf tutulacak.</li>
                <li>24 aya varan taksit seçenekleri sunulacak.</li>
            </ul>
        </article>
        """
        soup = BeautifulSoup(html, "html.parser")
        metin = fetch_article._paragraflardan_topla(soup)
        self.assertIsNotNone(metin)
        self.assertIn("Milli Emlak İhale Şartları", metin)
        self.assertIn("Peşin ödemede yüzde 20", metin)
        self.assertIn("5 yıl süreyle emlak vergisinden", metin)

    def test_sabote_ve_bozuk_html(self):
        """Bozuk tagler, kapanmamış divler ve script enjeksiyonları güvenle temizleniyor mu?"""
        bozuk_html = """
        <div>
            <script>alert('sabotaj');</script>
            <style>.reklam { display:none; }</style>
            <h1>Silivri Selimpaşa İmar Planı Askıya Çıktı</h1>
            <div>
                <p>Silivri Alibey ve Selimpaşa mahallelerinde yeni imar planı 30 gün boyunca askıda kalacak.</p>
                <p>Malikler itirazlarını doğrudan belediyenin imar müdürlüğüne yazılı olarak iletebilecekler.</p>
            <!-- kapanmamış etiket
        """
        with patch("src.fetch_article._sayfayi_getir") as mock_get:
            mock_resp = MagicMock()
            mock_resp.content = bozuk_html.encode("utf-8")
            mock_get.return_value = mock_resp

            metin = fetch_article.makale_metni_cek("https://test.com/haber", baslik="Silivri Selimpaşa İmar Planı Askıda")
            self.assertIsNotNone(metin)
            self.assertNotIn("alert", metin)
            self.assertNotIn("display:none", metin)
            self.assertIn("30 gün boyunca askıda kalacak", metin)

    def test_coklu_gorsel_ve_filtreleme(self):
        """Reklam, sayaç, 1x1 piksel ve ikonlar elenip asıl içerik fotoğrafları toplanıyor mu?"""
        html_gorseller = """
        <html>
        <head>
            <meta property="og:image" content="https://haber.com/kapak.jpg">
            <script type="application/ld+json">
            {
                "@context": "https://schema.org",
                "@type": "NewsArticle",
                "image": ["https://haber.com/galeri1.jpg", "https://haber.com/galeri2.jpg"]
            }
            </script>
        </head>
        <body>
            <article>
                <img src="https://googleads.g.doubleclick.net/pagead/ads?id=123" />
                <img src="https://haber.com/icerik_foto.png" />
                <img src="https://facebook.com/tr?id=999" />
                <img src="https://haber.com/static/logo.svg" />
            </article>
        </body>
        </html>
        """
        with patch("src.fetch_article._sayfayi_getir") as mock_get:
            mock_resp = MagicMock()
            mock_resp.content = html_gorseller.encode("utf-8")
            mock_get.return_value = mock_resp

            gorseller = fetch_article.tum_gorselleri_cek("https://haber.com/arsa-haberi")
            self.assertIn("https://haber.com/kapak.jpg", gorseller)
            self.assertIn("https://haber.com/galeri1.jpg", gorseller)
            self.assertIn("https://haber.com/icerik_foto.png", gorseller)
            # Reklam ve logolar elenmeli:
            self.assertFalse(any("doubleclick" in g for g in gorseller))
            self.assertFalse(any("facebook.com/tr" in g for g in gorseller))
            self.assertFalse(any(".svg" in g for g in gorseller))

    def test_alakasiz_sayfa_reddi(self):
        """Haber başlığı ile alakası olmayan genel anasayfa veya paywall metinleri eleniyor mu?"""
        alakasiz_html = """
        <article>
            <p>Günün en çok okunan astroloji ve magazin haberleri için sayfayı kaydırın. Ünlü sanatçının yeni albümü rekor kırdı.</p>
            <p>Hava durumu tahminlerine göre yarın Marmara bölgesinde şiddetli yağış bekleniyor.</p>
        </article>
        """
        with patch("src.fetch_article._sayfayi_getir") as mock_get:
            mock_resp = MagicMock()
            mock_resp.content = alakasiz_html.encode("utf-8")
            mock_get.return_value = mock_resp

            # Başlık emlak ve arsa hakkında, sayfa magazin hakkında
            metin = fetch_article.makale_metni_cek("https://test.com/magazin", baslik="Milli Emlak Çatalca Parsel Satışı")
            self.assertIsNone(metin)


class TestErisimVeJsonldDuzeltmeleri(unittest.TestCase):
    def setUp(self):
        fetch_article._GNEWS_ONBELLEK.clear()

    def test_jsonld_articlebody_script_decompose_oncesi_okunur(self):
        """GEREKSIZ_ETIKETLER içinde 'script' olsa da JSON-LD articleBody çıkarılmalı."""
        govde = (
            "<p>Silivri&rsquo;de konut imar planı askıya çıktı ve &uuml;st &ouml;l&ccedil;ek "
            "kararları netleşti. Belediye meclisi toplantısında kabul edilen yeni düzenleme "
            "kapsamında parsellerin emsal değerleri ile yapılaşma koşulları yeniden tanımlandı. "
            "Bölgedeki arsa sahipleri otuz gün boyunca itiraz başvurularını iletebilecek ve "
            "askı sürecinin tamamlanmasının ardından ruhsat işlemleri yeni plana göre ilerleyecek.</p>"
        )
        ld_json = json.dumps({
            "@context": "https://schema.org",
            "@type": "NewsArticle",
            "headline": "Silivri İmar Planı Askıya Çıktı",
            "articleBody": govde,
        }, ensure_ascii=False)
        html = f"""
        <html>
          <head>
            <meta property="og:image" content="/gorsel/silivri-imar-kapak.jpg" />
            <script type="application/ld+json">{ld_json}</script>
          </head>
          <body><div>Yalnızca js ile yüklenen gövde</div></body>
        </html>
        """
        resp = MagicMock(status_code=200, content=html.encode("utf-8"), url="https://ornek.com/haber/1")
        with patch.object(fetch_article, "_sayfayi_getir", return_value=resp) as mock_get:
            metin, gorsel = fetch_article.makale_ve_gorsel_cek(
                "https://ornek.com/haber/1",
                baslik="Silivri İmar Planı Askıya Çıktı",
            )
        mock_get.assert_called_once()
        self.assertIn("Silivri’de", metin)
        self.assertIn("ruhsat işlemleri", metin)
        self.assertEqual(gorsel, "https://ornek.com/gorsel/silivri-imar-kapak.jpg")

    def test_gnews_eski_token_agsiz_cozulur(self):
        """Eski CBMi base64 Google News bağlantısı ağ isteği atmadan gerçek URL'ye çözülmeli."""
        hedef = b"https://www.ornekhaber.com.tr/ekonomi/konut-kredisi-faiz-orani-123"
        payload = b"\x08\x13\x22" + bytes([len(hedef)]) + hedef + b"\xd2\x01\x00"
        token = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
        gnews_url = f"https://news.google.com/rss/articles/{token}?oc=5"

        self.assertTrue(fetch_article.google_news_linki_mi(gnews_url))
        cozulen = fetch_article.gercek_url_coz(gnews_url)
        self.assertEqual(cozulen, hedef.decode("ascii"))
        self.assertEqual(fetch_article._GNEWS_ONBELLEK[gnews_url], hedef.decode("ascii"))

    def test_gnews_batchexecute_coz_ve_cozulemeyen_atla(self):
        """Yeni Google News bağlantısı batchexecute ile çözülmeli; çözülemezse sayfa indirilmemeli."""
        gnews_url = "https://news.google.com/rss/articles/CBMiAU_yqLTestToken?oc=5"
        cwiz_html = '<c-wiz data-p=\'%.@.["tr","TR"],null,"CBMiAU_yqLTestToken",1,2,3,4,5,"a","b"]\'></c-wiz>'
        get_resp = MagicMock(status_code=200, url=gnews_url, text=cwiz_html)
        post_resp = MagicMock(
            status_code=200,
            text=')]}\'\n\n[["wrb.fr","Fbv4je","[\\"garturlres\\",\\"https://n24.com.tr/emlak/tapu-harci-duzenlemesi\\"]"]]\n',
        )

        with patch("src.fetch_article.requests.get", return_value=get_resp) as m_get, \
             patch("src.fetch_article.requests.post", return_value=post_resp) as m_post:
            cozulen = fetch_article.gercek_url_coz(gnews_url, test_izin=True)
            ikinci = fetch_article.gercek_url_coz(gnews_url, test_izin=True)

        self.assertEqual(cozulen, "https://n24.com.tr/emlak/tapu-harci-duzenlemesi")
        self.assertEqual(ikinci, cozulen)
        m_get.assert_called_once()
        m_post.assert_called_once()

        # Çözülemeyen Google News bağlantısında _sayfayi_getir kabuk HTML'yi indirmeden None dönmeli
        unresolved = "https://news.google.com/rss/articles/CBMiAU_yqLCozulemez?oc=5"
        with patch.object(fetch_article, "gercek_url_coz", return_value=unresolved), \
             patch("src.fetch_article.requests.get") as m_http:
            self.assertIsNone(fetch_article._sayfayi_getir(unresolved))
            m_http.assert_not_called()

    def test_sayfayi_getir_ssl_ve_cloudflare_yedegi(self):
        """SSLError'da verify=False denenmeli; HTTP 403'te curl_cffi yedeği devreye girmeli."""
        ok_resp = MagicMock(status_code=200, headers={}, content=b"ok")
        with patch(
            "src.fetch_article.requests.get",
            side_effect=[requests.exceptions.SSLError("cert"), ok_resp],
        ) as m_get:
            sonuc = fetch_article._sayfayi_getir("https://eski-ssl.example/haber")
        self.assertIs(sonuc, ok_resp)
        self.assertEqual(m_get.call_args_list[1].kwargs.get("verify"), False)

        cf_403 = MagicMock(status_code=403, headers={"cf-mitigated": "challenge"})
        cffi_ok = MagicMock(status_code=200, content=b"cf bypassed")
        with patch("src.fetch_article.requests.get", return_value=cf_403) as m_get403, \
             patch.object(fetch_article, "_curl_cffi_getir", return_value=cffi_ok) as m_cffi:
            sonuc_cf = fetch_article._sayfayi_getir("https://www.ekonomim.com/emlak/test-1")
        self.assertIs(sonuc_cf, cffi_ok)
        m_get403.assert_called_once()
        m_cffi.assert_called_once()

        with patch("src.fetch_article.requests.get", return_value=cf_403) as m_get_fail, \
             patch.object(fetch_article, "_curl_cffi_getir", return_value=None):
            sonuc_yok = fetch_article._sayfayi_getir("https://www.dunya.com/emlak/test-2")
        self.assertIsNone(sonuc_yok)
        m_get_fail.assert_called_once()

    def test_rss_enclosure_gorseli_ve_gnews_fallback(self):
        """feed_ayristir enclosure kapak görselini almalı, ses dosyalarını yok saymalı; rss_tara fallback yapmalı."""
        rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/">
          <channel>
            <item>
              <title>Silivri'de Konut İmar Düzenlemesi</title>
              <link>https://www.ekonomim.com/ekonomi/silivri-konut-imar-123</link>
              <description>Yeni konut ve arsa düzenlemesi yürürlüğe girdi.</description>
              <enclosure url="https://img.ekonomim.com/rcman/Cw1280h720q95gc/test.jpg" type="image/jpeg" />
            </item>
            <item>
              <title>Emlak Podcast Yayını</title>
              <link>https://www.ekonomim.com/podcast/1</link>
              <enclosure url="https://cdn.ekonomim.com/audio/bolum1.mp3" type="audio/mpeg" />
              <media:thumbnail url="https://img.ekonomim.com/thumb/bolum1.jpg" />
            </item>
          </channel>
        </rss>""".encode("utf-8")

        ogeler = fetch_news.feed_ayristir(rss_xml)
        self.assertEqual(len(ogeler), 2)
        self.assertEqual(ogeler[0]["gorsel_url"], "https://img.ekonomim.com/rcman/Cw1280h720q95gc/test.jpg")
        self.assertEqual(ogeler[1]["gorsel_url"], "https://img.ekonomim.com/thumb/bolum1.jpg")

        # rss_tara Google News URL'yi çözüp sayfa 403 olsa bile RSS enclosure görselini koruyabilmeli
        rss_gnews_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0">
          <channel>
            <item>
              <title>Çatalca Arsa ve Konut Projesi Açıklandı</title>
              <link>https://news.google.com/rss/articles/CBMiTest</link>
              <description>Yeni konut projesi ve arsa satışı duyuruldu.</description>
              <enclosure url="https://img.ekonomim.com/kapak/catalca.jpg" type="image/jpeg" />
            </item>
          </channel>
        </rss>""".encode("utf-8")

        sahte_deg = MagicMock(
            gecti=True, puan=8, sutun="emlak", rehber_mi=False,
            red_sebebi=None, ozet=lambda: "8/10",
        )
        rss_resp = MagicMock(status_code=200, content=rss_gnews_xml)

        with patch.object(fetch_news.config, "ayar_al", side_effect=lambda k, d=None: (
                [{"ad": "Ekonomim", "url": "https://www.ekonomim.com/rss", "agirlik": 8}]
                if k == "haberler.kaynaklar" else 36
             )), \
             patch.object(fetch_news.requests, "get", return_value=rss_resp), \
             patch.object(fetch_news, "baslik_elenmeli", return_value=None), \
             patch.object(fetch_news, "_saat_farki_saat", return_value=1.0), \
             patch.object(fetch_news, "_yakin_kopya_mi", return_value=False), \
             patch.object(fetch_news.haber_puanlama, "degerlendir", return_value=sahte_deg), \
             patch.object(fetch_news.db, "haber_ekle_mi", return_value=False), \
             patch.object(fetch_news.db, "haber_kaydet", return_value=999) as m_kaydet, \
             patch.object(fetch_news.db, "haber_guncelle") as m_guncelle, \
             patch.object(fetch_article, "gercek_url_coz", return_value="https://www.ekonomim.com/emlak/catalca-arsa"), \
             patch.object(fetch_article, "makale_ve_gorsel_cek", return_value=(None, None)), \
             patch.object(fetch_news, "_og_gorsel_cek", return_value=None):
            bulunan = fetch_news.rss_tara()

        self.assertEqual(len(bulunan), 1)
        self.assertEqual(bulunan[0]["url"], "https://www.ekonomim.com/emlak/catalca-arsa")
        self.assertEqual(bulunan[0]["gorsel_url"], "https://img.ekonomim.com/kapak/catalca.jpg")
        m_kaydet.assert_called_once()
        m_guncelle.assert_called_once_with(999, gorsel_url="https://img.ekonomim.com/kapak/catalca.jpg")


if __name__ == "__main__":
    unittest.main()
