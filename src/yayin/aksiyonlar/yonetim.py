"""Yönetim işlemleri: planlı yayın kaydı, erteleme, yayından kaldırma, elle paylaşım paketi, "paylaştım" işareti."""

from __future__ import annotations

import html as html_lib
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict

from ... import db, generate_text, linkedin, telegram_bot
from .. import icerik, videolar
from ..baglam import Istek
from ..icerik import haber_taze, ilan_taze
from ..kayit import site_taslagi_aktar

log = logging.getLogger(__name__)
_KANAL_KOD = {"ig": "i", "reels": "r", "story": "s", "threads": "t", "facebook": "f", "youtube": "y", "tiktok": "k", "linkedin": "l"}


def tur_adi(tur: str) -> str:
    return "Reels Videosu" if tur == "reels" else ("İlan" if tur == "ilan" else "İçerik")


def _detay_oku(haber: Dict[str, Any]) -> Dict[str, Any]:
    ham = haber.get("detay_metni")
    if isinstance(ham, dict):
        return ham
    if isinstance(ham, str) and ham.strip().startswith("{"):
        try:
            obj = json.loads(ham)
            return obj if isinstance(obj, dict) else {}
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _reels_mi(tur: str, haber: Dict[str, Any], detay: Dict[str, Any]) -> bool:
    fmt = str(detay.get("format_turu") or "").lower()
    bicim = str(detay.get("bicim") or "").strip()
    url_str = str(haber.get("orijinal_url") or "").strip().lower()
    return (
        tur == "reels"
        or fmt in ("reels", "dailybrief", "haber", "haber_dailybrief")
        or bicim in ("haber", "B5", "b5")
        or str(haber.get("kategori") or "").upper() == "REELS"
        or (url_str.startswith(("http://", "https://")) and fmt not in ("b1", "b2", "b3", "b4", "otorite", "nedir_dogrusu", "vaka", "net_cevap", "sozluk", "sozluk_uret"))
    )


def _caption_tam(haber: Dict[str, Any], detay: Dict[str, Any]) -> str:
    manset = haber.get("manset") or haber.get("orijinal_baslik") or ""
    raw = haber.get("ig_caption") or manset
    fmt = str(detay.get("format_turu") or "").lower()
    soru = detay.get("etkilesim_sorusu") if fmt not in ("sozluk", "sozluk_uret") else None
    ek = {"etkilesim_sorusu": soru} if soru else {}
    return generate_text.caption_zenginlestir(raw, kategori_kodu=haber.get("kategori"), platform="instagram", manset=manset, **ek)


def _onay_don_callback(tur: str, haber: Dict[str, Any], detay: Dict[str, Any]) -> str:
    from ...telegram import ayarlar

    adet = 2
    if haber.get("slayt_yollari"):
        try:
            yollar = json.loads(haber["slayt_yollari"])
            if isinstance(yollar, list) and yollar:
                adet = min(max(len(yollar), 1), 10)
        except Exception:  # noqa: BLE001
            pass
    tercih = dict(ayarlar.varsayilan_kanallar() or {})
    is_r = _reels_mi(tur, haber, detay)
    tercih["ig"], tercih["reels"] = not is_r, is_r
    kodlar = [_KANAL_KOD[k] for k in _KANAL_KOD if tercih.get(k, k not in ("reels", "tiktok"))]
    return f"onay_menu_don:{adet}:{','.join(kodlar)}" if kodlar else f"onay_menu_don:{adet}"


def _diger_kanallar_hedef(is_reels: bool) -> str:
    from ...telegram import ayarlar

    fb = "fb_reels" if is_reels else "fb"
    ham = ayarlar.hedefleri_filtrele(f"story,th,{fb},yt,li", is_reels=is_reels)
    tercih = ayarlar.varsayilan_kanallar() or {}
    parcalar = [p.strip() for p in ham.split(",") if p.strip() and not (p.strip() == "fb_reels" and not tercih.get("facebook", True))]
    return ",".join(parcalar) or "story,th"


def plan_kaydi(istek: Istek) -> None:
    """PLANLI YAYIN KAYDI. Plan Worker'ın KV'sinde; burada yalnız zamanı içeriğe yazılır."""
    if istek.tur not in ("haber", "reels"):
        return
    an = None
    if istek.hedef == "planla":
        try:
            an = datetime.fromisoformat(str(istek.plan_an).replace("Z", "+00:00")).isoformat()
        except ValueError:
            log.warning("Geçersiz plan zamanı: %s", istek.plan_an)
            return
    db.haber_guncelle(int(istek.ref_id), planlanan_yayin=an)
    if istek.hedef == "plan_iptal" and istek.mesaj_id:
        from ... import otomatik_onay
        otomatik_onay.oto_plan_temizle(istek.mesaj_id)
    db.wal_bosalt()


