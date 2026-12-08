"""Instagram Reels: dikey sesli/fon müzikli videoyu Graph API ile yayınlar ve Telegram'a da teslim eder."""

from __future__ import annotations

import html as html_lib
import logging
from pathlib import Path
from typing import Optional

from ... import instagram, telegram_bot, upload_image
from ..baglam import YayinBaglami
from ..ilerleme import Ilerleme
from ..sonuc import HATA, YAYINDA, KanalSonucu

log = logging.getLogger(__name__)

KANAL = "reels"


def _kapak_url_sec(b: YayinBaglami) -> Optional[str]:
    """İlk slayt 9:16 (1080x1920) ise public URL'sini kapak olarak döner; 4:5 ise None (Meta 1. kareyi alır)."""
    if not b.public_urller:
        return None
    if b.slayt_yollari and Path(b.slayt_yollari[0]).exists():
        try:
            from PIL import Image
            with Image.open(b.slayt_yollari[0]) as im:
                return b.public_urller[0] if im.size == (1080, 1920) else None
        except Exception:  # noqa: BLE001
            return None
    fmt = str((b.detay.get("format_turu") if isinstance(b.detay, dict) else "") or "").lower()
    bicim = str((b.detay.get("bicim") if isinstance(b.detay, dict) else "") or "")
    if b.tur == "reels" or fmt in ("reels", "dailybrief", "haber", "haber_dailybrief") or bicim in ("haber", "B5"):
        return b.public_urller[0]
    return None


def yayinla(b: YayinBaglami, ilerleme: Ilerleme) -> KanalSonucu:
    ilerleme.bildir(KANAL, "⏳ Yükleniyor...")
    s = KanalSonucu(KANAL, etiket="❌ Hata", ham={"video_telegrama_gitti": False})
    video_yolu = (
        b.sesli_video_yolu
        if (b.sesli_video_yolu and b.sesli_video_yolu.exists())
        else b.video_yolu_var()
    )
    if not (video_yolu and video_yolu.exists()):
        s.ekle("🎬 <b>Instagram Reels:</b> Video üretilemedi ✗", HATA)
        ilerleme.bildir(KANAL, s.etiket, increment=True)
        return s

    reels_caption = b.caption
    atif = str((b.ses_sonucu or {}).get("fon_muzik_atif") or "").strip()
    if atif and atif not in reels_caption:
        reels_caption = f"{reels_caption}\n\n{atif}".strip()

    kapak_url = _kapak_url_sec(b)
    try:
        if hasattr(instagram, "_hata_notu_temizle"):
            instagram._hata_notu_temizle()
        video_url = upload_image.video_yukle(video_yolu)
        p_id = None
        if video_url:
            p_id = instagram.reels_yayinla(video_url, reels_caption, kapak_url=kapak_url)
        if not p_id and hasattr(instagram, "reels_dosyadan_yayinla"):
            p_id = instagram.reels_dosyadan_yayinla(video_yolu, reels_caption, kapak_url=kapak_url)
        s.kimlik = p_id
        if p_id:
            if hasattr(instagram, "_hata_notu_temizle"):
                instagram._hata_notu_temizle()
            s.ekle("🎬 <b>Instagram Reels:</b> Paylaşıldı ✓", YAYINDA)
            s.etiket = "✅ Yayında"
        else:
            neden = instagram.son_hata_nedeni(temizle=True) if hasattr(instagram, "son_hata_nedeni") else ""
            if neden:
                metin = f"🎬 <b>Instagram Reels:</b> Hata ({html_lib.escape(neden)}) ✗"
            elif not video_url and not hasattr(instagram, "reels_dosyadan_yayinla"):
                metin = "🎬 <b>Instagram Reels:</b> Video CDN'e yüklenemedi ✗"
            else:
                metin = "🎬 <b>Instagram Reels:</b> Hata oluştu ✗"
            s.ekle(metin, HATA)
    except Exception as re:  # noqa: BLE001
        log.warning("Instagram Reels yayını hatası: %s", re)
        s.ekle(f"🎬 <b>Instagram Reels:</b> Hata ({re}) ✗", HATA)

    try:
        telegram_bot.video_gonder(
            video_yolu,
            aciklama=(
                f"🎬 <b>EDM Reels Videosu (1080x1920 MP4)</b>\n\n"
                f"📌 <b>Konu:</b> {html_lib.escape(str(b.baslik or ''))}\n\n"
                f"💡 <i>Instagram Reels yayını için hazırlanan fon müzikli dikey video.</i>"
            ),
        )
        s.ham["video_telegrama_gitti"] = True
    except Exception as tg_e:  # noqa: BLE001
        log.warning("Instagram Reels videosu Telegram'a iletilemedi: %s", tg_e)

    ilerleme.bildir(KANAL, s.etiket, increment=True)
    return s
