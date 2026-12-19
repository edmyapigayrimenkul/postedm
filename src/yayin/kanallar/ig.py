"""Instagram besleme gönderisi: carousel (tek sayfa ise tekil resim). Reels seçiliyse bu kanal çalışmaz (bkz. reels.py)."""

from __future__ import annotations

import html as html_lib
import logging

from ... import instagram
from ..baglam import YayinBaglami
from ..ilerleme import Ilerleme
from ..sonuc import HATA, YAYINDA, KanalSonucu

log = logging.getLogger(__name__)

KANAL = "instagram"


def yayinla(b: YayinBaglami, ilerleme: Ilerleme) -> KanalSonucu:
    ilerleme.bildir(KANAL, "⏳ Yükleniyor...")
    s = KanalSonucu(KANAL, etiket="❌ Hata")
    try:
        if hasattr(instagram, "_hata_notu_temizle"):
            instagram._hata_notu_temizle()
        gorseller_ig = b.public_urller
        if not gorseller_ig:
            s.ekle("📸 <b>Instagram:</b> Görsel CDN'e yüklenemedi (herkese açık URL yok) ✗", HATA)
            ilerleme.bildir(KANAL, s.etiket, increment=True)
            return s
        if b.tek_sayfa:
            p_id = instagram.tekil_gorsel_yayinla(gorseller_ig[0], b.caption)
            etiket = "Instagram (Tekil Resim)"
        else:
            p_id = instagram.carousel_yayinla(gorseller_ig, b.caption)
            etiket = "Instagram (Carousel)"
        s.kimlik = p_id
        if p_id:
            if hasattr(instagram, "_hata_notu_temizle"):
                instagram._hata_notu_temizle()
            s.ekle(f"📸 <b>{etiket}:</b> Paylaşıldı ✓", YAYINDA)
        else:
            neden = instagram.son_hata_nedeni(temizle=True) if hasattr(instagram, "son_hata_nedeni") else ""
            metin = f"📸 <b>Instagram:</b> Hata ({html_lib.escape(neden)}) ✗" if neden else "📸 <b>Instagram:</b> Hata oluştu ✗"
            s.ekle(metin, HATA)
    except Exception as yayin_hatasi:  # noqa: BLE001
        log.warning("Instagram yayını hatası: %s", yayin_hatasi)
        s.ekle(f"📸 <b>Instagram:</b> Hata ({yayin_hatasi}) ✗", HATA)
    if s.kimlik:
        s.etiket = "✅ Yayında"
    ilerleme.bildir(KANAL, s.etiket, increment=True)
    return s