def ertele(istek: Istek) -> None:
    """Onay isteğini 1 saat erteler."""
    db.onay_istegi_ertele(istek.tur, str(istek.ref_id), dakika=60)
    ad = tur_adi(istek.tur)
    log.info("%s #%s için onay süresi 1 saat ertelendi.", ad, istek.ref_id)
    telegram_bot.mesaj_gonder(f"⏰ <b>{ad} #{istek.ref_id} için yayın 1 saat ertelendi.</b>")


def kaldir(istek: Istek) -> None:
    telegram_bot.yayindan_kaldir(istek.tur, istek.ref_id, mesaj_id=istek.mesaj_id)


def _manuel_medya_teslim(istek: Istek, baslik: str, etiket: str) -> tuple[bool, str]:
    """Konuşmasız fon müzikli 9:16 video (üretilemezse slayt albümü) yollar; (video_gitti, fon_muzik_atif)."""
    atif = ""
    try:
        b = icerik.yukle(istek)
        try:
            icerik.gorselleri_hazirla(b)
        except Exception as ge:  # noqa: BLE001
            log.warning("Manuel paket görsel hazırlığı atlandı (#%s): %s", istek.ref_id, ge)
        v_yolu = videolar.muzikli_video_hazirla(b)
        atif = str((b.ses_sonucu or {}).get("fon_muzik_atif") or "").strip()
        if v_yolu and v_yolu.exists():
            acik = (f"📲 <b>{etiket} — Fon Müzikli (1080x1920 MP4) (#{istek.ref_id})</b>\n\n"
                    f"📌 {html_lib.escape(str(baslik or ''))}\n\n"
                    "💡 <i>Kendi müziğinizle veya bu fon müziğiyle Instagram'a yükleyebilirsiniz.</i>")
            telegram_bot.video_gonder(v_yolu, aciklama=acik)
            return True, atif
        if b.slayt_yollari:
            telegram_bot.medya_grubu_gonder(b.slayt_yollari, caption=f"📲 <b>{etiket} (#{istek.ref_id})</b>\n📌 {html_lib.escape(str(baslik or ''))}")
    except Exception as ve:  # noqa: BLE001
        log.warning("Manuel paket medya teslimi başarısız (#%s): %s", istek.ref_id, ve)
    return False, atif


def manuel_paket(istek: Istek) -> None:
    tur, ref_id = istek.tur, istek.ref_id
    if tur in ("haber", "reels"):
        haber = haber_taze(ref_id)
        if not haber:
            log.error("Manuel paket için haber bulunamadı: #%s", ref_id)
            return
        detay = _detay_oku(haber)
        baslik = haber.get("manset") or haber.get("orijinal_baslik") or ""
        caption = _caption_tam(haber, detay)
        video_gitti, atif = _manuel_medya_teslim(istek, baslik, "Manuel Reels Videosu")
        if atif and atif not in caption:
            caption = f"{caption}\n\n{atif}".strip()
        is_r = _reels_mi(tur, haber, detay)
        butonlar = {"inline_keyboard": [
            [{"text": "📸 Instagram'ı Aç", "url": "https://instagram.com"}],
            [{"text": "🚀 Diğer Kanallarda Yayınla (Story, Threads, FB, YT, LI)", "callback_data": f"onayla:{tur}:{_diger_kanallar_hedef(is_r)}:{ref_id}"}],
            [{"text": "✅ Paylaştım (Tamamlandı Olarak İşaretle)", "callback_data": f"onayla:{tur}:tamamla:{ref_id}"}],
            [{"text": "← Onay Menüsüne Dön", "callback_data": _onay_don_callback(tur, haber, detay)}],
        ]}
        notu = "🎬 <i>Fon müzikli 9:16 Reels videosu yukarıda hazır.</i>" if video_gitti else "💡 <i>Görseller yukarıdaki Telegram albümünde hazır.</i>"
        mesaj = (f"📲 <b>MANUEL INSTAGRAM PAYLAŞIM PAKETİ (#{ref_id})</b>\n\n"
                 "Aşağıdaki açıklama metnini tek tıkla kopyalayıp Instagram'da paylaşabilirsiniz:\n\n"
                 f"<pre><code>{html_lib.escape(caption.strip())}</code></pre>\n\n{notu}\n\n"
                 "Paylaşımı tamamladıktan sonra <b>Paylaştım</b> butonuna basınız.")
        telegram_bot.mesaj_gonder(mesaj, reply_markup=butonlar)
    elif tur == "ilan":
        ilan = ilan_taze(ref_id)
        if not ilan:
            log.error("Manuel paket için ilan bulunamadı: #%s", ref_id)
            return
        baslik = ilan.get("baslik", "")
        adres = ilan.get("kaynak_url") or "https://edmyapigayrimenkul.com/ilanlar"
        caption = f"{baslik}\n\nEDM Yapı & Gayrimenkul · Yatırım Ortağınız\n0 212 727 2955 · {adres}"
        video_gitti, atif = _manuel_medya_teslim(istek, baslik, "Manuel İlan Videosu")
        if atif and atif not in caption:
            caption = f"{caption}\n\n{atif}".strip()
        butonlar = {"inline_keyboard": [
            [{"text": "📸 Instagram'ı Aç", "url": "https://instagram.com"}],
            [{"text": "✅ Paylaştım (Tamamlandı Olarak İşaretle)", "callback_data": f"onayla:ilan:tamamla:{ref_id}"}],
        ]}
        notu = "🎬 <i>Fon müzikli 9:16 ilan videosu yukarıda hazır.</i>" if video_gitti else "💡 <i>Görseller yukarıdaki albümde hazır.</i>"
        telegram_bot.mesaj_gonder(
            f"📲 <b>MANUEL İLAN PAYLAŞIM PAKETİ (#{ref_id})</b>\n\n"
            f"<pre><code>{html_lib.escape(caption.strip())}</code></pre>\n\n"
            f"{notu} Paylaşımı yaptıktan sonra 'Paylaştım' butonuna dokununuz.",
            reply_markup=butonlar,
        )


