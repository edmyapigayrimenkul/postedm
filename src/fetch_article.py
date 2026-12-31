"""
fetch_article.py — Haberin TAM METNİNİ ve Orijinal Görselini Çeker.
Instabot / Daily Brief mimarisinden uyarlanmıştır.

Neden var?
    RSS özetleri çoğu zaman 1-2 cümlelik "devamı sitemizde" teaser'larıdır.
    Model bu kısa özetle baş başa kaldığında aradaki boşluğu yapay cümlelerle
    doldurmak zorunda kalır ("içi boş övgü" veya gerçek dışı iddialar).
    Haber sitesinden asıl metin (JSON-LD veya makale gövdesi) çekildiğinde
    Gemini somut kanun maddeleri, tarihler, imar verileri ve isimlerle konuşur.
"""

from __future__ import annotations

import base64
import html
import json
import logging
import re
import time
import urllib.parse
from typing import Optional

from bs4 import BeautifulSoup
import requests

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
BASLIKLAR = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Upgrade-Insecure-Requests": "1",
}
KALICI_HTTP = {400, 401, 403, 404, 410, 451}
_GNEWS_ONBELLEK: dict[str, str] = {}
_WAF_ENGELLI_ALANLAR: set[str] = set()


def waf_onbellek_temizle() -> None:
    """Tur içi Cloudflare WAF alan adı önbelleğini sıfırlar."""
    _WAF_ENGELLI_ALANLAR.clear()


def _alan_adi(url: str) -> str:
    try:
        return urllib.parse.urlparse(str(url or "").strip()).netloc.lower().removeprefix("www.")
    except Exception:
        return ""

AZAMI_UZUNLUK = 10000
ASGARI_UZUNLUK = 180

GEREKSIZ_ETIKETLER = [
    "script", "style", "nav", "header", "footer", "aside",
    "form", "iframe", "noscript", "figcaption", "svg",
]


def google_news_linki_mi(url: str) -> bool:
    """URL'nin Google News yönlendirme makale bağlantısı olup olmadığını döner."""
    try:
        p = urllib.parse.urlparse(str(url or "").strip())
    except Exception:
        return False
    return p.netloc.lower() == "news.google.com" and ("/articles/" in p.path or "/read/" in p.path)


def _gnews_eski_token_coz(url: str) -> Optional[str]:
    """Eski biçimli Google News CBMi... base64 jetonundan gömülü URL'yi ağsız çözer."""
    try:
        yol = urllib.parse.urlparse(url).path.rstrip("/")
        parca = yol.split("/articles/")[-1] if "/articles/" in yol else yol.split("/read/")[-1]
        if not parca:
            return None
        dolgu = "=" * (-len(parca) % 4)
        ham = base64.urlsafe_b64decode(parca + dolgu)
        if b"AU_yqL" in ham:
            return None
        m = re.search(rb"https?://[^\x00-\x1f\s\"'<>]+", ham)
        if not m:
            return None
        cozulen = m.group(0).decode("utf-8", errors="ignore").strip()
        return cozulen if (cozulen.startswith("http") and not google_news_linki_mi(cozulen)) else None
    except Exception:
        return None


def gercek_url_coz(url: str, zaman_asimi: int = 10, test_izin: bool = False) -> str:
    """Google News yönlendirme URL'sini gerçek yayıncı adresine çözer; başarısızsa özgün URL döner."""
    u = str(url or "").strip()
    if not u or not google_news_linki_mi(u):
        return u
    if u in _GNEWS_ONBELLEK:
        return _GNEWS_ONBELLEK[u]
    eski = _gnews_eski_token_coz(u)
    if eski:
        _GNEWS_ONBELLEK[u] = eski
        return eski

    from . import config
    if config.test_modu() and not test_izin:
        return u

    try:
        r = requests.get(u, headers=BASLIKLAR, timeout=zaman_asimi, allow_redirects=True)
        if r.status_code == 200 and r.url and not google_news_linki_mi(r.url):
            _GNEWS_ONBELLEK[u] = r.url
            return r.url
        if r.status_code != 200:
            log.warning("Google News adresi çözülemedi [HTTP %d]: %s", r.status_code, u[:90])
            return u
        soup = BeautifulSoup(r.text, "html.parser")
        cwiz = soup.select_one("c-wiz[data-p]")
        dp = str(cwiz.get("data-p") or "") if cwiz else ""
        if not dp.startswith("%.@."):
            return u
        obj = json.loads(dp.replace("%.@.", '["garturlreq",'))
        istek_govde = json.dumps(["garturlreq"] + obj[1:-6] + obj[-2:])
        bres = requests.post(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            headers={
                **BASLIKLAR,
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
            },
            data={"f.req": json.dumps([[["Fbv4je", istek_govde, None, "generic"]]])},
            timeout=zaman_asimi,
        )
        if bres.status_code != 200:
            log.warning("Google News batchexecute hatası [HTTP %d]: %s", bres.status_code, u[:90])
            return u
        for satir in bres.text.splitlines():
            if "Fbv4je" in satir and "garturlres" in satir:
                m_res = re.search(r'"(https?://[^"\\]+)"', satir.replace('\\"', '"'))
                if m_res and "news.google.com" not in m_res.group(1):
                    _GNEWS_ONBELLEK[u] = m_res.group(1)
                    return m_res.group(1)
        m_any = re.search(r'https?://[^\s"\\]+', bres.text)
        if m_any and "news.google.com" not in m_any.group(0):
            _GNEWS_ONBELLEK[u] = m_any.group(0)
            return m_any.group(0)
    except Exception as e:
        log.debug("Google News URL çözülemedi (%s): %s", u[:80], e)
    return u


