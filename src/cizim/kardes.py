"""
src/cizim/kardes.py — Kardeş haber eşleştirme ve alternatif basın fotoğrafları.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from .. import db, secim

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


_GENEL_OZEL_HARIC = {
    "bakan", "bakani", "bakanı", "bakandan", "bakanin", "bakanın", "bakanligi", "bakanlığı",
    "baskan", "baskani", "başkanı", "baskanligi", "başkanlığı", "cumhurbaskani", "cumhurbaşkanı",
    "yardimcisi", "yardımcısı", "maliye", "hazine", "ekonomi", "piyasa", "plan", "plani", "planı",
    "yili", "yılı", "yilinda", "yılında", "turkiye", "türkiye", "turk", "türk",
    "ocak", "subat", "şubat", "mart", "nisan", "mayis", "mayıs", "haziran",
    "temmuz", "agustos", "ağustos", "eylul", "eylül", "ekim", "kasim", "kasım", "aralik", "aralık",
    "yapay", "zeka", "zekâ", "dijital", "kuresel", "küresel", "dunya", "dünya",
    "son", "dakika", "flas", "flaş", "acil", "ozel", "özel", "buyuk", "büyük",
    "kritik", "onemli", "önemli", "haber", "haberi", "post", "gazete", "gazetesi",
    "tv", "analiz", "analizi", "rapor", "raporu", "ekonomisi", "sektorel", "sektörel",
}


def _baslik_kaynak_temizle(baslik: str) -> str:
    """Başlık sonundaki yayıncı/kaynak kuyruğunu ('— Kaynak', '| Kaynak', '- Kaynak') temizler."""
    metin = (baslik or "").strip()
    if not metin:
        return ""
    metin = re.sub(r"\s+(?:—|–|\|)\s+.+$", "", metin).strip()
    metin = re.sub(r"\s+-\s+[^-]{2,60}$", "", metin).strip()
    return metin


def konu_imzasi(baslik: str) -> Tuple[set[str], set[str]]:
    """Tekrar denetimi ve kardeş haber eşleştirmesi için anahtar kelimeler ve isimler."""
    kelimeler, isimler = secim.konu_imzasi(_baslik_kaynak_temizle(baslik))
    temiz_kelimeler = {k for k in kelimeler if k not in ETKISIZ_KELIMELER and k not in _GENEL_OZEL_HARIC and not k.isdigit()}
    temiz_isimler = {i for i in isimler if i not in ETKISIZ_KELIMELER and i not in _GENEL_OZEL_HARIC}
    return temiz_kelimeler, temiz_isimler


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
        elif ozet_dahil and ortak_b >= 2:
            o2 = str(_al(r, ozet_col, ""))[:360]
            kt2, it2 = konu_imzasi(f"{b2} {o2}")
            ortak_t = len(ko1 & kt2)
            kesisim_t = bool(io1 & it2)
            if ortak_t >= 3 and kesisim_t:
                eslesme_puani = ortak_t + 2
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


from .kardes_foto import _haber_gorseli_alternatifi, _kaynak_adi_linkten, canli_kardes_linkler  # noqa: E402,F401
