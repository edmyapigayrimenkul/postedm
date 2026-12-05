"""
src/cizim/haber_arka_plan.py — Haber Arka Plan Fotoğrafı Çekme, Önbellekleme ve Kilitleme
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageOps

from .. import config, db
from .stok import _foto_indir_veya_ac
from .kardes import _haber_gorseli_alternatifi, kardes_linkler

log = logging.getLogger(__name__)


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


def _aday_havuzu_indir(link: str, kaynak: str, azami: int = 5, imzalar: Optional[set] = None) -> List[Dict[str, Any]]:
    from .. import fetch_article, gorsel_kalite
    urller = fetch_article.haber_gorsel_adaylari_cek(link, azami=azami + 2) if hasattr(fetch_article, "haber_gorsel_adaylari_cek") else []
    if not urller:
        og = fetch_article.og_gorseli_cek(link)
        urller = [og] if og else (fetch_article.tum_gorselleri_cek(link) or [])[:azami]
    havuz: List[Dict[str, Any]] = []
    ilk_yedek: Optional[Dict[str, Any]] = None
    gorulen = imzalar if imzalar is not None else set()
    for u in urller:
        if len(havuz) >= azami:
            break
        foto = _foto_indir_veya_ac(u)
        if not foto:
            continue
        if ilk_yedek is None and foto.width >= 200 and foto.height >= 200:
            ilk_yedek = {"foto": foto, "kaynak": kaynak, "url": u, "alan": foto.width * foto.height}
        kaliteli, _ = gorsel_kalite.gorsel_kalite_denetle(foto)
        if not kaliteli:
            continue
        imza = foto.convert("L").resize((16, 16)).tobytes()
        if imza in gorulen:
            continue
        gorulen.add(imza)
        havuz.append({"foto": foto, "kaynak": kaynak, "url": u, "alan": foto.width * foto.height})
    if not havuz and ilk_yedek is not None:
        havuz.append(ilk_yedek)
    return havuz


def _ai_editor_en_iyi_gorsel(haber: Dict[str, Any], link: str) -> Optional[Image.Image]:
    """Çoklu aday arasından AI Foto Editörü (Gemini 3.8 Flash) ile en temiz kapağı seçer."""
    from .. import gorsel_denetim, gorsel_kalite
    from . import kardes_foto
    imzalar: set = set()
    birincil = _aday_havuzu_indir(link, str(haber.get("kaynak") or "Haber"), azami=5, imzalar=imzalar)
    baslik = str(haber.get("manset") or haber.get("orijinal_baslik") or "")
    konu = str(haber.get("gorsel_konu") or haber.get("gorsel_arama_ingilizce") or "")
    baglam = str(haber.get("gorsel_baglam") or haber.get("spot") or haber.get("orijinal_ozet") or "")
    kategori = str(haber.get("kategori") or "")
    vision_acik = bool(config.ayar_al("gorsel.vision_denetim", True))

    if not vision_acik:
        secilen = max(birincil, key=lambda a: a["alan"], default=None)
        if secilen:
            haber["gorsel_url"] = secilen["url"]
            return gorsel_kalite.kristal_netlestir(secilen["foto"])
        return None

    karar = gorsel_denetim.en_iyi_gorseli_sec(birincil, baslik=baslik, konu=konu, baglam=baglam, kategori=kategori, ayarlar=config.AYARLAR) if birincil else None
    if birincil and karar is None:
        sec = max(birincil, key=lambda a: a["alan"])
        haber["gorsel_url"] = sec["url"]
        return gorsel_kalite.kristal_netlestir(sec["foto"])

    yedek = None
    hayatta: List[Dict[str, Any]] = []
    if karar:
        sid, sp = karar.get("en_iyi_id", -1), int(karar.get("en_iyi_puan") or 0)
        if isinstance(sid, int) and 0 <= sid < len(birincil):
            sec = birincil[sid]
            if sp >= 7 and sec["foto"].width >= 1000:
                haber["gorsel_url"] = sec["url"]
                _odak_otomatik_uygula(haber, karar.get("odak_x_yuzde"))
                return gorsel_kalite.kristal_netlestir(sec["foto"])
            if sp >= 6:
                yedek = (sec, karar.get("odak_x_yuzde"))
        degs = {d.get("id"): d for d in (karar.get("degerlendirmeler") or []) if isinstance(d, dict)}
        for idx, a in enumerate(birincil):
            d = degs.get(idx)
            if d and not d.get("yazili_banner_mi") and d.get("konu_uygun_mu", True) and int(d.get("puan") or 0) >= 5:
                hayatta.append(a)

    # 2. Aşama: Kardeş kaynaklardan tarama
    birlesik = list(hayatta)
    k_sayac = 0
    for kl in list(kardes_linkler(None, haber, azami=3)) + list(kardes_foto.canli_kardes_linkler(baslik, haric_link=link, azami=3)):
        if kl == link or len(birlesik) >= 6:
            continue
        k_aday = _aday_havuzu_indir(kl, kardes_foto._kaynak_adi_linkten(kl), azami=2, imzalar=imzalar)
        if k_aday:
            birlesik.extend(k_aday[: max(1, 6 - len(birlesik))])
            k_sayac += len(k_aday)

    if k_sayac == 0:
        if yedek:
            haber["gorsel_url"] = yedek[0]["url"]
            _odak_otomatik_uygula(haber, yedek[1])
            return gorsel_kalite.kristal_netlestir(yedek[0]["foto"])
        return None

    karar2 = gorsel_denetim.en_iyi_gorseli_sec(birlesik[:6], baslik=baslik, konu=konu, baglam=baglam, kategori=kategori, ayarlar=config.AYARLAR)
    if karar2 is None:
        sec = max(birlesik, key=lambda a: a["alan"])
        haber["gorsel_url"] = sec["url"]
        return gorsel_kalite.kristal_netlestir(sec["foto"])
    sid2, sp2 = karar2.get("en_iyi_id", -1), int(karar2.get("en_iyi_puan") or 0)
    if isinstance(sid2, int) and 0 <= sid2 < len(birlesik) and sp2 >= 5:
        kaz = birlesik[sid2]
        haber["gorsel_url"] = kaz["url"]
        if kaz["kaynak"] != str(haber.get("kaynak") or ""):
            haber["foto_atif"] = kaz["kaynak"]
        _odak_otomatik_uygula(haber, karar2.get("odak_x_yuzde"))
        return gorsel_kalite.kristal_netlestir(kaz["foto"])
    return None


def _haber_arkaplan_hazirla(
    haber: Dict[str, Any],
    foto_yolu: Optional[Path | str] = None,
    cikti_yolu: Optional[Path] = None,
) -> Optional[Image.Image]:
    """Haber için en yüksek kalitede arka plan fotoğrafını temin eder ve kilitler."""
    bg_img: Optional[Image.Image] = None

    # 1.0. Önceden belirlenmiş/önbelleğe alınmış fotoğraf veya haberin orijinal görseli
    secilen_fp = foto_yolu or haber.get("foto_yolu") or haber.get("gorsel_yolu") or haber.get("gorsel_url")
    if secilen_fp:
        try:
            foto_ham = _foto_indir_veya_ac(str(secilen_fp))
            if foto_ham:
                from .. import gorsel_kalite
                bg_img = gorsel_kalite.kristal_netlestir(foto_ham)
                try:
                    c_dir = cikti_yolu.parent if cikti_yolu else config.yol_al("data/output/gonderiler")
                    c_dir.mkdir(parents=True, exist_ok=True)
                    h_id = haber.get("id") or os.getpid()
                    cache_p = c_dir / f"haber_foto_{h_id}.jpg"
                    if not cache_p.exists():
                        bg_img.save(cache_p, "JPEG", quality=95)
                    haber["foto_yolu"] = str(cache_p)
                    haber["gorsel_yolu"] = str(cache_p)
                except Exception as ce:
                    log.debug("Haber görseli diske sabitlenemedi: %s", ce)
                log.info("Haberin orijinal görseli başarıyla yüklendi ve kilitlendi: %s", str(secilen_fp)[:60])
        except Exception as pe:
            log.warning("Haber görseli açılamadı (%s): %s", secilen_fp, pe)

    # 1.1. Görsel bulunamadıysa AI Foto Editörü + orijinal makale linkinden çoklu aday seçimi
    if not bg_img:
        makale_link = haber.get("orijinal_url") or haber.get("link") or haber.get("url")
        if makale_link and str(makale_link).startswith("http"):
            try:
                bg_img = _ai_editor_en_iyi_gorsel(haber, str(makale_link))
            except Exception as oe:
                log.debug("Orijinal web linkinden görsel seçilemedi: %s", oe)

    # 1.2. Kardeş haber görsel havuzu
    if not bg_img:
        try:
            sira = int(haber.get("foto_sira") or 0)
            alt_foto, alt_kaynak = _haber_gorseli_alternatifi(haber, sira=sira)
            if alt_foto:
                bg_img = alt_foto
                if alt_kaynak:
                    haber["foto_atif"] = alt_kaynak
                log.info("Kardeş haber havuzundan HD görsel kullanılıyor (%s).", alt_kaynak)
        except Exception as ke:
            log.debug("Kardeş haber havuzu hatası: %s", ke)

    # 1.3. Pexels API'den emlak stok görseli ara
    if not bg_img:
        try:
            from .. import fetch_stock, gorsel_kalite
            kat = haber.get("kategori") or haber.get("kategori_kodu") or "SEKTOREL_HABER_VE_ANALIZ"
            # 1. Öncelik: LLM tarafından üretilen özel İngilizce görsel arama terimi
            detay = haber.get("detay_metni")
            arama_sorgu = None
            if isinstance(detay, str):
                try:
                    arama_sorgu = json.loads(detay).get("gorsel_arama_ingilizce")
                except Exception:
                    pass
            elif isinstance(detay, dict):
                arama_sorgu = detay.get("gorsel_arama_ingilizce")
            if not arama_sorgu:
                arama_sorgu = haber.get("gorsel_arama_ingilizce")

            if not arama_sorgu:
                baslik_ham = (haber.get("orijinal_baslik") or haber.get("manset") or haber.get("baslik") or "").lower()
                if any(w in baslik_ham for w in ("arsa", "arazi", "tarla", "parsel", "hazine", "milli emlak", "çatalca", "silivri")):
                    arama_sorgu = "real estate land field plot aerial"
                elif any(w in baslik_ham for w in ("kira", "kiracı", "tahliye", "ev sahibi", "daire", "konut")):
                    arama_sorgu = "modern apartment house keys interior real estate"
                elif any(w in baslik_ham for w in ("toki", "sosyal konut", "inşaat", "şantiye", "proje", "kentsel dönüşüm")):
                    arama_sorgu = "modern residential buildings construction architecture"
                else:
                    arama_sorgu = "modern luxury architecture real estate villa"
            stok_p = fetch_stock.stok_fotografi_ara(arama_sorgu, kategori_kodu=kat)
            if stok_p and stok_p.exists():
                stok_img = ImageOps.exif_transpose(Image.open(stok_p)).convert("RGB")
                bg_img = gorsel_kalite.kristal_netlestir(stok_img)
                haber["foto_yolu"] = str(stok_p)
                haber["gorsel_yolu"] = str(stok_p)
        except Exception as se:
            log.warning("Stok fotoğraf aranamadı: %s", se)

    return bg_img
