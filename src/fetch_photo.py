"""
fetch_photo.py — Wikimedia Commons'tan ticari kullanıma açık kişi/kurum portreleri çeker.

Yalnızca kişi/kurum aramaları için kullanılır (`gorsel_ozne_tipi != "olay"`).
Genel olay/konu aramaları alakasız arşiv gravürleri getireceği için burada yapılmaz.
"""

from __future__ import annotations

import io
import logging
import re
import threading
import time
from typing import Optional

import requests
from PIL import Image, ImageOps

from . import config

log = logging.getLogger(__name__)

API = "https://commons.wikimedia.org/w/api.php"
BASLIKLAR = {
    "User-Agent": (
        "postedm/1.0 "
        "(https://github.com/edmyapigayrimenkul/postedm; "
        "EDM gayrimenkul haber botu)"
    ),
    "Accept": "application/json",
}

_ISTEKLER_ARASI_SANIYE = 1.2
_son_istek = 0.0
_kilit = threading.Lock()

UYGUN_LISANSLAR = ("public domain", "cc0", "cc by", "cc-by", "pd-", "attribution")
YASAK_PARCALAR = ("nc", "non-commercial", "noncommercial", "nd", "no derivative")
ASGARI_GENISLIK = 1200
ASGARI_YUKSEKLIK = 900
AZAMI_AYNI_KISI = 3

ISTENMEYEN = (
    "signature", "imza", "logo", "coat of arms", "seal", "stamp",
    "banner", "flag", "map", "chart", "graph", "diagram", "cartoon",
    "caricature", "statue", "monument", "grave", "yearbook", "school",
    "child", "young", "baby", "wax", "museum", "poster", "book cover",
    "protest sign", "graffiti", "mural", "sticker", "situation on",
    "offensive", "territorial", "areas of control", "timeline",
    "infographic", "election results", "order of battle", "casualties",
    "deployment", "government of", "structure", "organigram", "org chart",
    "hierarchy", "flowchart", "schematic", "family tree", "list of", "coat of",
)

TEK_KISI = (
    "official portrait", "portrait", "resmi portre", "headshot",
    "speech", "press conference", "interview",
)
COK_KISI = (
    " and ", " with ", " meets", "meeting", "summit", "delegation",
    "ceremony", "signing", "group photo", "handshake", "visit to",
    "receives", "welcomes", "bilateral",
)


def _nazik_bekle() -> None:
    global _son_istek
    with _kilit:
        gecen = time.monotonic() - _son_istek
        if gecen < _ISTEKLER_ARASI_SANIYE:
            time.sleep(_ISTEKLER_ARASI_SANIYE - gecen)
        _son_istek = time.monotonic()


def _istek(url: str, parametreler: Optional[dict] = None, deneme: int = 3):
    for sira in range(1, deneme + 1):
        _nazik_bekle()
        cevap = requests.get(url, params=parametreler, headers=BASLIKLAR, timeout=25)
        if cevap.status_code == 429:
            time.sleep(3 * sira)
            continue
        cevap.raise_for_status()
        return cevap
    raise RuntimeError("Wikimedia ısrarla 429 döndürüyor")


def _metni_temizle(ham: str) -> str:
    return re.sub(r"<[^>]+>", "", ham or "").strip()


def _lisans_uygun_mu(lisans: str) -> bool:
    l = (lisans or "").lower()
    parcalar = re.split(r"[\s\-]+", l)
    if any(y in parcalar for y in ("nc", "nd")):
        return False
    if any(y in l for y in ("non-commercial", "noncommercial", "no derivative")):
        return False
    return any(iyi in l for iyi in UYGUN_LISANSLAR)


def _sadelestir(metin: str) -> str:
    esler = str.maketrans("ğĞüÜşŞıİöÖçÇâÂîÎûÛ", "gGuUsSiIoOcCaAiIuU")
    return metin.translate(esler).casefold()


def _isim_tutuyor_mu(baslik: str, konu: str) -> bool:
    parcalar = [p for p in konu.split() if len(p) > 2]
    if len(parcalar) < 2:
        return True
    return _sadelestir(parcalar[-1]) in _sadelestir(baslik)