def _curl_cffi_getir(url: str, zaman_asimi: int = 15):
    """Cloudflare WAF / TLS engeline takılan sayfalarda Chrome TLS taklidiyle tek yedek istek atar."""
    try:
        from curl_cffi import requests as cffi_requests
    except ImportError:
        return None
    try:
        r = cffi_requests.get(url, headers=BASLIKLAR, impersonate="chrome", timeout=zaman_asimi)
        return r if getattr(r, "status_code", 0) == 200 else None
    except Exception as e:
        log.debug("curl_cffi yedeği başarısız (%s): %s", url[:80], e)
        return None


def _sayfayi_getir(url: str, zaman_asimi: int = 15) -> Optional[requests.Response]:
    """Sayfayı 3 denemeli indirir; Google News çözer, SSL ve Cloudflare 403 yedeklerini işletir."""
    if google_news_linki_mi(url):
        url = gercek_url_coz(url, zaman_asimi=min(zaman_asimi, 10))
        if google_news_linki_mi(url):
            return None

    alan = _alan_adi(url)
    if alan and alan in _WAF_ENGELLI_ALANLAR:
        log.debug("WAF önbelleği nedeniyle atlandı (%s): %s", alan, url[:90])
        return None

    for deneme in range(1, 4):
        try:
            try:
                r = requests.get(url, headers=BASLIKLAR, timeout=zaman_asimi)
            except requests.exceptions.SSLError:
                r = requests.get(url, headers=BASLIKLAR, timeout=zaman_asimi, verify=False)
            if r.status_code == 200:
                return r
            if r.status_code in KALICI_HTTP or r.status_code in (429, 522):
                if r.status_code in (403, 429, 522):
                    yedek = _curl_cffi_getir(url, zaman_asimi)
                    if yedek is not None:
                        return yedek
                if r.status_code in (403, 522) and r.headers.get("cf-mitigated") and alan:
                    _WAF_ENGELLI_ALANLAR.add(alan)
                    log.warning("Sayfa alınamadı [HTTP %d (cf-mitigated)] — %s bu turda RSS özetiyle geçilecek: %s", r.status_code, alan, url)
                    return None
                if r.status_code in KALICI_HTTP:
                    cf_not = " (cf-mitigated)" if r.headers.get("cf-mitigated") else ""
                    log.warning("Sayfa alınamadı [HTTP %d%s]: %s", r.status_code, cf_not, url)
                    return None
        except requests.RequestException as e:
            if deneme == 3:
                log.warning("Sayfa indirilemedi (%s): %s", url, e)
        if deneme < 3:
            time.sleep(1 * deneme)
    return None


def _jsonld_articlebody(soup: BeautifulSoup) -> Optional[str]:
    """Schema.org JSON-LD NewsArticle 'articleBody' verisini okur."""
    for etiket in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if not etiket.string:
            continue
        try:
            veri = json.loads(etiket.string)
        except (json.JSONDecodeError, TypeError):
            continue

        adaylar = []
        if isinstance(veri, dict):
            adaylar = veri.get("@graph") if "@graph" in veri else [veri]
        elif isinstance(veri, list):
            adaylar = veri

        for aday in adaylar or []:
            if not isinstance(aday, dict):
                continue
            govde = aday.get("articleBody")
            if govde and isinstance(govde, str) and len(govde) >= ASGARI_UZUNLUK:
                return govde.strip()
    return None


def _paragraf_metni(oge) -> str:
    parcalar = []
    for eleman in oge.find_all(["p", "h2", "h3", "h4", "li"]):
        txt = eleman.get_text(" ", strip=True)
        if len(txt) > 25:
            parcalar.append(txt)
    return " ".join(parcalar)


def _paragraflardan_topla(soup: BeautifulSoup) -> Optional[str]:
    """HTML hiyerarşisinde en zengin paragraf kümesini daraltarak bulur."""
    adaylar = soup.find_all(["article", "main", "div", "section"])
    if not adaylar:
        return None

    en_iyi = max(adaylar, key=lambda e: len(_paragraf_metni(e)), default=None)
    if not en_iyi:
        return None
    en_iyi_uzunluk = len(_paragraf_metni(en_iyi))
    if en_iyi_uzunluk < ASGARI_UZUNLUK:
        return None

    # Kademe kademe daha dar kapsayıcıya in
    while True:
        daha_dar = None
        for cocuk in en_iyi.find_all(["article", "main", "div", "section"], recursive=False):
            if len(_paragraf_metni(cocuk)) >= en_iyi_uzunluk * 0.88:
                daha_dar = cocuk
                break
        if daha_dar is None:
            break
        en_iyi = daha_dar
        en_iyi_uzunluk = len(_paragraf_metni(en_iyi))

    metin = _paragraf_metni(en_iyi)
    return metin.strip() if len(metin) >= ASGARI_UZUNLUK else None


from . import filtre


def _kucult(metin: str) -> str:
    """Türkçe İ ve I harflerini gözeterek küçültür."""
    return filtre.kucult(metin)


