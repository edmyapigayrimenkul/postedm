"""
src/telegram/akislar/makale_teyit.py — Haber üretiminde tam metin ve çoklu kaynak teyit hazırlığı.

Katman 4 (akış yardımcısı): `uretim.haberden_icerik_hazirla` tarafından kullanılır.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from ... import fetch_article, generate_text


def makale_ve_brief_hazirla(haber: Dict[str, Any], brief: Dict[str, Any]) -> Optional[str]:
    """Haber metnini çeker, çoklu ajans/basın teyidini ekler ve brief'i günceller."""
    makale = fetch_article.kuyrugu_kes(haber.get("makale_metni"))
    url = str(haber.get("orijinal_url") or "")
    if len(makale) < fetch_article.ASGARI_UZUNLUK and url.startswith("http"):
        makale = fetch_article.kuyrugu_kes(
            fetch_article.makale_metni_cek(url, haber.get("orijinal_baslik", ""))
        )

    baslik_ham = haber.get("orijinal_baslik") or ""
    kaynak_ham = haber.get("kaynak") or ""
    if baslik_ham and (makale or haber.get("id") is not None):
        zengin_makale = generate_text._makaleye_teyit_ekle(
            baslik=baslik_ham,
            ozet=str(haber.get("orijinal_ozet") or ""),
            makale=makale or "",
            kaynak=kaynak_ham,
            haber_id=haber.get("id"),
        )
    else:
        zengin_makale = None

    etkin_makale = zengin_makale or makale
    if len(etkin_makale) >= fetch_article.ASGARI_UZUNLUK:
        brief["_makale"] = etkin_makale[:fetch_article.AZAMI_UZUNLUK]
    if baslik_ham:
        brief["baslik"] = baslik_ham
    if kaynak_ham:
        brief["kaynak"] = kaynak_ham
    return zengin_makale
