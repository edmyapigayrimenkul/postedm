"""
src/cizim/kardes_foto.py — Kardeş haberler ve alternatif basın fotoğrafları araması.
"""

from __future__ import annotations

import logging
import re
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup
from PIL import Image

from .. import config
from . import kardes, stok

log = logging.getLogger(__name__)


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
                if any(alan in href.lower() for alan in kardes.HABER_ALAN_ADLARI):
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


def _kaliteli_indir(url: str) -> Optional[Image.Image]:
    from .. import fetch_article, gorsel_kalite
    adaylar = fetch_article.hd_gorsel_url_coz_listesi(url) if str(url or "").startswith("http") else [url]
    for u in (adaylar or [url]):
        foto = stok._foto_indir_veya_ac(u)
        if not foto:
            continue
        kaliteli, _ = gorsel_kalite.gorsel_kalite_denetle(foto, dosya_boyutu_kb=float(foto.info.get("dosya_boyutu_kb") or 0.0))
        if kaliteli:
            # Ham RGB döner; tek geçişli netleştirme yalnız fotograftan_arkaplan içinde yapılır.
            return foto
    return None


def _haber_gorseli_alternatifi(
    haber: Dict[str, Any],
    con=None,
    sira: int = 0,
) -> Tuple[Optional[Image.Image], Optional[str]]:
    """'Başka fotoğraf' ve basın görseli katmanı için kardeş haber / alternatif basın fotoğrafı."""
    from .. import fetch_article
    ana_link = str(haber.get("orijinal_url") or haber.get("link") or haber.get("url") or "").strip()
    baslik = haber.get("orijinal_baslik") or haber.get("baslik") or haber.get("manset") or ""

    aday_linkler: List[str] = []
    for l in kardes.kardes_linkler(con, haber, azami=5):
        if l != ana_link and l not in aday_linkler:
            aday_linkler.append(l)
    for l in canli_kardes_linkler(baslik, haric_link=ana_link, azami=5):
        if l != ana_link and l not in aday_linkler:
            aday_linkler.append(l)

    for link in aday_linkler[max(0, sira):]:
        try:
            urller = (
                fetch_article.haber_gorsel_adaylari_cek(link, azami=4)
                if hasattr(fetch_article, "haber_gorsel_adaylari_cek")
                else []
            )
            if not urller:
                tek = fetch_article.og_gorseli_cek(link) or ((fetch_article.tum_gorselleri_cek(link) or [None])[0])
                urller = [tek] if tek else []
            for url in urller:
                net = _kaliteli_indir(url)
                if net:
                    return net, _kaynak_adi_linkten(link)
        except Exception as e:
            log.debug("Kardeş görsel çekilemedi (%s): %s", link, e)

    if ana_link.startswith("http"):
        try:
            tum = (
                fetch_article.haber_gorsel_adaylari_cek(ana_link, azami=6)
                if hasattr(fetch_article, "haber_gorsel_adaylari_cek")
                else (fetch_article.tum_gorselleri_cek(ana_link) or [])
            )
            for url in tum[1 + max(0, sira):]:
                net = _kaliteli_indir(url)
                if net:
                    return net, None
        except Exception as e:
            log.debug("Ana sayfa alternatif görsel hatası: %s", e)
    return None, None