TURKCE_STOPWORDS = {
    "bir", "ve", "ile", "bu", "da", "de", "ne", "en", "icin", "için",
    "gibi", "daha", "kadar", "sonra", "once", "önce", "cok", "çok",
    "var", "yok", "her", "ise", "olan", "olarak", "diye", "son", "yeni",
    "ancak", "ayrıca", "ayrica", "bazi", "bazı", "tum", "tüm", "bunu",
    "buna", "bunun", "yada", "veya",
}


def _turkce_kok(kelime: str) -> str:
    """Türkçe kelimelerin yaygın çekim ve yapım eklerini temizleyerek kök/gövde tahmin eder."""
    k = _kucult(kelime)
    for ek in (
        "lerinden", "larindan", "lerinden", "larından",
        "lerinin", "larinin", "lerinin", "larının",
        "lerine", "larina", "lerine", "larına",
        "lerini", "larini", "lerini", "larını",
        "lerde", "larda", "lerden", "lardan",
        "leriyle", "lariyla", "leriyle", "larıyla",
        "sinden", "sindan", "sunden", "sundan",
        "sinde", "sinda", "sunde", "sunda",
        "sine", "sina", "sune", "suna",
        "sini", "sini", "sunu", "sünü",
        "inden", "indan", "unden", "undan",
        "lerin", "larin", "lerin", "ların",
        "nin", "nın", "nün", "nun",
        "den", "dan", "ten", "tan",
        "de", "da", "te", "ta",
        "ye", "ya", "yi", "yı", "yu", "yü",
        "in", "ın", "ün", "un",
        "e", "a", "i", "ı", "u", "ü",
        "ler", "lar", "lik", "lık", "luk", "lük",
        "siz", "sız", "suz", "süz",
        "yor", "di", "dı", "du", "dü", "ti", "tı", "tu", "tü",
        "miş", "mış", "muş", "müş", "ecek", "acak",
    ):
        if len(k) - len(ek) >= 3 and k.endswith(ek):
            k = k[:-len(ek)]
            break
    return k


