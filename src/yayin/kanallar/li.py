"""LinkedIn: görsel dosyalarıyla kurumsal metin (yalnız LINKEDIN_ACCESS_TOKEN tanımlıysa)."""

from __future__ import annotations

import logging
from pathlib import Path

from ... import linkedin
from ..baglam import YayinBaglami
from ..ilerleme import Ilerleme
from ..sonuc import HATA, YAYINDA, KanalSonucu

log = logging.getLogger(__name__)

KANAL = "linkedin"


def _gorseller_linkedin(b: YayinBaglami) -> list[str]:
    """Reels 9:16 yerel görsellerini LinkedIn için merkezden 4:5 kırpar; diğerlerini aynen döner."""
    yereller = [str(p) for p in b.slayt_yollari if Path(p).exists()]
    if not yereller:
        return []
    from PIL import Image

    cikti: list[str] = []
    for idx, yol in enumerate(yereller):
        try:
            with Image.open(yol) as im:
                w, h = im.size
                if h > w * 1.25:
                    yeni_h = int(w * 1350 / 1080)
                    ust = max(0, (h - yeni_h) // 2)
                    hedef = Path(yol).parent / f"linkedin_4x5_{b.ref_id}_{idx}.jpg"
                    im.convert("RGB").crop((0, ust, w, ust + yeni_h)).save(hedef, "JPEG", quality=95)
                    cikti.append(str(hedef))
                    continue
        except Exception:  # noqa: BLE001
            pass
        cikti.append(yol)
    return cikti


def yayinla(b: YayinBaglami, ilerleme: Ilerleme) -> KanalSonucu:
    ilerleme.bildir(KANAL, "⏳ Yükleniyor...")
    s = KanalSonucu(KANAL, etiket="❌ Hata")
    if not linkedin.kullanilabilir_mi():
        s.ekle("💼 <b>LinkedIn:</b> Yapılandırılmamış (LINKEDIN_ACCESS_TOKEN eksik) ✗", HATA)
        ilerleme.bildir(KANAL, s.etiket, increment=True)
        return s

    try:
        li_veri = b.detay if (b.detay and isinstance(b.detay, dict)) else (b.haber if isinstance(b.haber, dict) else {})
        li_metin = linkedin.linkedin_metni_hazirla(li_veri, manset=b.baslik)
        gorseller_li = _gorseller_linkedin(b)
        li_urller = (
            b.detay["slayt_4x5_urlleri"]
            if (b.reels_modu or b.tur == "reels") and isinstance(b.detay, dict) and b.detay.get("slayt_4x5_urlleri")
            else b.public_urller
        )
        lid = linkedin.paylas(li_metin, gorsel_urlleri=li_urller, dosya_yollari=gorseller_li or None)
        s.kimlik = lid
        if lid:
            s.ekle("💼 <b>LinkedIn:</b> Paylaşıldı ✓", YAYINDA)
        else:
            neden = (linkedin.son_hata_nedeni() if hasattr(linkedin, "son_hata_nedeni") else "").strip()
            mesaj = f"💼 <b>LinkedIn:</b> Hata ({neden}) ✗" if neden else "💼 <b>LinkedIn:</b> Hata oluştu ✗"
            s.ekle(mesaj, HATA)
    except Exception as le:  # noqa: BLE001
        log.warning("LinkedIn paylaşım hatası: %s", le)
        s.ekle(f"💼 <b>LinkedIn:</b> Hata ({le}) ✗", HATA)
    if s.kimlik:
        s.etiket = "✅ Yayında"
    ilerleme.bildir(KANAL, s.etiket, increment=True)
    return s