def _aday_puani(baslik: str, genislik: int, yukseklik: int, konu: str = "", baglam: str = "") -> int:
    b = baslik.lower()
    if any(kotu in b for kotu in ISTENMEYEN):
        return -1
    if konu and not _isim_tutuyor_mu(baslik, konu):
        return -1

    puan = 0
    if baglam:
        _b = _sadelestir(baslik)
        for kelime in _sadelestir(baglam).split():
            if len(kelime) >= 4 and kelime in _b:
                puan += 45

    puan += sum(35 for iyi in TEK_KISI if iyi in b)
    puan -= sum(30 for kotu in COK_KISI if kotu in b)

    if konu:
        kelimeler = baslik.replace("_", " ").split()
        isim_ciftleri = sum(
            1 for i in range(len(kelimeler) - 1)
            if kelimeler[i][:1].isupper() and kelimeler[i + 1][:1].isupper()
            and len(kelimeler[i]) > 2 and len(kelimeler[i + 1]) > 2
        )
        if isim_ciftleri >= 3:
            puan -= 25

    yillar = [int(y) for y in re.findall(r"(19\d{2}|20\d{2})", baslik)]
    if yillar:
        en_yeni = max(yillar)
        if en_yeni >= 2020:
            puan += 40
        elif en_yeni >= 2015:
            puan += 25
        elif en_yeni >= 2005:
            puan += 5
        else:
            puan -= 30

    if genislik >= 2000:
        puan += 15
    elif genislik >= 1000:
        puan += 10

    if yukseklik and genislik:
        oran = yukseklik / genislik
        if 0.9 <= oran <= 1.6:
            puan += 10
    return puan


def aday_listesi_ara(konu: str, aday_sayisi: int = 20, baglam: str = "") -> list[dict]:
    konu = (konu or "").strip()
    if not konu or config.test_modu():
        return []
    if len(konu.split()) == 1 and konu.isupper():
        log.info("kısaltma Commons'a sorulmuyor: %s", konu)
        return []

    parametreler = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"filetype:bitmap {konu}",
        "gsrnamespace": "6",
        "gsrlimit": str(aday_sayisi),
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata",
        "iiurlwidth": "2000",
    }
    try:
        veri = _istek(API, parametreler).json()
    except Exception as e:
        log.warning("Commons araması başarısız (%s): %s", konu, e)
        return []

    sayfalar = (veri.get("query", {}) or {}).get("pages") or {}
    adaylar = []
    for sayfa in sayfalar.values():
        bilgi = (sayfa.get("imageinfo") or [{}])[0]
        meta = bilgi.get("extmetadata") or {}

        def al(ad: str) -> str:
            return _metni_temizle((meta.get(ad) or {}).get("value", ""))

        lisans = al("LicenseShortName") or al("License")
        if not _lisans_uygun_mu(lisans):
            continue
        genislik = bilgi.get("width") or 0
        yukseklik = bilgi.get("height") or 0
        if genislik < ASGARI_GENISLIK or yukseklik < ASGARI_YUKSEKLIK:
            continue
        url = bilgi.get("url") or bilgi.get("thumburl")
        if not url:
            continue
        baslik = (sayfa.get("title") or "")[5:]
        puan = _aday_puani(baslik, genislik, yukseklik, konu, baglam)
        if puan < 0:
            continue
        adaylar.append({
            "url": url,
            "lisans": lisans,
            "sanatci": al("Artist")[:80],
            "baslik": baslik,
            "genislik": genislik,
            "yukseklik": yukseklik,
            "puan": puan,
        })

    adaylar.sort(key=lambda a: a["puan"], reverse=True)
    return adaylar


def fotografi_indir(kayit: dict) -> Optional[Image.Image]:
    """Fotoğrafı indirir, kalite denetiminden geçirir ve ham RGB döner (keskinleştirme yapılmaz)."""
    if config.test_modu():
        return None
    try:
        from . import gorsel_kalite
        cevap = _istek(kayit["url"])
        ham_boyut_kb = len(cevap.content) / 1024.0
        foto = Image.open(io.BytesIO(cevap.content))
        foto = ImageOps.exif_transpose(foto).convert("RGB")
        kaliteli, sebep = gorsel_kalite.gorsel_kalite_denetle(foto, dosya_boyutu_kb=ham_boyut_kb)
        if not kaliteli:
            log.info("Commons adayı kalite filtresine takıldı (%s): %s", kayit.get("baslik"), sebep)
            return None
        return foto
    except Exception as e:
        log.warning("Commons fotoğrafı indirilemedi (%s): %s", kayit.get("baslik"), e)
        return None


def atif_metni(kayit: dict) -> str:
    parcalar = [kayit.get("baslik", "").rsplit(".", 1)[0]]
    if kayit.get("sanatci"):
        parcalar.append(kayit["sanatci"])
    if kayit.get("lisans"):
        parcalar.append(kayit["lisans"])
    return "Foto: " + " / ".join(p for p in parcalar if p) + " (Wikimedia Commons)"


def konu_icin_fotograf(
    konu: str,
    atlanacak: int = 0,
    baglam: str = "",
) -> Optional[tuple[Image.Image, dict]]:
    adaylar = aday_listesi_ara(konu, baglam=baglam)
    if not adaylar or atlanacak >= min(len(adaylar), AZAMI_AYNI_KISI):
        return None
    for i in range(atlanacak, min(len(adaylar), AZAMI_AYNI_KISI)):
        gorsel = fotografi_indir(adaylar[i])
        if gorsel is not None:
            return gorsel, adaylar[i]
    return None