def _baslikla_ilgili_mi(metin: str, baslik: str) -> bool:
    """
    Çektiğimiz metin gerçekten BU haberin metni mi?
    Ölçüt: başlıktaki anlamlı kelimelerin en az üçte biri metinde geçmeli.
    Türkçe eklemeli yapıyı (örn. 'motorine' -> 'motorin') ve 3 harfli kritik
    kelimeleri ('zam', 'ev', 'kat', 'arsa', 'kira') destekler.
    """
    if not baslik:
        return True

    govde = _kucult(metin)
    ham_kelimeler = re.findall(r"\w+", _kucult(baslik))
    kelimeler = [k for k in ham_kelimeler if len(k) >= 3 and k not in TURKCE_STOPWORDS]
    if len(kelimeler) < 2:
        return True

    govde_kelimeleri = set(re.findall(r"\w+", govde))
    govde_kokleri = {_turkce_kok(w) for w in govde_kelimeleri}

    eslesen = 0
    for k in kelimeler:
        kok = _turkce_kok(k)
        if (
            k in govde_kelimeleri
            or kok in govde_kelimeleri
            or kok in govde_kokleri
            or any(gw.startswith(kok) for gw in govde_kelimeleri if len(kok) >= 4)
            or any(k.startswith(gw) for gw in govde_kelimeleri if len(gw) >= 4)
        ):
            eslesen += 1

    return eslesen >= max(2, len(kelimeler) // 3)


def _capadan_topla(soup: BeautifulSoup, baslik: Optional[str] = None) -> Optional[str]:
    """
    Haberin kendi başlığını (h1/h2) çapa alıp gövdeyi bulur.
    _paragraflardan_topla yöntemi sayfanın altındaki yasal uyarı/feragatnameyi
    seçip alaka kapısından elendiğinde, bu yöntem başlığın hemen ardından gelen
    paragrafları toplayarak gövdeyi kurtarır.
    """
    h1 = soup.find(["h1", "h2"])
    if h1 is None:
        return None

    for p in h1.find_all_next("p"):
        metin_p = p.get_text(" ", strip=True)
        if len(metin_p) < 35:
            continue
        kutu = p.parent
        if kutu is None:
            return None
        metin = _paragraf_metni(kutu)
        if len(metin) < ASGARI_UZUNLUK and kutu.parent is not None:
            ustu = _paragraf_metni(kutu.parent)
            if len(ustu) > len(metin):
                metin = ustu
        return metin.strip() if len(metin) >= ASGARI_UZUNLUK else None
    return None


_KUYRUK_KESIN = re.compile(
    r"(sayfada yer alan bilgiler tavsiye niteli[gğ]i ta[sş][ıi]may[ıi]p"
    r"|yat[ıi]r[ıi]m dan[ıi][sş]manl[ıi][gğ][ıi] kapsam[ıi]nda de[gğ]ildir"
    r"|\bt[uü]m yorumlar\b|\byorum yaz\b|\bokur yorumlar[ıi]\b"
    r"|izinsiz ve kaynak g[oö]sterilmeden"
    # Ekonomim gövdesinin sonuna çerez bildirimi yapışıyordu (#509) ve modele
    # haber metni diye gidiyordu.
    r"|bu site[^.]{0,80}[çc]erez"
    r"|[çc]erez\s*\(?cookie\)?\s*kullan)",
    re.IGNORECASE,
)

_KUYRUK_ZAYIF = re.compile(
    r"(ilgili haberler|di[gğ]er haberler|bunlar da ilgin"
    r"|bizi takip edin|abone ol)",
    re.IGNORECASE,
)

_KUYRUK_ASGARI_KALAN = 300


def kuyrugu_kes(metin: str | None) -> str:
    """
    Gövdenin sonundaki okur yorumu / sayfa altı şablonunu ve yasal uyarıları atar.
    İki kademeli: kesin işaretler her yerde, zayıf işaretler yalnızca
    metnin son yarısında kesiyor.
    """
    m = (metin or "").strip()
    if len(m) < 400:
        return m

    adaylar = []
    e = _KUYRUK_KESIN.search(m)
    if e:
        adaylar.append(e)
    esik = int(len(m) * 0.55)
    for z in _KUYRUK_ZAYIF.finditer(m):
        if z.start() >= esik:
            adaylar.append(z)
            break
    if not adaylar:
        return m

    eslesme = min(adaylar, key=lambda x: x.start())
    kesilen = m[: eslesme.start()].strip()
    if len(kesilen) < _KUYRUK_ASGARI_KALAN:
        return m
    if len(m) - len(kesilen) > 50:
        log.info("gövde kuyruğu kesildi: %d karakter atıldı (%r)",
                 len(m) - len(kesilen), eslesme.group(0)[:40])
    return kesilen


def _aday_metin_dogrula(aday: Optional[str], baslik: Optional[str] = None) -> Optional[str]:
    if not aday or len(aday) < ASGARI_UZUNLUK:
        return None
    if baslik and not _baslikla_ilgili_mi(aday, baslik):
        return None
    kesilmis = kuyrugu_kes(aday)
    if len(kesilmis) < ASGARI_UZUNLUK:
        return None
    return re.sub(r"\s+", " ", kesilmis).strip()[:AZAMI_UZUNLUK]


def _corbadan_makale_metni(soup: BeautifulSoup, baslik: Optional[str] = None) -> Optional[str]:
    """JSON-LD'yi <script> temizlenmeden önce okur; yoksa paragraf/çapa ile çıkarır."""
    try:
        jl = _jsonld_articlebody(soup)
        if jl:
            if ("<" in jl and ">" in jl) or "&" in jl:
                jl = BeautifulSoup(html.unescape(jl), "html.parser").get_text(" ", strip=True)
            sonuc = _aday_metin_dogrula(jl, baslik)
            if sonuc:
                return sonuc
    except Exception as e:
        log.debug("JSON-LD çıkarıcı hatası: %s", e)

    for etiket in soup.find_all(GEREKSIZ_ETIKETLER):
        etiket.decompose()

    for uretici in (_paragraflardan_topla, _capadan_topla):
        try:
            sonuc = _aday_metin_dogrula(uretici(soup), baslik)
            if sonuc:
                return sonuc
        except Exception as e:
            log.debug("Gövde çıkarıcı hatası: %s", e)
    return None


def makale_metni_cek(link: str, baslik: Optional[str] = None, zaman_asimi: int = 15) -> Optional[str]:
    """
    Haber sayfasını indirip gövde metnini (makale metni) döner.
    Hata fırlatmaz, başaramazsa None döner.
    """
    resp = _sayfayi_getir(link, zaman_asimi)
    if resp is None:
        return None
    try:
        soup = BeautifulSoup(resp.content, "html.parser")
    except Exception as e:
        log.warning("Makale HTML ayrıştırılamadı (%s): %s", link, e)
        return None
    return _corbadan_makale_metni(soup, baslik)


def makale_ve_gorsel_cek(
    link: str, baslik: Optional[str] = None, zaman_asimi: int = 15,
) -> tuple[Optional[str], Optional[str]]:
    """Tek indirmeyle hem haber metnini hem kapak görselini çıkarır."""
    resp = _sayfayi_getir(link, zaman_asimi)
    if resp is None:
        return None, None
    etkin_url = getattr(resp, "url", None) or link
    try:
        soup = BeautifulSoup(resp.content, "html.parser")
    except Exception as e:
        log.warning("Makale HTML ayrıştırılamadı (%s): %s", link, e)
        return None, None
    gorseller = _corbadan_gorsel_adaylari(soup, etkin_url, azami=1)
    metin = _corbadan_makale_metni(soup, baslik)
    return metin, (gorseller[0] if gorseller else None)


YASAK_DESENLER = [
    "avatar", "author", "yazar", "logo", "banner_ad", "pixel",
    "tracker", "tracking", "spacer", "placeholder", "icon", ".svg", ".gif",
    "share-button", "default_image", "no-image", "-150x150", "-300x",
    "-thumb", "small_thumb", "widget", "advert/documents", "ilan.memurlar",
    "kamuilan", "documents", "tablo", "dilekce", "ahaber2.png", "logo-text",
    "/site/v2/i/", "channel_logo", "site_logo", "doubleclick", "googleads",
    "analytics", "facebook.com/tr", "1x1", "blank.",
]
YASAK_KONTEYNER = (
    "related", "benzer", "ilgili", "sidebar", "widget",
    "recommended", "tavsiye", "taboola", "outbrain", "comment", "yorum",
)


def _gecerli_url_mi(u: str) -> bool:
    if not u or not isinstance(u, str):
        return False
    u_low = u.lower().strip()
    if u_low.startswith(("data:", "javascript:", "mailto:", "about:")):
        return False
    if any(p in u_low for p in YASAK_DESENLER):
        return False
    return (
        u_low.startswith("http://")
        or u_low.startswith("https://")
        or u_low.startswith("//")
        or u_low.startswith("/")
    )


def _temiz_url(u: str) -> str:
    """Thumbnail veya küçük boyut parametreli URL'leri orijinal tam boy HD görsele dönüştürür."""
    u = u.strip()
    if u.startswith("//"):
        u = "https:" + u
    if "donanimhaber.com" in u and "path=" in u:
        m = re.search(r"path=(https?://[^\&]+)", u)
        if m:
            u = m.group(1)
        u = re.sub(r"\d+x\d+_", "", u)
    # Anadolu Ajansı (AA) thumbs_ öneklerini kaldırarak ham 5K/4K görsele ulaş
    if "aa.com.tr" in u and "thumbs_" in u:
        u = re.sub(r"thumbs_[a-z0-9_]+_", "", u)
    # NTV / Milliyet / Hürriyet / Sözcü / Habertürk küçültme parametrelerini kaldır
    if any(d in u for d in ("ntv.com.tr", "hurriyet.com.tr", "milliyet.com.tr", "sozcu.com.tr", "haberturk.com")) and "?" in u:
        u = u.split("?")[0]
    # TRT boyut kalıplarını temizle / 1920x1080'e yükselt
    if "trt.com.tr" in u or "trthaber" in u:
        u = re.sub(r"_(?:640x360|800x450|1280x720)", "_1920x1080", u)
    # WordPress vb. thumbnail uzantılarını orijinaline çevir (örn: resim-300x200.jpg -> resim.jpg)
    u = re.sub(r"-\d{3,4}x\d{3,4}(\.[a-zA-Z]{3,4})$", r"\1", u)
    return u


def _en_buyuk_srcset(srcset_deger: str) -> Optional[str]:
    """srcset içinden genişlik tanımlayıcısına göre en yüksek çözünürlüklü URL'yi seçer."""
    en_iyi_u, en_iyi_skor = None, -1
    for parca in (srcset_deger or "").split(","):
        parca = parca.strip()
        if not parca:
            continue
        bolum = parca.split()
        aday_u = bolum[0]
        if not _gecerli_url_mi(aday_u):
            continue
        skor = 0
        if len(bolum) > 1:
            m_w = re.match(r"(\d+)[wx]", bolum[1].lower())
            if m_w:
                skor = int(m_w.group(1))
        if skor > en_iyi_skor:
            en_iyi_skor = skor
            en_iyi_u = aday_u
    return en_iyi_u


def _img_aday_urls(img_el) -> list[str]:
    """Tek `<img>` veya `<picture>` öğesinden kaliteli aday URL'leri çıkarır."""
    adaylar_raw: list[str] = []
    if img_el.parent and getattr(img_el.parent, "name", "") == "picture":
        for src_el in img_el.parent.find_all("source"):
            ss = src_el.get("srcset") or src_el.get("data-srcset") or ""
            en_buyuk = _en_buyuk_srcset(ss)
            if en_buyuk:
                adaylar_raw.append(en_buyuk)
    for attr in ("data-srcset", "srcset"):
        val = img_el.get(attr)
        if val:
            en_buyuk = _en_buyuk_srcset(val)
            if en_buyuk:
                adaylar_raw.append(en_buyuk)
    for attr in ("data-lazy-src", "data-src", "data-original", "data-url", "src"):
        val = img_el.get(attr)
        if val and _gecerli_url_mi(val):
            adaylar_raw.append(val)
    return adaylar_raw


def _ilgili_blokta_mi(el) -> bool:
    """`<a href="/haber-x"><figure><img>` gibi link kartlarını veya sidebar/related blokları reddeder."""
    a_ebeveyn = el.find_parent("a")
    if a_ebeveyn is not None:
        href = (a_ebeveyn.get("href") or "").strip().lower()
        if href and not href.startswith("#") and not re.search(r"\.(?:jpe?g|png|webp)(?:$|\?)", href):
            return True
    ebeveyn = el.parent
    derinlik = 0
    while ebeveyn is not None and derinlik < 7:
        if ebeveyn.name in ("aside", "footer", "nav"):
            return True
        attr = " ".join(list(ebeveyn.get("class") or []) + [str(ebeveyn.get("id") or "")]).lower()
        if attr and any(k in attr for k in YASAK_KONTEYNER):
            return True
        ebeveyn = ebeveyn.parent
        derinlik += 1
    return False


def _corbadan_gorsel_adaylari(soup: BeautifulSoup, link: str = "", azami: int = 8) -> list[str]:
    """Ayrıştırılmış HTML'den benzersiz, temiz görsel URL'lerini sıralı olarak toplar."""
    sonuc: list[str] = []
    gorulen: set[str] = set()

    def _anahtar(u: str) -> str:
        temiz = u.split("?", 1)[0].split("#", 1)[0].lower()
        return re.sub(r"-\d{3,4}x\d{3,4}(\.[a-z0-9]+)$", r"\1", temiz)

    def _ekle(ham_u: Optional[str]) -> bool:
        if len(sonuc) >= azami or not ham_u or not _gecerli_url_mi(ham_u):
            return False
        tam = urllib.parse.urljoin(link, ham_u.strip()) if link else ham_u.strip()
        temiz = _temiz_url(tam)
        anahtar = _anahtar(temiz)
        if not temiz or anahtar in gorulen:
            return False
        gorulen.add(anahtar)
        sonuc.append(temiz)
        return len(sonuc) >= azami

    # 1. JSON-LD Yapılandırılmış Veri (Article / NewsArticle)
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        text = script.string or script.text
        if not text:
            continue
        try:
            veri = json.loads(text)
        except Exception:
            continue
        adaylar = (
            veri.get("@graph") if isinstance(veri, dict) and "@graph" in veri
            else ([veri] if isinstance(veri, dict) else (veri if isinstance(veri, list) else []))
        )
        for aday in adaylar or []:
            if not isinstance(aday, dict):
                continue
            tip = str(aday.get("@type", "")).lower()
            if tip in ("organization", "newsmediaorganization", "website", "person", "breadcrumblist"):
                continue
            img = aday.get("image")
            if isinstance(img, str) and _ekle(img):
                return sonuc
            elif isinstance(img, dict) and _ekle(img.get("contentUrl") or img.get("url")):
                return sonuc
            elif isinstance(img, list):
                for eleman in img:
                    u = eleman if isinstance(eleman, str) else (eleman.get("contentUrl") or eleman.get("url") if isinstance(eleman, dict) else None)
                    if _ekle(u):
                        return sonuc

    # 2. Meta Etiketleri (OpenGraph, Twitter)
    for ozellik in ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src", "thumbnail"):
        etiket = (
            soup.find("meta", property=ozellik)
            or soup.find("meta", attrs={"name": ozellik})
            or soup.find("meta", attrs={"itemprop": "image"})
        )
        if etiket and etiket.get("content") and _ekle(etiket["content"]):
            return sonuc

    # 3. Makale Gövdesi Görselleri (related/aside/link kartları hariç)
    for secici in (
        "article .article-content img", ".news-content img", ".entry-content figure img",
        ".article-body figure img", ".post-content img", ".news-detail-image img",
        ".featured-image img", ".post-thumbnail img", "figure.wp-block-image img",
        "article figure img", "article img", "main figure img", "main img",
    ):
        for img_el in soup.select(secici):
            if _ilgili_blokta_mi(img_el):
                continue
            for src in _img_aday_urls(img_el):
                if _ekle(src):
                    return sonuc

    return sonuc


def haber_gorsel_adaylari_cek(link: str, zaman_asimi: int = 12, azami: int = 8) -> list[str]:
    """Haber sayfasındaki temiz ve benzersiz görsel aday URL'lerini sıralı liste olarak döner."""
    resp = _sayfayi_getir(link, zaman_asimi)
    if resp is None:
        return []
    try:
        soup = BeautifulSoup(resp.content, "html.parser")
    except Exception as e:
        log.warning("Haber sayfası ayrıştırılamadı (%s): %s", link, e)
        return []
    return _corbadan_gorsel_adaylari(soup, link, azami=azami)


def hd_gorsel_url_coz_listesi(u: str) -> list[str]:
    """CDN küçük thumbnail URL'lerinden 1080p/4K ham basın fotoğrafı adaylarını üretir."""
    if not u or not isinstance(u, str):
        return []
    u = u.strip()
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        return []

    adaylar: list[str] = []

    def _ekle(aday: str) -> None:
        if aday and aday not in adaylar:
            adaylar.append(aday)

    # 1. Anadolu Ajansı thumbs_ öneklerini temizle
    if "aa.com.tr" in u and "thumbs_" in u:
        _ekle(re.sub(r"thumbs_[a-z0-9_]+_", "", u))

    # 2. Büyük Türk haber sitelerinde kırpma sorgu parametrelerini kaldır
    if any(d in u for d in ("ntv.com.tr", "hurriyet.com.tr", "milliyet.com.tr", "sozcu.com.tr",
                            "haberturk.com", "cnnturk.com", "ekonomim.com", "dunya.com")) and "?" in u:
        _ekle(u.split("?", 1)[0])

    # 3. TRT Haber boyut kalıpları
    if "trt.com.tr" in u or "trthaber" in u:
        for kucuk in ("_640x360", "_800x450", "_1280x720"):
            if kucuk in u:
                _ekle(u.replace(kucuk, "_1920x1080"))
                _ekle(u.replace(kucuk, ""))

    # 4. WordPress boyut kırpıntıları (resim-300x200.jpg -> resim.jpg)
    wp_ham = re.sub(r"-\d{3,4}x\d{3,4}(\.[a-zA-Z]{3,4})$", r"\1", u)
    if wp_ham != u:
        _ekle(wp_ham)

    _ekle(u)
    return adaylar


def hd_gorsel_url_coz(url_veya_link: str) -> Optional[str]:
    """Herhangi bir görsel veya makale URL'sinden doğrudan en yüksek çözünürlüklü temiz görseli döner."""
    if not url_veya_link:
        return None
    u = url_veya_link.strip()
    if any(uz in u.lower().split("?", 1)[0] for uz in (".jpg", ".jpeg", ".png", ".webp")):
        liste = hd_gorsel_url_coz_listesi(_temiz_url(u))
        return liste[0] if liste else _temiz_url(u)
    og = og_gorseli_cek(u)
    if not og:
        return None
    liste = hd_gorsel_url_coz_listesi(og)
    return liste[0] if liste else og


def olay_baglami_cek(baslik: str, zaman_asimi: int = 10) -> Optional[str]:
    """Haber başlığından kritik arama veya görsel bağlamını çıkarır."""
    if not baslik:
        return None
    ham_kelimeler = re.findall(r"\w+", baslik)
    anlamlilar = [k for k in ham_kelimeler if len(k) >= 3 and _kucult(k) not in TURKCE_STOPWORDS]
    return " ".join(anlamlilar[:6]) if anlamlilar else None


_SOSYAL_KAYNAKLAR = (
    "instagram", "facebook", "tiktok", "twitter", "x.com",
    "youtube", "daily brief", "dailybrief", "edmyapigayrimenkul",
)

_SORGU_DURAK_KELIMELER = TURKCE_STOPWORDS | {
    "ilgili", "hakkında", "dev", "büyük", "flaş", "karar",
    "açıklama", "açıkladı", "duyurdu", "belli", "etti", "yaptı", "geldi",
    "gitti", "göre", "oldu", "ama", "işte", "neden", "nasıl",
}


def _sorgu_kelimeleri(baslik: str, ek_anahtarlar: Optional[list[str]] = None) -> str:
    """Başlık ve varsa özetteki ek özel adlardan temiz arama sorgusu kurar."""
    temiz = re.sub(r"['’`][a-zçğıöşüA-ZÇĞİÖŞÜ]+", "", baslik or "")
    temiz = re.sub(r"[^\w\sçğıöşüÇĞİÖŞÜ]", " ", temiz)
    kelimeler = [
        k for k in temiz.split()
        if len(k) >= 3 and _kucult(k) not in _SORGU_DURAK_KELIMELER
    ]
    ozeller = [k for k in kelimeler if k[:1].isupper()]
    diger = [k for k in kelimeler if not k[:1].isupper()]
    secilen: list[str] = []
    goruldu: set[str] = set()
    for k in (ozeller + diger)[:4]:
        kl = _kucult(k)
        if kl not in goruldu:
            goruldu.add(kl)
            secilen.append(k)
    for ek in (ek_anahtarlar or []):
        ek_t = re.sub(r"['’`]\w+", "", str(ek or "")).strip()
        if len(ek_t) >= 3 and _kucult(ek_t) not in goruldu:
            goruldu.add(_kucult(ek_t))
            secilen.append(ek_t)
            if len(secilen) >= 6:
                break
    return " ".join(secilen[:6])


def _google_news_basliklari(sorgu: str, zaman_asimi: int = 8) -> list[str]:
    """Google News TR RSS üzerinden olayı doğrulayan güncel Türk basını başlıklarını çeker."""
    if not sorgu or len(sorgu.strip()) < 4:
        return []
    try:
        import xml.etree.ElementTree as ET

        url = (
            "https://news.google.com/rss/search?q="
            + urllib.parse.quote(sorgu)
            + "&hl=tr&gl=TR&ceid=TR:tr"
        )
        res = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml"},
            timeout=zaman_asimi,
        )
        if res.status_code != 200 or not res.text:
            return []
        root = ET.fromstring(res.text)
    except Exception as e:
        log.debug("Google News RSS hatası (%s): %s", sorgu, e)
        return []

    cikti: list[str] = []
    gorulen_kaynak: set[str] = set()
    gorulen_baslik: set[str] = set()
    for item in root.findall(".//item")[:14]:
        bas = re.sub(r"\s+", " ", (item.findtext("title") or "")).strip()
        src_el = item.find("source")
        kaynak = (src_el.text or "").strip() if src_el is not None else ""
        if not bas:
            continue
        k_kucuk = kaynak.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()
        if any(s in k_kucuk for s in _SOSYAL_KAYNAKLAR):
            continue
        if kaynak and bas.endswith(f" - {kaynak}"):
            bas = bas[: -len(f" - {kaynak}")].strip()
        anahtar = _kucult(bas[:65])
        if anahtar in gorulen_baslik:
            continue
        if kaynak and k_kucuk in gorulen_kaynak:
            continue
        gorulen_baslik.add(anahtar)
        if kaynak:
            gorulen_kaynak.add(k_kucuk)
        cikti.append(f"- [{kaynak or 'Basın'}] {bas}")
        if len(cikti) >= 6:
            break
    return cikti


