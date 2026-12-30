"""
yayin/hedef.py — Hedef bayrakları ve hangi kanalların çalışacağı.

`--hedef` virgülle ayrılmış kanal adlarıdır ("ig,threads,fb", "hepsi", "reels,yt,ses_muzikli"); işlem adları ("reddet", "yenile", ...)
ayrı akıştır (aksiyonlar). Kurallar eski yayinla.py ile BİREBİR aynıdır; yeni kural eklenirse altın çıktı testi yakalar.
"""

from __future__ import annotations

from typing import List

from .. import linkedin, twitter
from .baglam import Istek, YayinBaglami


def linkedin_istendi(hedefler: set) -> bool:
    return ("li" in hedefler or "linkedin" in hedefler) or ("hepsi" in hedefler and linkedin.kullanilabilir_mi())


def twitter_istendi(hedefler: set) -> bool:
    return ("x" in hedefler or "twitter" in hedefler) or ("hepsi" in hedefler and twitter.kullanilabilir_mi())


def _kurtar_hedeflerini_genislet(b: YayinBaglami) -> None:
    """`kurtar` hedefini içeriğin türüne (haber/reels vs 4:5 otorite) ve /ayar tercihlerine göre gerçek kanallara açar."""
    from ..telegram import ayarlar

    detay = b.detay if isinstance(b.detay, dict) else {}
    haber = b.haber if isinstance(b.haber, dict) else {}
    fmt = str(detay.get("format_turu") or "").lower()
    bicim = str(detay.get("bicim") or "").strip()
    kategori = str(haber.get("kategori") or "").upper()
    url_str = str(haber.get("orijinal_url") or "").strip().lower()
    is_reels = (
        b.tur == "reels"
        or fmt in ("reels", "dailybrief", "haber", "haber_dailybrief")
        or bicim in ("haber", "B5", "b5")
        or kategori == "REELS"
        or (
            url_str.startswith(("http://", "https://"))
            and fmt not in ("b1", "b2", "b3", "b4", "otorite", "nedir_dogrusu", "vaka", "net_cevap", "sozluk", "sozluk_uret")
        )
    )
    baz = "reels,story,threads,facebook,youtube,linkedin" if is_reels else "ig,story,threads,facebook,youtube,linkedin"
    genis = ayarlar.hedefleri_filtrele(baz, is_reels=is_reels)
    secilen = {p.strip().lower() for p in genis.split(",") if p.strip()}
    if not secilen:
        secilen = {"reels"} if is_reels else {"ig"}
    b.istek.hedefler = secilen
    b.istek.hedef = ",".join(sorted(secilen))


def bayraklari_belirle(b: YayinBaglami) -> None:
    """Reels/Instagram/ses bayrakları ve video gerekip gerekmediği."""
    if b.hedefler == {"kurtar"}:
        _kurtar_hedeflerini_genislet(b)
    hedefler = b.hedefler
    b.reels_modu = ("reels" in hedefler) or (b.tur == "reels")

    b.paylas_reels = ("reels" in hedefler or ("hepsi" in hedefler and b.tur == "reels"))
    b.paylas_ig = ("ig" in hedefler or "instagram" in hedefler or ("hepsi" in hedefler and b.tur != "reels"))
    if b.paylas_reels:
        # Kural: İçerik ya Reels ya da Gönderi olarak atılır. Reels aktifse Instagram Feed (görsel gönderi) deaktif edilir.
        b.paylas_ig = False

    # "🎙️ Sesli Yayınla" (2026-09-26): Worker hedefe ses_muzikli / ses_muziksiz ekler.
    # Seslendirme yalnızca video kanallarına uygulanır ve TikTok'u video kipine alır
    # (fotoğraf karuseli ses taşımaz). Düz "✅ Yayınla" eskisi gibi seslendirmesiz.
    b.ses_modu = "muzikli" if "ses_muzikli" in hedefler else ("muziksiz" if "ses_muziksiz" in hedefler else None)

    fb_reels_acik = bool({"facebook_reels", "fb_reels"} & hedefler)
    b.video_lazim = (
        b.paylas_reels
        or fb_reels_acik
        or b.hedef_mi("yt", "youtube", "shorts", "video")
        or ((b.reels_modu or b.ses_modu) and b.hedef_mi("fb", "facebook"))
        or ((b.reels_modu or b.ses_modu) and b.hedef_mi("tt", "tiktok"))
    )


def kanal_listesi(b: YayinBaglami) -> List[str]:
    """Çalışacak kanallar, çalışma (ve rapor) sırasıyla.

    ⚠️ X (Twitter) listede YOK ve eskiden de yoktu (işçi yazılmış ama hiçbir hedef onu seçmiyordu); davranış korunuyor."""
    kanallar: List[str] = []
    if b.hedef_mi("tt", "tiktok"):
        kanallar.append("tiktok")
    if b.paylas_reels:
        kanallar.append("reels")
    elif b.paylas_ig:
        kanallar.append("instagram")
    if b.hedef_mi("story"):
        kanallar.append("story")
    if b.hedef_mi("threads", "th"):
        kanallar.append("threads")
    if b.hedef_mi("fb", "facebook", "facebook_reels", "fb_reels"):
        fb_reels_mi = b.paylas_reels or (b.reels_modu and not b.paylas_ig) or bool({"facebook_reels", "fb_reels"} & b.hedefler)
        kanallar.append("facebook_reels" if fb_reels_mi else "facebook")
    if b.hedef_mi("yt", "youtube", "shorts", "video"):
        kanallar.append("youtube")
    if linkedin_istendi(b.hedefler):
        kanallar.append("linkedin")
    return kanallar


def istek_olustur(tur: str, ref_id: str, hedef_ham: str, mesaj_id=None, yeniden_ciz: bool = False, plan_an=None) -> Istek:
    hedef = hedef_ham.lower()
    hedefler = {parca.strip() for parca in hedef.split(",") if parca.strip()}
    return Istek(tur=tur, ref_id=ref_id, hedef=hedef, hedefler=hedefler, mesaj_id=mesaj_id, yeniden_ciz=yeniden_ciz, plan_an=plan_an)
