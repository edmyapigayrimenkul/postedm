"""YouTube Shorts: her zaman dikey video (fon müzikli ya da seslendirmeli)."""

from __future__ import annotations

import logging

from ... import youtube
from ..baglam import YayinBaglami
from ..ilerleme import Ilerleme
from ..sonuc import HATA, YAYINDA, KanalSonucu

log = logging.getLogger(__name__)

KANAL = "youtube"


def yayinla(b: YayinBaglami, ilerleme: Ilerleme) -> KanalSonucu:
    ilerleme.bildir(KANAL, "⏳ Yükleniyor...")
    s = KanalSonucu(KANAL, etiket="❌ Hata")
    yt_caption = (
        (b.detay.get("caption_youtube") if isinstance(b.detay, dict) and b.detay.get("caption_youtube") else "")
        or b.caption
    )
    atif = str((b.ses_sonucu or {}).get("fon_muzik_atif") or "").strip()
    if atif and atif not in yt_caption:
        yt_caption = f"{yt_caption}\n\n{atif}".strip()
    yt_baslik = (
        str(b.detay.get("youtube_baslik") or "").strip()
        if isinstance(b.detay, dict)
        else ""
    ) or b.baslik
    if b.sesli_video_yolu and b.sesli_video_yolu.exists():
        try:
            res = youtube.shorts_yukle(b.sesli_video_yolu, baslik=yt_baslik, aciklama=yt_caption)
            s.ham = res
            if res.get("durum"):
                if res.get("publish_at_tsi"):
                    s.ekle(f"▶️ <b>YouTube Shorts:</b> ⏰ Planlandı ({res['publish_at_tsi']} · <a href='{res.get('url')}'>Önizleme</a>) ✓", YAYINDA)
                else:
                    s.ekle(f"▶️ <b>YouTube Shorts:</b> <a href='{res.get('url')}'>İzle</a> ✓", YAYINDA)
            else:
                s.ekle(f"▶️ <b>YouTube Shorts:</b> {res.get('hata') or 'Hata oluştu'} ✗", HATA)
        except Exception as yayin_hatasi:  # noqa: BLE001
            log.warning("YouTube Shorts yayını hatası: %s", yayin_hatasi)
            s.ekle(f"▶️ <b>YouTube Shorts:</b> Hata ({yayin_hatasi}) ✗", HATA)
    else:
        s.ekle("▶️ <b>YouTube Shorts:</b> Dikey video üretilemedi ✗", HATA)
    if s.ham.get("durum"):
        s.etiket = f"⏰ Planlandı ({s.ham['publish_at_tsi']})" if s.ham.get("publish_at_tsi") else "✅ Yayında"
    ilerleme.bildir(KANAL, s.etiket, increment=True)
    return s