def basindan_teyit_basliklari(
    baslik: str,
    zaman_asimi: int = 10,
    ek_anahtarlar: Optional[list[str]] = None,
    test_izin: bool = False,
) -> Optional[str]:
    """Olayın güncel Türk basınındaki karşılığını Google News TR RSS (öncelikli) ve DuckDuckGo üzerinden tarar."""
    from . import config
    if (not test_izin and config.test_modu()) or not baslik or len(baslik.strip()) < 10:
        return None
    sorgu = _sorgu_kelimeleri(baslik, ek_anahtarlar=ek_anahtarlar)
    gn_satirlari = _google_news_basliklari(sorgu or baslik, zaman_asimi=min(zaman_asimi, 8))
    if gn_satirlari:
        return "\n".join(gn_satirlari)[:1800]

    try:
        res = requests.get(
            "https://duckduckgo.com/html/",
            params={"q": sorgu or baslik},
            headers={"User-Agent": USER_AGENT},
            timeout=zaman_asimi,
        )
        if res.status_code != 200:
            return None
        corba = BeautifulSoup(res.text, "html.parser")
        parcalar = [
            s.get_text(" ", strip=True)
            for s in corba.select(".result__snippet")[:5]
            if len(s.get_text(strip=True)) > 40
        ]
        if parcalar:
            toplam = " ".join(parcalar)
            return re.sub(r"\s+", " ", toplam).strip()[:1500]
    except Exception as e:
        log.debug("Basın teyidi çekilemedi (%s): %s", baslik, e)
    return None


