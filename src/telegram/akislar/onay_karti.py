"""
src/telegram/akislar/onay_karti.py — Haber onay kartının parçaları: başlık/rozet, gövde metni, düğmeler, albüm teslim notu, kart gönderimi.

Katman 1-3: ilk dört işlev saf metin/düğme üreticisidir; `_onay_kartini_gonder` kartı Telegram'a yollar (gitmezse kısa karta düşer).
"""

from __future__ import annotations

import html
import logging
from typing import Any, Dict, List, Optional, Tuple

from ... import db, generate_text
from .. import istemci, menuler

log = logging.getLogger(__name__)


def kart_basliklari(haber_id: int, haber: Dict[str, Any], otorite_verisi: Optional[Dict[str, Any]], format_turu: Optional[str],
                    is_reels: bool, is_haber: bool, manset_h: str) -> Tuple[str, str, str, str]:
    """Formata göre (rozet, dayanak, albüm_başlığı, kart_başlığı)."""
    rozet = "HUKUK & YATIRIM REHBERİ"
    dayanak = haber.get("kaynak", "EDM Yapı & Gayrimenkul")
    if otorite_verisi and isinstance(otorite_verisi, dict):
        rozet = otorite_verisi.get("rozet_metni", rozet)
        dayanak = otorite_verisi.get("yasal_dayanak", dayanak)

    if is_reels:
        rozet = "REELS & VİDEO (9:16)"
        dayanak = (otorite_verisi.get("yasal_dayanak") if (otorite_verisi and isinstance(otorite_verisi, dict) and otorite_verisi.get("yasal_dayanak")) else None) or (haber.get("kaynak") or "EDM Video Prodüksiyon")
        album_caption = f"🎬 <b>EDM 9:16 REELS SLAYTLARI</b>\n📌 {manset_h}"
        kart_baslik = f"🎬 <b>GÜNCEL REELS İÇERİĞİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    elif format_turu == "sozluk":
        rozet = "GAYRİMENKUL SÖZLÜĞÜ"
        dayanak = (otorite_verisi.get("yasal_dayanak") if (otorite_verisi and isinstance(otorite_verisi, dict) and otorite_verisi.get("yasal_dayanak")) else None) or (haber.get("kaynak") or "EDM Gayrimenkul Terminolojisi")
        album_caption = f"📖 <b>EDM GAYRİMENKUL SÖZLÜĞÜ (4:5)</b>\n📌 {manset_h}"
        kart_baslik = f"📖 <b>GAYRİMENKUL SÖZLÜĞÜ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    elif format_turu == "nedir_dogrusu":
        rozet = "NEDİR DOĞRUSU?"
        dayanak = (otorite_verisi.get("yasal_dayanak") if (otorite_verisi and isinstance(otorite_verisi, dict) and otorite_verisi.get("yasal_dayanak")) else None) or (haber.get("kaynak") or "EDM Hukuk & Doğrulama")
        album_caption = f"⚖️ <b>EDM NEDİR DOĞRUSU? (4:5)</b>\n📌 {manset_h}"
        kart_baslik = f"⚖️ <b>NEDİR DOĞRUSU İÇERİĞİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    elif format_turu == "vaka":
        rozet = "HUKUKİ VAKA ANALİZİ"
        dayanak = (otorite_verisi.get("yasal_dayanak") if (otorite_verisi and isinstance(otorite_verisi, dict) and otorite_verisi.get("yasal_dayanak")) else None) or (haber.get("kaynak") or "Emsal Karar & Yargıtay İçtihadı")
        album_caption = f"📂 <b>EDM HUKUKİ VAKA ANALİZİ (4:5)</b>\n📌 {manset_h}"
        kart_baslik = f"📂 <b>VAKA ANALİZİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    elif format_turu == "net_cevap":
        rozet = "NET CEVAP REHBERİ"
        dayanak = (otorite_verisi.get("yasal_dayanak") if (otorite_verisi and isinstance(otorite_verisi, dict) and otorite_verisi.get("yasal_dayanak")) else None) or (haber.get("kaynak") or "EDM Danışmanlık Masası")
        album_caption = f"❓ <b>EDM NET CEVAP REHBERİ (4:5)</b>\n📌 {manset_h}"
        kart_baslik = f"❓ <b>NET CEVAP REHBERİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    elif is_haber:
        rozet = rozet if rozet != "HUKUK & YATIRIM REHBERİ" else "GÜNCEL HABER & GÜNDEM"
        album_caption = f"📰 <b>EDM GÜNDEM // HABER REELS (9:16)</b>\n📌 {manset_h}"
        kart_baslik = f"📰 <b>GÜNCEL HABER BÜLTENİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    else:
        album_caption = f"🏛 <b>EDM OTORİTE CAROUSEL (4:5)</b>\n📌 {manset_h}"
        kart_baslik = f"🏛 <b>YENİ OTORİTE İÇERİĞİ ONAY BEKLİYOR (#{haber_id})</b>\n\n"
    return rozet, dayanak, album_caption, kart_baslik


