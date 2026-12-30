"""
src/fetch_stock.py — Pexels API ile Telifsiz Emlak & Mimari Stok Görsel Motoru

Instabot mimarisiyle hizalandı:
- Önce dikey (portrait) ara; <3 sonuç varsa genel yüksek çözünürlüklü havuzu da tara
- 4:5 orana yakınlık + çözünürlük puanlaması (`_aday_puani`)
- `original` -> `large2x` -> `portrait` -> `large` master URL önceliği
- Her adayda `gorsel_kalite_denetle`, dHash tekrar koruması ve haber bandı denetimi
"""

from __future__ import annotations

import hashlib
import io
import json as _json
import logging
from pathlib import Path
from typing import Optional

import requests
from PIL import Image, ImageOps

from . import config

log = logging.getLogger(__name__)

API_URL = "https://api.pexels.com/v1/search"
TIMEOUT = 25

VARSAYILAN_TERIMLER = {
    "TAPU_VE_HUKUK": "legal document contract signing real estate deed",
    "ARSA_VE_IMAR": "land plot field agriculture real estate construction plan",
    "KIRACI_VE_EV_SAHIBI": "modern apartment interior keys house rent",
    "KONUT_FINANSMANI": "real estate investment modern villa currency",
    "KENTSEL_DONUSUM": "modern urban architecture building construction",
    "SEKTOREL_HABER_VE_ANALIZ": "real estate architecture land modern villa building",
    "HABER": "real estate architecture land modern villa property",
    "S1": "legal document deed real estate notary",
    "S2": "modern apartment keys rent house interior",
    "S3": "land field plot aerial real estate architecture",
    "S4": "modern real estate architecture villa luxury house",
}