def og_gorseli_cek(link: str, zaman_asimi: int = 15) -> Optional[str]:
    """
    Haber sayfasından en kaliteli görsel URL'ini döner:
    1. og:image / twitter:image
    2. schema.org JSON-LD 'image' alanı
    3. figure/article içi öne çıkan görsel
    Thumbnail ve küçültme parametrelerini otomatik temizler, HD orijinaline ulaşır.
    """
    resp = _sayfayi_getir(link, zaman_asimi)
    if resp is None:
        return None

    try:
        soup = BeautifulSoup(resp.content, "html.parser")
    except Exception:
        return None

    link = getattr(resp, "url", None) or link

    # 1. OpenGraph / Twitter meta
    for ozellik in ("og:image", "twitter:image", "twitter:image:src"):
        meta = soup.find("meta", property=ozellik) or soup.find("meta", attrs={"name": ozellik})
        if meta and meta.get("content"):
            u = meta["content"].strip()
            if _gecerli_url_mi(u):
                tam_u = urllib.parse.urljoin(link, u)
                return _temiz_url(tam_u)

    # 2. JSON-LD Image
    for etiket in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if not etiket.string:
            continue
        try:
            veri = json.loads(etiket.string)
            adaylar = veri.get("@graph") if isinstance(veri, dict) and "@graph" in veri else ([veri] if isinstance(veri, dict) else veri)
            for aday in (adaylar or []):
                if not isinstance(aday, dict):
                    continue
                tip = str(aday.get("@type", "")).lower()
                if tip in ("organization", "newsmediaorganization", "website", "person"):
                    continue
                img = aday.get("image")
                if isinstance(img, str) and _gecerli_url_mi(img):
                    return _temiz_url(urllib.parse.urljoin(link, img))
                elif isinstance(img, dict) and img.get("url") and _gecerli_url_mi(img["url"]):
                    return _temiz_url(urllib.parse.urljoin(link, img["url"]))
                elif isinstance(img, list) and len(img) > 0:
                    for eleman in img:
                        if isinstance(eleman, str) and _gecerli_url_mi(eleman):
                            return _temiz_url(urllib.parse.urljoin(link, eleman))
        except Exception:
            continue

    # 3. Makale içi görsel
    for secici in ("article img", ".post-content img", ".entry-content img", "figure img", "main figure img"):
        img = soup.select_one(secici)
        if img:
            src = img.get("src") or img.get("data-src") or ""
            if _gecerli_url_mi(src):
                return _temiz_url(urllib.parse.urljoin(link, src))

    return None


