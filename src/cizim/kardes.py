"""
src/cizim/kardes.py — Kardeş haber eşleştirme ve alternatif basın fotoğrafları.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup
from PIL import Image

from .. import config, db
from . import stok

log = logging.getLogger(__name__)

HABER_ALAN_ADLARI = (
    "emlakkulisi.com", "trthaber.com", "aa.com.tr", "ekonomim.com", "dunya.com",
    "haberturk.com", "bloomberght.com", "cnnturk.com", "milliyet.com.tr", "sabah.com.tr",
    "ntv.com.tr", "hurriyet.com.tr", "sozcu.com.tr", "cumhuriyet.com.tr", "t24.com.tr",
    "turkiyegazetesi.com.tr", "haberler.com", "ensonhaber.com",
)

ETKISIZ_KELIMELER = {
    "icin", "olan", "gibi", "kadar", "sonra", "once", "veya", "gore",
    "biri", "yeni", "daha", "cok", "bazi", "tum", "her", "ile", "ve",
    "bir", "bu", "su", "o", "da", "de", "ta", "te", "mi", "mu", "mu",
}


def konu_imzasi(baslik: str) -> Tuple[set[str], set[str]]:
    """Tekrar denetimi ve kardeş haber eşleştirmesi için anahtar kelimeler ve isimler."""
    kelimeler = set()
    for ham in (baslik or "").lower().replace("'", " ").split():
        temiz = "".join(k for k in ham if k.isalnum())
        if len(temiz) >= 4 and temiz not in ETKISIZ_KELIMELER:
            kelimeler.add(temiz)

    isimler = set()
    for ham in (baslik or "").replace("'", " ").split():
        temiz = "".join(k for k in ham if k.isalnum())
        if len(temiz) >= 4 and temiz[:1].isupper() and temiz.lower() not in ETKISIZ_KELIMELER:
            isimler.add(temiz.lower())
    return kelimeler, isimler


def _kardes_kayit_sorgula(
    con,
    haber: Dict[str, Any],
    azami: int,
    ozet_dahil: bool = False,
) -> List[Dict[str, Any]]:
    baslik = haber.get("orijinal_baslik") or haber.get("baslik") or haber.get("manset") or ""
    if not baslik:
        return []
    k1, i1 = konu_imzasi(baslik)
    ozet_ham = str(haber.get("orijinal_ozet") or haber.get("ozet_orj") or haber.get("spot") or "").strip()
    ko1, io1 = konu_imzasi(f"{baslik} {ozet_ham[:360]}") if (ozet_dahil and ozet_ham) else (k1, i1)
    if len(ko1) < 2:
        return []
    haber_id = haber.get("id") or 0

    sutunlar = set()
    try:
        bilgi = con.execute("PRAGMA table_info(haberler)").fetchall()
        for b in bilgi:
            sutunlar.add(b[1] if isinstance(b, (tuple, list)) else b["name"])
    except Exception:
        pass
    baslik_col = "orijinal_baslik" if "orijinal_baslik" in sutunlar else ("baslik" if "baslik" in sutunlar else "orijinal_baslik")
    url_col = "orijinal_url" if "orijinal_url" in sutunlar else ("link" if "link" in sutunlar else "orijinal_url")
    foto_col = "gorsel_url" if "gorsel_url" in sutunlar else ("foto_url" if "foto_url" in sutunlar else "gorsel_url")
    ozet_col = "orijinal_ozet" if "orijinal_ozet" in sutunlar else ("ozet_orj" if "ozet_orj" in sutunlar else None)
    kaynak_col = "kaynak" if "kaynak" in sutunlar else None
    agirlik_col = "agirlik" if "agirlik" in sutunlar else None
    makale_col = "makale_metni" if "makale_metni" in sutunlar else None
    tarih_filtre = "eklenme_tarihi > datetime('now', '-3 days')" if "eklenme_tarihi" in sutunlar else "1=1"

    secim_sutunlari = ["id", baslik_col, url_col, foto_col]
    for col in (ozet_col, kaynak_col, agirlik_col, makale_col):
        if col and col not in secim_sutunlari:
            secim_sutunlari.append(col)

    satirlar = con.execute(
        f"""SELECT {', '.join(secim_sutunlari)} FROM haberler
           WHERE id != ? AND COALESCE({url_col}, '') != ''
             AND {tarih_filtre}""",
        (haber_id,),
    ).fetchall()

    def _al(row, ad: Optional[str], varsayilan: Any = ""):
        if not ad or ad not in secim_sutunlari:
            return varsayilan
        if isinstance(row, dict) or hasattr(row, "keys"):
            v = row[ad]
            return varsayilan if v is None else v
        v = row[secim_sutunlari.index(ad)]
        return varsayilan if v is None else v

    esler: List[Tuple[int, Dict[str, Any]]] = []
    for r in satirlar:
        b2 = str(_al(r, baslik_col, ""))
        link = str(_al(r, url_col, ""))
        foto_url = str(_al(r, foto_col, ""))
        if not link or not link.startswith("http"):
            continue
        k2, i2 = konu_imzasi(b2)
        ortak_b = len(k1 & k2)
        kesisim_b = bool(i1 & i2)
        eslesme_puani = 0
        if ortak_b >= 3 or (ortak_b >= 2 and kesisim_b):
            eslesme_puani = ortak_b + (2 if kesisim_b else 0)
        elif ozet_dahil:
            o2 = str(_al(r, ozet_col, ""))[:360]
            kt2, it2 = konu_imzasi(f"{b2} {o2}")
            ortak_t = len(ko1 & kt2)
            kesisim_t = bool(io1 & it2)
            if ortak_b >= 2 and kesisim_b:
                eslesme_puani = ortak_t + 2
            elif kesisim_t and ortak_b >= 1 and ortak_t >= 3:
                eslesme_puani = ortak_t
        if eslesme_puani <= 0:
            continue

        kayit = {
            "id": _al(r, "id", 0),
            "baslik": b2,
            "orijinal_baslik": b2,
            "link": link,
            "orijinal_url": link,
            "foto_url": foto_url,
            "orijinal_ozet": str(_al(r, ozet_col, "")),
            "kaynak": str(_al(r, kaynak_col, "")),
            "agirlik": int(_al(r, agirlik_col, 7) or 7),
            "makale_metni": str(_al(r, makale_col, "")),
        }
        esler.append((eslesme_puani + (1 if foto_url else 0), kayit))

    esler.sort(key=lambda x: -x[0])
    return [kayit for _, kayit in esler][:azami]


def kardes_kayitlar(
    con,
    haber: Dict[str, Any],
    azami: int = 4,
    ozet_dahil: bool = False,
) -> List[Dict[str, Any]]:
    """Aynı olayı işleyen kardeş haber kayıtlarını (kaynak, özet, makale, link) döndürür."""
    try:
        if con is not None:
            return _kardes_kayit_sorgula(con, haber, azami, ozet_dahil=ozet_dahil)
        with db._baglanti_al() as yeni_con:
            return _kardes_kayit_sorgula(yeni_con, haber, azami, ozet_dahil=ozet_dahil)
    except Exception as e:
        log.debug("Kardeş haber sorgusu: %s", e)
        return []


def kardes_linkler(con, haber: Dict[str, Any], azami: int = 4) -> List[str]:
    """Aynı olayı işleyen veritabanındaki kardeş haber linklerini toplar."""
    return [k["link"] for k in kardes_kayitlar(con, haber, azami=azami, ozet_dahil=False) if k.get("link")]


def canli_kardes_linkler(baslik: str, haric_link: str = "", azami: int = 5) -> List[str]:
    """Aynı haberin diğer Türk haber sitelerindeki sayfalarını canlı arar."""
    if not baslik or config.test_modu():
        return []
    q = re.sub(r"['\"«»“”‘’:,!?()\[\]\-_/\\.]", " ", baslik)
    kelimeler = [k for k in q.split() if len(k) > 2]
    if not kelimeler:
        return []
    sorgu = " ".join(kelimeler[:6])
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36"}
    bulunanlar: List[str] = []
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": sorgu}, headers=headers, timeout=8)
        if r.status_code == 200:
            corba = BeautifulSoup(r.text, "html.parser")
            for a in corba.select(".result__title a"):
                href = (a.get("href") or "").strip()
                m = re.search(r"uddg=([^&]+)", href)
                if m:
                    href = urllib.parse.unquote(m.group(1))
                if not href.startswith("http") or href == haric_link or href in bulunanlar:
                    continue
                if any(alan in href.lower() for alan in HABER_ALAN_ADLARI):
                    bulunanlar.append(href)
                    if len(bulunanlar) >= azami:
                        break
    except Exception as e:
        log.debug("Canlı kardeş haber arama hatası: %s", e)
    return bulunanlar


def _kaynak_adi_linkten(link: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/:]+)", link or "")
    if not m:
        return "Basın Kaynağı"
    alan = m.group(1).lower()
    harita = {
        "emlakkulisi.com": "Emlakkulisi", "trthaber.com": "TRT Haber", "aa.com.tr": "Anadolu Ajansı",
        "ekonomim.com": "Ekonomim", "dunya.com": "Dünya", "haberturk.com": "Habertürk",
        "bloomberght.com": "Bloomberg HT", "cnnturk.com": "CNN Türk", "milliyet.com.tr": "Milliyet",
        "sabah.com.tr": "Sabah", "ntv.com.tr": "NTV", "hurriyet.com.tr": "Hürriyet",
    }
    for k, v in harita.items():
        if k in alan:
            return v
    return alan.split(".")[0].capitalize()


def _haber_gorseli_alternatifi(
    haber: Dict[str, Any],
    con=None,
    sira: int = 0,
) -> Tuple[Optional[Image.Image], Optional[str]]:
    """'Başka fotoğraf' ve basın görseli katmanı için kardeş haber / alternatif basın fotoğrafı."""
    from .. import fetch_article, gorsel_kalite
    ana_link = str(haber.get("orijinal_url") or haber.get("link") or haber.get("url") or "").strip()
    baslik = haber.get("orijinal_baslik") or haber.get("baslik") or haber.get("manset") or ""

    aday_linkler: List[str] = []
    for l in kardes_linkler(con, haber, azami=5):
        if l != ana_link and l not in aday_linkler:
            aday_linkler.append(l)
    for l in canli_kardes_linkler(baslik, haric_link=ana_link, azami=5):
        if l != ana_link and l not in aday_linkler:
            aday_linkler.append(l)

    # Kardeş haberlerden sira'dan başlayarak kaliteli HD basın görseli dene
    for link in aday_linkler[max(0, sira):]:
        try:
            url = fetch_article.og_gorseli_cek(link) or ((fetch_article.tum_gorselleri_cek(link) or [None])[0])
            if url:
                foto = stok._foto_indir_veya_ac(url)
                if foto:
                    kaliteli, _ = gorsel_kalite.gorsel_kalite_denetle(foto)
                    if kaliteli:
                        return gorsel_kalite.kristal_netlestir(foto), _kaynak_adi_linkten(link)
        except Exception as e:
            log.debug("Kardeş görsel çekilemedi (%s): %s", link, e)

    # Haberin kendi sayfasındaki diğer gövde fotoğrafları (og:image dışındakiler)
    if ana_link.startswith("http"):
        try:
            tum = fetch_article.tum_gorselleri_cek(ana_link) or []
            for url in tum[1 + max(0, sira):]:
                foto = stok._foto_indir_veya_ac(url)
                if foto:
                    kaliteli, _ = gorsel_kalite.gorsel_kalite_denetle(foto)
                    if kaliteli:
                        return gorsel_kalite.kristal_netlestir(foto), None
        except Exception as e:
            log.debug("Ana sayfa alternatif görsel hatası: %s", e)
    return None, None