def _aday_puani(foto: dict) -> int:
    """4:5 dikey orana yakın ve yüksek çözünürlüklü fotoğrafları ödüllendirir."""
    genislik, yukseklik = int(foto.get("width") or 0), int(foto.get("height") or 0)
    if genislik == 0 and yukseklik == 0:
        return 0
    if (genislik < 1000 and yukseklik < 1000) or min(genislik, yukseklik) < 550:
        return -1
    oran = genislik / yukseklik
    sapma = abs(oran - 0.8)
    puan = max(0, int(40 - sapma * 50))
    puan += min(30, (genislik * yukseklik) // 1_000_000)
    return puan


def _pexels_sorgula(headers: dict, sorgu: str, dikey: bool, per_page: int = 15) -> list[dict]:
    params = {"query": sorgu, "per_page": per_page, "locale": "en-US"}
    if dikey:
        params["orientation"] = "portrait"
    try:
        resp = requests.get(API_URL, headers=headers, params=params, timeout=TIMEOUT)
        if resp.status_code == 200:
            return resp.json().get("photos", []) or []
        log.warning("Pexels API yanıt vermedi [%d]: %s", resp.status_code, resp.text[:120])
    except Exception as e:
        log.warning("Pexels arama hatası (%s, dikey=%s): %s", sorgu, dikey, e)
    return []


def stok_fotografi_ara(
    sorgu: str,
    kategori_kodu: Optional[str] = None,
    cikti_yolu: Optional[Path] = None,
    tohum: Optional[str] = None,
) -> Optional[Path]:
    """Pexels API'den puanlanmış ve kalite denetimli telifsiz fotoğraf arar ve diske kaydeder."""
    api_key = config.env_al("PEXELS_API_KEY")
    if not api_key:
        log.warning("PEXELS_API_KEY bulunamadı, stok görsel arama atlanıyor.")
        return None

    arama_metni = (sorgu or "").strip()
    if not arama_metni:
        arama_metni = VARSAYILAN_TERIMLER.get(kategori_kodu or "", "real estate architecture land property")
    elif len(arama_metni.split()) < 3 and kategori_kodu in VARSAYILAN_TERIMLER:
        arama_metni = f"{arama_metni} {VARSAYILAN_TERIMLER[kategori_kodu]}"

    headers = {"Authorization": api_key}
    try:
        photos = _pexels_sorgula(headers, arama_metni, dikey=True, per_page=15)
        if len(photos) < 3:
            gorulen_ids = {p.get("id") for p in photos}
            for f in _pexels_sorgula(headers, arama_metni, dikey=False, per_page=15):
                if f.get("id") not in gorulen_ids:
                    photos.append(f)
                    gorulen_ids.add(f.get("id"))
        if not photos:
            photos = _pexels_sorgula(headers, "residential building exterior architecture", dikey=True, per_page=15)
        if not photos:
            log.info("Pexels'te uygun fotoğraf bulunamadı.")
            return None

        from . import db, gorsel_kalite
        try:
            son = _json.loads(db.ayar_oku("son_pexels") or "[]")
        except (TypeError, ValueError):
            son = []

        puanli: list[tuple[int, dict]] = []
        for p in photos:
            sk = _aday_puani(p)
            if sk >= 0:
                puanli.append((sk, p))
        if not puanli:
            log.info("Pexels adayları boyut eşiğini geçemedi: %s", arama_metni)
            return None

        puanli.sort(key=lambda x: (x[1].get("id") in son, -x[0]))
        en_iyi_adaylar = [p for _, p in puanli]
        ust_havuz = en_iyi_adaylar[: min(len(en_iyi_adaylar), 6)]
        bas_idx = int(hashlib.md5(str(tohum or arama_metni).encode("utf-8")).hexdigest(), 16) % len(ust_havuz) if tohum else 0
        sirali_adaylar = ust_havuz[bas_idx:] + ust_havuz[:bas_idx] + en_iyi_adaylar[len(ust_havuz):]

        for secilen in sirali_adaylar:
            src_dict = secilen.get("src", {}) or {}
            foto_url = src_dict.get("original") or src_dict.get("large2x") or src_dict.get("portrait") or src_dict.get("large")
            if not foto_url:
                continue

            f_resp = requests.get(foto_url, timeout=TIMEOUT)
            if f_resp.status_code != 200 or len(f_resp.content) <= 5000:
                continue

            boyut_kb = len(f_resp.content) / 1024.0
            img = Image.open(io.BytesIO(f_resp.content))
            img = ImageOps.exif_transpose(img).convert("RGB")

            kaliteli, sebep = gorsel_kalite.gorsel_kalite_denetle(img, dosya_boyutu_kb=boyut_kb)
            if not kaliteli:
                log.info("Pexels adayı #%s kalite filtresine takıldı: %s", secilen.get("id"), sebep)
                continue

            h = gorsel_kalite.dhash_hesapla(img)
            if h and db.gorsel_hash_benzer_mi(h, esik=6, gun_siniri=45):
                log.info("Pexels fotoğrafı #%s son 45 günde kullanılmış benzer görselle eşleşti, sıradaki deneniyor.", secilen.get("id"))
                continue

            hedef_p = Path(cikti_yolu) if cikti_yolu is not None else config.yol_al(f"data/output/pexels_{secilen.get('id', 'stock')}.jpg")
            hedef_p.parent.mkdir(parents=True, exist_ok=True)
            img.save(hedef_p, "JPEG", quality=92)

            if h:
                db.gorsel_hash_ekle(h, kaynak="pexels", ref_id=str(secilen.get("id")))
            try:
                db.ayar_yaz("son_pexels", _json.dumps(([i for i in son if i != secilen.get("id")] + [secilen.get("id")])[-40:]))
            except Exception:
                pass

            log.info("Pexels stok fotoğrafı indirildi: %s (%dx%d, dHash: %s)", hedef_p.name, img.width, img.height, h)
            return hedef_p
    except Exception as e:
        log.warning("Pexels fotoğraf indirme hatası: %s", e)

    return None