def tamamla(istek: Istek) -> None:
    """Tamamlandı / manuel paylaşıldı olarak işaretle."""
    tur, ref_id = istek.tur, istek.ref_id
    if tur in ("haber", "reels"):
        haber = haber_taze(ref_id)
        db.haber_guncelle(int(ref_id), durum="yayinlandi", yayin_zamani=datetime.now(timezone.utc).isoformat())
        db.onay_istegi_sonuclandir(tur, str(ref_id), "yayinlandi")
        site_notu = site_taslagi_aktar(haber) if tur == "haber" else ""
        ad = "Reels Videosu" if tur == "reels" else "İçerik"
        log.info("%s #%s kullanıcı tarafından manuel paylaşıldı ve tamamlandı olarak işaretlendi.", ad, ref_id)
        telegram_bot.mesaj_gonder(f"✅ <b>{ad} #{ref_id} paylaşıldı ve tamamlandı olarak arşivlendi. Tebrikler! 🎉</b>" + (f"\n{site_notu}" if site_notu else ""))
    elif tur == "ilan":
        ilan_taze(ref_id)
        db.ilan_paylasildi_isaretle(ref_id)
        db.onay_istegi_sonuclandir(tur, str(ref_id), "yayinlandi")
        log.info("İlan #%s kullanıcı tarafından manuel paylaşıldı ve tamamlandı olarak işaretlendi.", ref_id)
        telegram_bot.mesaj_gonder(f"✅ <b>İlan #{ref_id} paylaşıldı ve tamamlandı olarak arşivlendi.</b>")


def metin_onizle(istek: Istek) -> None:
    """Platform kanca ve açıklamalarını yayından önce tek tıkla inceleme."""
    tur, ref_id = istek.tur, istek.ref_id
    if tur not in ("haber", "reels"):
        return
    haber = haber_taze(ref_id)
    if not haber:
        log.error("Metin önizleme için haber bulunamadı: #%s", ref_id)
        return
    detay = _detay_oku(haber)
    manset = haber.get("manset") or haber.get("orijinal_baslik") or ""
    temiz_li = html_lib.escape(linkedin.linkedin_metni_hazirla(detay or haber, manset=manset).strip())
    temiz_th = html_lib.escape((haber.get("threads_metin") or manset).strip())
    temiz_ig = html_lib.escape(_caption_tam(haber, detay).strip())
    mesaj = (
        f"📝 <b>PLATFORM METİNLERİ VE KANCA ÖNİZLEMESİ (#{ref_id})</b>\n\n"
        f"💼 <b>LinkedIn (B2B Analiz & Mevzuat):</b>\n<pre><code>{temiz_li}</code></pre>\n\n"
        f"🧵 <b>Threads (Kanca & Mikro Akış):</b>\n<pre><code>{temiz_th}</code></pre>\n\n"
        f"📸 <b>Instagram (Feed Kancası & Etiketler):</b>\n<pre><code>{temiz_ig}</code></pre>"
    )
    butonlar = {"inline_keyboard": [[{"text": "← Onay Menüsüne Dön", "callback_data": _onay_don_callback(tur, haber, detay)}]]}
    if len(mesaj) <= 3900:
        telegram_bot.mesaj_gonder(mesaj, reply_markup=butonlar)
    else:
        telegram_bot.mesaj_gonder(f"📝 <b>PLATFORM METİNLERİ ÖNİZLEMESİ (#{ref_id})</b>\n\n💼 <b>LinkedIn (B2B Analiz):</b>\n<pre><code>{temiz_li}</code></pre>")
        telegram_bot.mesaj_gonder(f"🧵 <b>Threads (Kanca):</b>\n<pre><code>{temiz_th}</code></pre>\n\n📸 <b>Instagram (Açıklama):</b>\n<pre><code>{temiz_ig}</code></pre>", reply_markup=butonlar)
