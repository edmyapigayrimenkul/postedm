"""
src/cizim/haber_arka_plan.py — Haber Arka Plan Fotoğrafı Çekme, AI Foto Editörü ve Kardeş Kaynak Havuzu
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageOps

from .. import config, db
from .kardes import _haber_gorseli_alternatifi, kardes_linkler
from .stok import _foto_indir_veya_ac

log = logging.getLogger(__name__)

_STOK_ANAHTAR_SORGULAR = (
    (("arsa", "arazi", "tarla", "parsel", "hazine", "milli emlak", "çatalca", "silivri"), "real estate land field plot aerial"),
    (("kira", "kiracı", "tahliye", "ev sahibi", "daire", "konut"), "modern apartment house keys interior real estate"),
    (("toki", "sosyal konut", "inşaat", "şantiye", "proje", "kentsel dönüşüm"), "modern residential buildings construction architecture"),
)


def _odak_otomatik_uygula(haber: Dict[str, Any], odak_x: Any) -> None:
    if odak_x is None or haber.get("_manuel_odak") or str(haber.get("odak_kilitli") or "0") == "1":
        return
    try:
        temiz = max(0, min(100, int(odak_x)))
    except (TypeError, ValueError):
        return
    haber["odak_x_yuzde"] = temiz
    if haber.get("id"):
        try:
            db.odak_kaydet(int(haber["id"]), temiz, kilitle=False)
        except Exception:
            pass


def _aday_havuzu_indir(link: str, kaynak: str, azami: int = 5, imzalar: Optional[set] = None, ekstra_urller: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    from .. import fetch_article, gorsel_kalite
    urller = [u for u in (ekstra_urller or []) if u and str(u).startswith("http")]
    urller = list(dict.fromkeys(urller))
    sayfa_aday = fetch_article.haber_gorsel_adaylari_cek(link, azami=azami + 2) if hasattr(fetch_article, "haber_gorsel_adaylari_cek") else []
    if not sayfa_aday:
        og = fetch_article.og_gorseli_cek(link)
        sayfa_aday = [og] if og else (fetch_article.tum_gorselleri_cek(link) or [])[:azami]
    for u in sayfa_aday:
        if u and u not in urller:
            urller.append(u)
    havuz: List[Dict[str, Any]] = []
    gorulen = imzalar if imzalar is not None else set()
    for u in urller:
        if len(havuz) >= azami:
            break
        foto = _foto_indir_veya_ac(u)
        if not foto or not gorsel_kalite.gorsel_kalite_denetle(foto, dosya_boyutu_kb=float(foto.info.get("dosya_boyutu_kb") or 0.0))[0]:
            continue
        imza = foto.convert("L").resize((16, 16)).tobytes()
        if imza in gorulen:
            continue
        gorulen.add(imza)
        havuz.append({"foto": foto, "kaynak": kaynak, "url": u, "alan": foto.width * foto.height})
    return havuz


def _haber_sonuc_uygula(haber: Dict[str, Any], aday: Dict[str, Any], birincil_kaynak: str, odak_x: Any = None) -> Image.Image:
    haber["gorsel_url"] = aday["url"]
    if aday.get("kaynak") and aday["kaynak"] != birincil_kaynak:
        haber["gorsel_kaynagi"] = "kardes_haber"
        haber["foto_atif"] = aday["kaynak"]
    else:
        haber["gorsel_kaynagi"] = "haber"
    if odak_x is not None:
        _odak_otomatik_uygula(haber, odak_x)
    return aday["foto"]


def _ai_editor_en_iyi_gorsel(haber: Dict[str, Any], link: str) -> Optional[Image.Image]:
    """Çoklu aday arasından AI Foto Editörü ile en temiz, bannersız, keskin kapağı seçer (ham RGB döner)."""
    from .. import gorsel_denetim, gorsel_kalite
    from . import kardes_foto

    imzalar: set = set()
    ilk_url = str(haber.get("gorsel_url") or "").strip()
    birincil_kaynak = str(haber.get("kaynak") or "Haber")
    birincil = _aday_havuzu_indir(link, birincil_kaynak, azami=5, imzalar=imzalar, ekstra_urller=[ilk_url] if ilk_url.startswith("http") else None)
    baslik = str(haber.get("manset") or haber.get("orijinal_baslik") or "")
    v_kw = dict(
        baslik=baslik,
        konu=str(haber.get("gorsel_konu") or haber.get("gorsel_arama_ingilizce") or ""),
        baglam=str(haber.get("gorsel_baglam") or haber.get("spot") or haber.get("orijinal_ozet") or ""),
        ozne_tipi=str(haber.get("gorsel_ozne_tipi") or ""),
        kategori=str(haber.get("kategori") or ""),
        ayarlar=config.AYARLAR,
    )
    skor = lambda a: (0 if gorsel_kalite.yapay_buyutme_suphesi(a["foto"]) else 1, a["alan"])
    if not bool(config.ayar_al("gorsel.vision_denetim", True)):
        return _haber_sonuc_uygula(haber, max(birincil, key=skor), birincil_kaynak) if birincil else None

    karar = gorsel_denetim.en_iyi_gorseli_sec(birincil, **v_kw) if birincil else None
    if birincil and karar is None:
        return _haber_sonuc_uygula(haber, max(birincil, key=skor), birincil_kaynak)

    yedek, hayatta, birincil_yapay = None, [], False
    if karar:
        sid, sp = karar.get("en_iyi_id", -1), int(karar.get("en_iyi_puan") or 0)
        if isinstance(sid, int) and 0 <= sid < len(birincil):
            sec = birincil[sid]
            if sp >= 7 and sec["foto"].width >= 1200 and not gorsel_kalite.yapay_buyutme_suphesi(sec["foto"]):
                return _haber_sonuc_uygula(haber, sec, birincil_kaynak, karar.get("odak_x_yuzde"))
            if gorsel_kalite.yapay_buyutme_suphesi(sec["foto"]):
                birincil_yapay = True
                log.info("Birincil adayda yapay büyütme şüphesi (%dx%d) — kardeş kaynak aranıyor", sec["foto"].width, sec["foto"].height)
            if sp >= 6:
                yedek = (sec, karar.get("odak_x_yuzde"))
        degs = {d.get("id"): d for d in (karar.get("degerlendirmeler") or []) if isinstance(d, dict)}
        hayatta = [a for idx, a in enumerate(birincil) if (d := degs.get(idx)) and not d.get("yazili_banner_mi") and d.get("konu_uygun_mu", True) and int(d.get("puan") or 0) >= 5]

    birlesik, k_sayac = list(hayatta), 0
    db_kardesler = list(kardes_linkler(None, haber, azami=3))
    for kl in db_kardesler:
        if kl != link and len(birlesik) < 6:
            ek = _aday_havuzu_indir(kl, kardes_foto._kaynak_adi_linkten(kl), azami=2, imzalar=imzalar)[: max(1, 6 - len(birlesik))]
            birlesik.extend(ek); k_sayac += len(ek)
    if k_sayac == 0 and (karar is None or karar.get("en_iyi_id", -1) == -1 or birincil_yapay or yedek is None):
        for kl in kardes_foto.canli_kardes_linkler(baslik, haric_link=link, azami=3):
            if kl not in db_kardesler and kl != link and len(birlesik) < 6:
                ek = _aday_havuzu_indir(kl, kardes_foto._kaynak_adi_linkten(kl), azami=2, imzalar=imzalar)[: max(1, 6 - len(birlesik))]
                birlesik.extend(ek); k_sayac += len(ek)

    if k_sayac == 0:
        return _haber_sonuc_uygula(haber, yedek[0], birincil_kaynak, yedek[1]) if yedek else None

    temiz = [a for a in birlesik if not gorsel_kalite.yapay_buyutme_suphesi(a["foto"])]
    secim_havuzu = (temiz or birlesik)[:6]
    karar2 = gorsel_denetim.en_iyi_gorseli_sec(secim_havuzu, **v_kw)
    if karar2 is None:
        return _haber_sonuc_uygula(haber, yedek[0], birincil_kaynak, yedek[1]) if yedek else None
    sid2, sp2 = karar2.get("en_iyi_id", -1), int(karar2.get("en_iyi_puan") or 0)
    if isinstance(sid2, int) and 0 <= sid2 < len(secim_havuzu) and sp2 >= 5:
        return _haber_sonuc_uygula(haber, secim_havuzu[sid2], birincil_kaynak, karar2.get("odak_x_yuzde"))
    return _haber_sonuc_uygula(haber, yedek[0], birincil_kaynak, yedek[1]) if yedek else None


def _haber_arkaplan_hazirla(haber: Dict[str, Any], foto_yolu: Optional[Path | str] = None, cikti_yolu: Optional[Path] = None) -> Optional[Image.Image]:
    """Haber için en yüksek kalitede ham arka plan fotoğrafını temin eder (tek geçişli netleştirme çizimde)."""
    bg_img: Optional[Image.Image] = None
    makale_link = haber.get("orijinal_url") or haber.get("link") or haber.get("url")
    secilen_fp = foto_yolu or haber.get("foto_yolu") or haber.get("gorsel_yolu")
    if secilen_fp:
        try:
            bg_img = _foto_indir_veya_ac(str(secilen_fp))
        except Exception as pe:
            log.warning("Haber görseli açılamadı (%s): %s", secilen_fp, pe)

    if not bg_img and makale_link and str(makale_link).startswith("http"):
        try:
            bg_img = _ai_editor_en_iyi_gorsel(haber, str(makale_link))
        except Exception as oe:
            log.debug("Orijinal web linkinden görsel seçilemedi: %s", oe)

    if not bg_img:
        try:
            alt_foto, alt_kaynak = _haber_gorseli_alternatifi(haber, sira=int(haber.get("foto_sira") or 0))
            if alt_foto:
                bg_img = alt_foto
                haber["gorsel_kaynagi"] = "kardes_haber"
                if alt_kaynak:
                    haber["foto_atif"] = alt_kaynak
        except Exception as ke:
            log.debug("Kardeş haber havuzu hatası: %s", ke)

    if not bg_img:
        try:
            from .. import fetch_stock
            kat = haber.get("kategori") or haber.get("kategori_kodu") or "SEKTOREL_HABER_VE_ANALIZ"
            detay = haber.get("detay_metni")
            try:
                detay_d = json.loads(detay) if isinstance(detay, str) else (detay if isinstance(detay, dict) else {})
            except Exception:
                detay_d = {}
            arama_sorgu = detay_d.get("gorsel_arama_ingilizce") or haber.get("gorsel_arama_ingilizce")
            if not arama_sorgu:
                baslik_ham = (haber.get("orijinal_baslik") or haber.get("manset") or haber.get("baslik") or "").lower()
                arama_sorgu = next((q for kws, q in _STOK_ANAHTAR_SORGULAR if any(w in baslik_ham for w in kws)), "modern luxury architecture real estate villa")
            stok_p = fetch_stock.stok_fotografi_ara(arama_sorgu, kategori_kodu=kat)
            if stok_p and stok_p.exists():
                bg_img = ImageOps.exif_transpose(Image.open(stok_p)).convert("RGB")
                haber["foto_yolu"] = haber["gorsel_yolu"] = str(stok_p)
                haber["gorsel_kaynagi"] = "pexels"
        except Exception as se:
            log.warning("Stok fotoğraf aranamadı: %s", se)

    if bg_img is not None:
        try:
            c_dir = cikti_yolu.parent if cikti_yolu else config.yol_al("data/output/gonderiler")
            c_dir.mkdir(parents=True, exist_ok=True)
            cache_p = c_dir / f"haber_foto_{haber.get('id') or os.getpid()}.jpg"
            if not cache_p.exists():
                bg_img.save(cache_p, "JPEG", quality=95)
            haber["foto_yolu"] = haber["gorsel_yolu"] = str(cache_p)
        except Exception as ce:
            log.debug("Haber görseli diske sabitlenemedi: %s", ce)
    return bg_img
