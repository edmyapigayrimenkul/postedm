"""
yayin/videolar.py — Dikey (9:16) video ve fon müziği/seslendirme hazırlığı (Shorts, FB Reels, TikTok, IG Reels).

⚠️ INSTABOT STANDARDI: Video, kullanıcının Telegram'da görüp onayladığı slaytlardan derlenir.
Düz "✅ Yayınla"da IG Reels fon müzikli (konuşmasız), YT Shorts & FB Reels ise her koşulda seslendirmeli üretilir.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List, Optional, Tuple

from .. import ses, video
from .baglam import YayinBaglami
from .sonuc import BILGI, Satir

log = logging.getLogger(__name__)


def _kayitli_video(b: YayinBaglami) -> Optional[Path]:
    """Onay anında derlenmiş seslendirmesiz video taze ise onu döner."""
    if not (b.haber and b.haber.get("video_yolu")):
        return None
    vy = Path(b.haber["video_yolu"])
    if not (vy.exists() and vy.stat().st_size > 0) or "_sesli" in vy.stem:
        return None
    slayt_mtimes = [Path(p).stat().st_mtime for p in b.slayt_yollari if Path(p).exists()]
    if slayt_mtimes and vy.stat().st_mtime < max(slayt_mtimes):
        log.warning("Kayıtlı video (%s) slaytlardan eski; yeniden üretilecek.", vy.name)
        return None
    return vy


def _onayli_9_16_haber_slaytlari(b: YayinBaglami) -> List[str]:
    """Haber onayda zaten 1080x1920 üretilmişse doğrudan onaylı slaytları döner."""
    from PIL import Image
    yerel = [str(p) for p in (b.slayt_yollari or []) if Path(p).exists()]
    if yerel:
        try:
            with Image.open(yerel[0]) as im:
                if im.size == (1080, 1920):
                    return yerel[:4]
        except Exception:  # noqa: BLE001
            pass
    urller = [str(u) for u in (b.public_urller or []) if str(u).startswith("http")]
    if urller and not yerel:
        try:
            import requests
            cikti_dir = Path(__file__).resolve().parents[2] / "data" / "output"
            cikti_dir.mkdir(parents=True, exist_ok=True)
            indirilen: List[str] = []
            for idx, u in enumerate(urller[:4], start=1):
                r = requests.get(u, timeout=15)
                if r.status_code != 200:
                    return []
                hedef_p = cikti_dir / f"onayli_9_16_{b.ref_id}_{idx}.jpg"
                hedef_p.write_bytes(r.content)
                with Image.open(hedef_p) as im:
                    if im.size != (1080, 1920):
                        return []
                indirilen.append(str(hedef_p))
            if indirilen:
                return indirilen
        except Exception:  # noqa: BLE001
            pass
    return []


def _dikey_slaytlar(b: YayinBaglami) -> List[str]:
    """1. öncelik: tam ekran native 9:16 slaytlar (1080x1920)."""
    from .. import make_image, yeni_formatlar
    detay, ref_id = b.detay, b.ref_id
    fmt = detay.get("format_turu") if isinstance(detay, dict) else None
    bicim = detay.get("bicim") if isinstance(detay, dict) else None
    etkin_fmt = str(bicim or "").lower() if fmt == "reels" else str(fmt or "").lower()
    if etkin_fmt in ("dailybrief", "haber", "haber_dailybrief") or bicim in ("haber", "B5"):
        hazir_9_16 = _onayli_9_16_haber_slaytlari(b)
        if hazir_9_16:
            return hazir_9_16
    if detay and isinstance(detay, dict):
        try:
            if etkin_fmt in ("dailybrief", "haber", "haber_dailybrief") or bicim in ("haber", "B5"):
                u = yeni_formatlar.slaytlari_uret(detay, format_turu="dailybrief", cikti_onek=f"reels_{ref_id}", olcu="story")
                return [str(p) for p in u[:3]] if u else []
            if etkin_fmt in ("sozluk", "sozluk_uret"):
                u = yeni_formatlar.slaytlari_uret(detay, format_turu="sozluk", cikti_onek=f"reels_{ref_id}", olcu="story")
                return [str(p) for p in u] if u else []
            if etkin_fmt in ("nedir_dogrusu", "net_cevap", "vaka"):
                u = yeni_formatlar.slaytlari_uret(detay, format_turu=etkin_fmt, cikti_onek=f"reels_{ref_id}", olcu="story")
                return ([str(u[0]), str(u[1]), str(u[-1])] if len(u) > 3 else [str(p) for p in u]) if u else []
            if bicim in ("B1", "B2", "B3", "B4") or not etkin_fmt or etkin_fmt in ("otorite", "b1", "b2", "b3", "b4"):
                detay_r = {**detay, "_video_modu": True}
                u = make_image.otorite_gonderi_slaytlari_uret(detay_r, cikti_onek=f"reels_{ref_id}", olcu="story")
                return ([str(u[0]), str(u[1]), str(u[-1])] if len(u) > 3 else [str(p) for p in u]) if u else []
        except Exception as de:  # noqa: BLE001
            log.warning("Native 9:16 dikey slayt üretimi başarısız: %s", de)
    return []


def _kaynak_slaytlar(b: YayinBaglami) -> List[str]:
    """Video üretimi için kullanılacak slaytları bir kez belirler."""
    from .. import make_image
    b.dikey_slaytlar = _dikey_slaytlar(b)
    if b.dikey_slaytlar and all(Path(p).exists() for p in b.dikey_slaytlar):
        return b.dikey_slaytlar
    if b.tur == "ilan" and b.ilan:
        try:
            ik1 = make_image.ilan_kapak_slayti_ciz(b.ilan)
            ik2 = make_image.ilan_detay_slayti_ciz(b.ilan)
            ik3 = make_image.ilan_kapanis_slayti_ciz(b.ilan)
            return [str(ik1), str(ik2), str(ik3)]
        except Exception as ve:  # noqa: BLE001
            log.warning("İlan slaytlarından video hazırlanamadı: %s", ve)
    kaynak: List[str] = []
    if b.public_urller:
        kaynak = [str(u) for u in b.public_urller]
    elif b.haber and b.haber.get("slayt_urlleri"):
        try:
            db_u = json.loads(b.haber["slayt_urlleri"])
            if isinstance(db_u, list) and db_u:
                kaynak = [str(u) for u in db_u]
        except Exception:  # noqa: BLE001
            pass
    if not kaynak and b.slayt_yollari:
        kaynak = [str(p) for p in b.slayt_yollari if Path(p).exists()]
    if len(kaynak) > 3:
        kaynak = [kaynak[0], kaynak[1], kaynak[-1]]
    return kaynak


def _haber_bilgi(b: YayinBaglami) -> dict:
    return {**(b.haber if isinstance(b.haber, dict) else {}), **(b.detay if isinstance(b.detay, dict) else {})}


def _fon_muzigi_miksle(ham_video: Path, b: YayinBaglami, veri: dict) -> Path:
    try:
        if not b.ses_sonucu.get("fon_muzik_atif"):
            m_sec = ses.fon_muzigi_sec(veri)
            b.ses_sonucu.update(fon_muzik_anahtar=m_sec["anahtar"], fon_muzik_ad=m_sec["ad"], fon_muzik_atif=m_sec["atif"])
        return ses.sesli_video_hazirla(ham_video, ses_seviyesi=0.20, muzik=True, veri=veri)
    except Exception as se:  # noqa: BLE001
        log.warning("Fon müziği mikslenemedi: %s", se)
        return ham_video


def _ham_video_uret(slaytlar: List[str], b: YayinBaglami, veri: dict) -> Optional[Path]:
    kayitli = _kayitli_video(b)
    if kayitli:
        return kayitli
    if not slaytlar:
        return None
    try:
        log.info("Slaytlardan (%d adet) konuşmasız dikey video derleniyor...", len(slaytlar))
        return video.slaytlardan_reels_uret(slaytlar, haber=veri)
    except Exception as ve:  # noqa: BLE001
        log.warning("Konuşmasız video üretilemedi: %s", ve)
        return None


def muzikli_video_hazirla(b: YayinBaglami) -> Optional[Path]:
    """Manuel Paket ve düz IG Reels için konuşmasız, fon müzikli 9:16 MP4 üretir."""
    if b.muzikli_video_yolu and b.muzikli_video_yolu.exists():
        return b.muzikli_video_yolu
    veri = _haber_bilgi(b)
    slaytlar = _kaynak_slaytlar(b)
    ham = _ham_video_uret(slaytlar, b, veri)
    if ham and ham.exists():
        b.v_yolu = ham
        b.muzikli_video_yolu = _fon_muzigi_miksle(ham, b, veri)
        return b.muzikli_video_yolu
    return None


def _ihtiyaclar(b: YayinBaglami) -> Tuple[bool, bool]:
    fb_reels_aktif = b.fb_reels_mi() and b.hedef_mi("fb", "facebook", "facebook_reels", "fb_reels")
    sesli_gerekli = bool(b.ses_modu) or b.hedef_mi("yt", "youtube", "shorts") or fb_reels_aktif
    muzikli_gerekli = (b.paylas_reels and not b.ses_modu) or (b.video_lazim and not sesli_gerekli)
    return muzikli_gerekli, sesli_gerekli


def hazirla(b: YayinBaglami) -> List[Satir]:
    """Video gerekiyorsa üretir; düz IG Reels fon müzikli, YT Shorts & FB Reels her koşulda seslendirmeli."""
    if not b.video_lazim:
        return []
    veri = _haber_bilgi(b)
    slaytlar = _kaynak_slaytlar(b)
    muzikli_gerekli, sesli_gerekli = _ihtiyaclar(b)

    if muzikli_gerekli:
        ham = _ham_video_uret(slaytlar, b, veri)
        if ham and ham.exists():
            b.v_yolu = ham
            b.muzikli_video_yolu = _fon_muzigi_miksle(ham, b, veri)

    if sesli_gerekli:
        sesli: Optional[Path] = None
        if slaytlar:
            try:
                log.info("Seslendirmeli 9:16 video derleniyor (%d slayt)...", len(slaytlar))
                sesli = ses.anlatimli_video_uret(slaytlar, veri=veri, muzik=(b.ses_modu != "muziksiz"), sonuc=b.ses_sonucu)
            except Exception as ve:  # noqa: BLE001
                log.warning("Seslendirmeli video üretilemedi: %s", ve)
        if sesli and sesli.exists():
            if "_sesli" in sesli.stem or b.ses_sonucu.get("anlatim"):
                b.sesli_video_yolu = sesli
            elif b.ses_modu == "muziksiz":
                b.sesli_video_yolu = sesli
            elif b.muzikli_video_yolu and b.muzikli_video_yolu.exists():
                b.sesli_video_yolu = b.muzikli_video_yolu
            else:
                b.sesli_video_yolu = _fon_muzigi_miksle(sesli, b, veri)
            if not b.v_yolu or not b.v_yolu.exists():
                b.v_yolu = b.sesli_video_yolu
        elif b.muzikli_video_yolu and b.muzikli_video_yolu.exists():
            b.sesli_video_yolu = b.muzikli_video_yolu
    elif b.muzikli_video_yolu and b.muzikli_video_yolu.exists():
        b.sesli_video_yolu = b.muzikli_video_yolu

    notlar: List[Satir] = []
    if sesli_gerekli:
        kip = "fon müziksiz" if b.ses_modu == "muziksiz" else "fon müzikli"
        if b.ses_sonucu.get("anlatim"):
            motor = str(b.ses_sonucu.get("tts_motoru") or "Gemini TTS")
            notlar.append(Satir(f"🎙️ <b>Seslendirme ({kip}):</b> Eklendi ({motor})", BILGI))
        elif b.ses_modu:
            notlar.append(Satir("⚠️ <b>Seslendirme:</b> Üretilemedi (TTS anahtarı/kotası) — videolar seslendirmesiz çıktı", BILGI))
    return notlar