def kart_metni(haber_id: int, haber: Dict[str, Any], uyarilar: List[str], gorsel_notu: str, kart_baslik: str,
               rozet: str, dayanak: str, manset_h: str) -> str:
    """Onay kartının gövdesi: görsel notu + denetim başlığı + künye + kopyalanabilir caption."""
    # 4. İnteraktif Onay Menüsü + Kopyalanabilir Caption (Görüntülerin hemen altına düşer)
    from ... import dogrula
    denetim_basligi = dogrula.uyari_basligi(uyarilar)
    teyit_notu_str = str(haber.get("kaynak_celiskisi") or "").strip()
    if not teyit_notu_str and isinstance(haber.get("detay_metni"), str):
        try:
            import json as _json
            _det = _json.loads(haber["detay_metni"])
            if isinstance(_det, dict):
                teyit_notu_str = str(_det.get("kaynak_celiskisi") or "").strip()
        except Exception:
            pass
    if teyit_notu_str and not uyarilar:
        denetim_basligi += f"ℹ️ <b>Çoklu kaynak teyit notu:</b> {html.escape(teyit_notu_str)}\n\n"
    if uyarilar:
        log.info("Denetim uyarıları (#%d): %s", haber_id, "; ".join(uyarilar))

    ham_caption = (haber.get("ig_caption") or haber.get("manset") or "").strip()
    ek_kw: Dict[str, Any] = {}
    if isinstance(haber.get("detay_metni"), str) and haber["detay_metni"].strip().startswith("{"):
        try:
            import json as _json_c
            _det_c = _json_c.loads(haber["detay_metni"])
            if isinstance(_det_c, dict) and str(_det_c.get("format_turu") or "").lower() not in ("sozluk", "sozluk_uret"):
                if _det_c.get("etkilesim_sorusu"):
                    ek_kw["etkilesim_sorusu"] = _det_c["etkilesim_sorusu"]
        except Exception:
            pass
    try:
        caption_metin = generate_text.caption_zenginlestir(
            ham_caption,
            kategori_kodu=haber.get("kategori"),
            platform="instagram",
            manset=haber.get("manset"),
            **ek_kw,
        )
    except Exception as e:  # noqa: BLE001 — caption süsü yüzünden onay kartı (düğmeler) hiç gitmesin
        log.warning("Caption zenginleştirilemedi (#%d), ham metin kullanılıyor: %s", haber_id, e)
        caption_metin = ham_caption

    puan_degeri = min(10, int(haber.get("onem_puani", 8))) if str(haber.get("onem_puani", "")).isdigit() else 8
    paylasim_val = haber.get("paylasim_puani")
    puan_ek = f" · Etkileşim {int(paylasim_val)}/10" if str(paylasim_val or "").isdigit() and int(paylasim_val or 0) > 0 else ""
    ozet_metin = str(haber.get("slayt_ozet") or haber.get("orijinal_ozet") or "").strip()
    ust_blok = (
        gorsel_notu
        + denetim_basligi
        + kart_baslik
        + f"<b>Kategori:</b> {html.escape(str(rozet), quote=False)}\n"
        f"<b>Dayanak:</b> {html.escape(str(dayanak), quote=False)}\n"
        f"<b>Manşet:</b> {manset_h}\n"
        f"<b>Önem Puanı:</b> {puan_degeri}/10{puan_ek}\n"
        f"<b>İçerik No:</b> #{haber_id}\n\n"
    )
    alt_satir = "<i>Bu içeriği onaylıyor musunuz? Kanalları seçip tek tıkla yayınlayabilirsiniz:</i>"
    ozet_kutu = ""
    if ozet_metin and (str(haber.get("orijinal_url") or "").startswith("http")):
        ozet_limiti = 220 if len(ust_blok) + len(caption_metin or "") > 3000 else 450
        kisa_ozet = html.escape(ozet_metin[:ozet_limiti], quote=False)
        ozet_kutu = f"<blockquote expandable>📰 {kisa_ozet}</blockquote>\n\n"

    caption_kutu = ""
    if caption_metin:
        tek_satir = " ".join(str(caption_metin).split())
        kisa_caption = tek_satir[:180].rstrip() + ("..." if len(tek_satir) > 180 else "")
        caption_kutu = (
            f"<blockquote>{html.escape(kisa_caption)}</blockquote>\n"
            "<i>Tam metin ve açıklama için 📝 Metinleri Gör'e bas.</i>\n\n"
        )

    return ust_blok + ozet_kutu + caption_kutu + alt_satir