def tum_gorselleri_cek(link: str, zaman_asimi: int = 15) -> List[str]:
    """
    Haber sayfasındaki tüm geçerli içerik görsellerini sıralı ve tekil liste olarak döner.
    Web sitesi makalesi ve alternatif slayt görselleri için kullanılır.
    Reklam, sayaç, 1x1 piksel ve ikonları eler.
    """
    resp = _sayfayi_getir(link, zaman_asimi)
    if resp is None:
        return []

    try:
        soup = BeautifulSoup(resp.content, "html.parser")
    except Exception:
        return []

    gorseller: List[str] = []
    gorulen: set[str] = set()

    def _ekle(raw_url: str):
        if not raw_url or not _gecerli_url_mi(raw_url):
            return
        u = _temiz_url(urllib.parse.urljoin(link, raw_url.strip()))
        if u not in gorulen:
            gorulen.add(u)
            gorseller.append(u)

    # 1. OpenGraph / Twitter meta
    for ozellik in ("og:image", "twitter:image", "twitter:image:src"):
        meta = soup.find("meta", property=ozellik) or soup.find("meta", attrs={"name": ozellik})
        if meta and meta.get("content"):
            _ekle(meta["content"])

    # 2. JSON-LD Images
    for etiket in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if not etiket.string:
            continue
        try:
            veri = json.loads(etiket.string)
            if isinstance(veri, dict):
                g = veri.get("image")
                if isinstance(g, str):
                    _ekle(g)
                elif isinstance(g, dict) and g.get("url"):
                    _ekle(g["url"])
                elif isinstance(g, list):
                    for item in g:
                        if isinstance(item, str):
                            _ekle(item)
                        elif isinstance(item, dict) and item.get("url"):
                            _ekle(item["url"])
        except Exception:
            continue

    # 3. Makale içi img etiketleri
    for secici in ("article img", ".content img", ".post-content img", ".entry-content img", "figure img", "main img"):
        for img in soup.select(secici):
            src = img.get("src") or img.get("data-src") or img.get("data-original")
            if src:
                _ekle(src)

    return gorseller