def onay_butonlari(slayt_yollari: List[str], is_reels: bool, is_haber: bool) -> Dict[str, Any]:
    """Format türüne göre varsayılan kanal seçimli ana menü."""
    from .. import ayarlar

    kanallar = dict(ayarlar.varsayilan_kanallar() or {})
    if is_reels or is_haber:
        # Haber ve Reels içeriklerinde varsayılan: Reels AÇIK, IG Besleme KAPALI (Instabot standardı)
        kanallar["ig"] = False
        kanallar["reels"] = True
        butonlar = menuler.ana_menu(adet=len(slayt_yollari) if slayt_yollari else 3, kanallar=kanallar)
    else:
        # Otorite ve sözlük carousel içeriklerinde varsayılan: IG Besleme AÇIK, Reels KAPALI
        kanallar["ig"] = True
        kanallar["reels"] = False
        butonlar = menuler.ana_menu(adet=len(slayt_yollari) if slayt_yollari else 2, kanallar=kanallar)
    return butonlar


def _album_teslim_notu(album_res: Any, adet: int, slayt_urlleri: Optional[List[str]]) -> str:
    """Albüm Telegram'a tam ulaşmadıysa onay kartının başına konacak uyarı (boş metin = sorun yok).

    Görseller gelmediyse kullanıcı kartı kör onaylamasın; ImgBB bağlantıları varsa oradan açabilsin."""
    if album_res is True or (isinstance(album_res, list) and len(album_res) >= adet):
        return ""
    if isinstance(album_res, list) and album_res:
        satirlar = [f"⚠️ <b>Slaytların yalnız {len(album_res)}/{adet} tanesi iletilebildi.</b>"]
    else:
        satirlar = ["⚠️ <b>Slayt görselleri Telegram'a iletilemedi.</b>"]
    linkler = [f'<a href="{html.escape(str(u), quote=True)}">{i}. slayt</a>' for i, u in enumerate(slayt_urlleri or [], 1)]
    if linkler:
        satirlar.append("Görselleri buradan açabilirsiniz: " + " · ".join(linkler))
    satirlar.append("<i>Yayınlamadan önce görselleri kontrol edin; sorun varsa “🔄 Sıfırdan Yeniden Üret”.</i>")
    return "\n".join(satirlar) + "\n\n"


def _onay_kartini_gonder(kimlik: int | str, metin: str, butonlar: Dict[str, Any], manset_h: str,
                         tur: str) -> Optional[Dict[str, Any]]:
    """Düğmeli onay kartını gönderir. Uzun/bozuk metin yüzünden gitmezse kısa karta düşer: düğmeler HİÇBİR durumda
    kaybolmaz (kullanıcı kartı görmeden içerik onay kuyruğunda beklerdi). Yine de gitmezse hata günlüğüne yazar."""
    res = istemci.mesaj_gonder(metin, reply_markup=butonlar)
    if res:
        return res
    log.warning("Onay kartı gönderilemedi (%s #%s); kısa kart deneniyor", tur, kimlik)
    kisa = (f"📝 <b>İçerik #{kimlik} onay bekliyor</b>\n<b>Manşet:</b> {manset_h}\n\n"
            "<i>Ayrıntılı kart gönderilemedi; düğmeler aşağıda.</i>")
    res = istemci.mesaj_gonder(kisa, reply_markup=butonlar)
    if res:
        return res
    log.error("Onay kartı (%s #%s) Telegram'a iletilemedi", tur, kimlik)
    try:
        db.hata_kaydi_ekle("telegram.onay_karti", f"Onay kartı iletilemedi ({tur} #{kimlik})",
                           "Düğmeli onay kartı Telegram'a ulaşmadı.", "Telegram API cevap vermedi ya da kartı reddetti.",
                           "tur_tekrar", False, f"{tur} #{kimlik}")
    except Exception as e:  # noqa: BLE001
        log.warning("Kart hatası DB'ye yazılamadı: %s", e)
    return None
