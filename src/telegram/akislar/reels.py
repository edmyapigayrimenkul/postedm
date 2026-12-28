"""
src/telegram/akislar/reels.py — Reels içeriği hazırlama ve onaya sunma.

Katman 4 (akış). Konudan Reels metni üretir, slaytları çizer, `onay.haber_onayina_sun` ile onaya sunar.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timezone
from typing import Optional

from ... import config, db, generate_text, konu_bankasi
from .. import ayarlar, istemci
from . import havuz, kapi, onay, zamanli

log = logging.getLogger(__name__)


def reels_aralik_gun() -> int:
    """Zamanlanmış akşam Reels turunun asgari aralığı (varsayılan 3 gün)."""
    try:
        return max(1, int(config.ayar_al("genel.reels_aralik_gun", 3) or 3))
    except (TypeError, ValueError):
        return 3


def reels_zamanli_gunu_mu() -> bool:
    """Zamanlanmış 19:00 Reels turu bugün çalışmalı mı? Elle `/reels` bu kurala takılmaz."""
    son = db.ayar_oku("reels_zamanli_son_gun")
    if not son:
        return True
    try:
        gecen = (date.fromisoformat(zamanli._tr_bugun()) - date.fromisoformat(str(son))).days
    except ValueError:
        return True
    return gecen < 0 or gecen >= reels_aralik_gun()


def reels_zamanli_isaretle() -> None:
    """Zamanlanmış akşam Reels turunun bugün teslim edildiğini kaydeder."""
    db.ayar_yaz("reels_zamanli_son_gun", zamanli._tr_bugun())


def reels_slotu_hazirla_ve_sun(oto_yayin: Optional[bool] = None) -> bool:
    """Seçenek A akşam Reels slotu: nedir_dogrusu ⇄ vaka döngüsünden 9:16 dikey Reels üretir."""
    zamanli_tur = oto_yayin is True
    if zamanli_tur and not reels_zamanli_gunu_mu():
        log.info("Zamanlanmış Reels bugün atlanıyor: %d günde bir çıkar.", reels_aralik_gun())
        return True
    aktif_oto = bool(oto_yayin)
    if aktif_oto and not ayarlar.oto_yayin_modu_acik_mi():
        istemci.mesaj_gonder("ℹ️ Yarı otomatik (onaylı) mod aktif: akşam Reels içeriği onayınıza sunuluyor.")
        aktif_oto = False
    havuzdan = havuz.havuzdan_sun("reels", oto_yayin=True) if aktif_oto else havuz.havuzdan_sun("reels")
    if havuzdan is not None:
        if zamanli_tur and havuzdan:
            reels_zamanli_isaretle()
        return havuzdan
    secilen = konu_bankasi.siradaki_reels_format()
    log.info("Akşam Reels slotu — döngüdeki format: %s (Otomatik yayın: %s)", secilen, aktif_oto)
    basarili = reels_hazirla_ve_sun(format_turu=secilen, oto_yayin=aktif_oto if oto_yayin is not None else None)
    if basarili:
        konu_bankasi.reels_format_kaydet(secilen)
        if zamanli_tur:
            reels_zamanli_isaretle()
    return basarili


def reels_hazirla_ve_sun(
    konu_kodu: Optional[str] = None,
    format_turu: Optional[str] = None,
    oto_yayin: Optional[bool] = None,
) -> bool:
    """Konu bankasından dikey Reels videosu üretip onaya sunar (bkz. _reels_hazirla_ve_sun)."""
    from ... import yeni_formatlar
    try:
        return _reels_hazirla_ve_sun(konu_kodu=konu_kodu, format_turu=format_turu, oto_yayin=oto_yayin)
    except yeni_formatlar.EksikIcerik as e:
        log.warning("Reels eksik alan yüzünden durdu: %s", e)
        kapi._eksik_icerik_bildir(None, e)
        return False


def _reels_hazirla_ve_sun(
    konu_kodu: Optional[str] = None,
    format_turu: Optional[str] = None,
    oto_yayin: Optional[bool] = None,
) -> bool:
    """
    Konu bankasından sıradaki konudan 9:16 dikey Reels içeriği üretir,
    slaytları Telegram grubuna görsel olarak gönderir ve haberle birebir aynı
    onay kartı ve buton yapısıyla onaya sunar (oto_yayin aktif ve denetim temizse otomatik yayınlar).
    """
    hedef_fmt = format_turu or "reels"
    konu = konu_bankasi.sonraki_konu(format_turu=hedef_fmt) if not konu_kodu else next((k for k in konu_bankasi.havuzu_yukle() if k["kod"] == konu_kodu), None)
    if not konu:
        istemci.mesaj_gonder("⚠️ Konu bankasında uygun konu bulunamadı.")
        return False

    konu_reels = dict(konu)
    veri = generate_text.konudan_uret(konu_reels, format_turu=format_turu) if format_turu else generate_text.konudan_uret(konu_reels)
    if not veri:
        istemci.mesaj_gonder("❌ Gemini metin üretemedi.")
        return False

    if format_turu:
        veri["bicim"] = format_turu
    veri["format_turu"] = "reels"
    konu_kodu_val = konu["kod"] if not konu_kodu else konu_kodu
    orijinal_url = f"edm://reels/{konu_kodu_val}/{int(time.time())}"
    simdi = datetime.now(timezone.utc).isoformat()
    manset = generate_text.manset_birlestir(veri) or konu["baslik"]

    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'yeni')""",
            (
                f"EDM Reels // {konu_kodu_val}",
                konu["baslik"],
                orijinal_url,
                konu.get("aci", ""),
                simdi,
                konu.get("onem_puani", 8),
                "REELS",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
            ),
        )
        haber_id = cur.lastrowid
        conn.commit()

    konu_bankasi.kullanildi_isaretle(konu_kodu_val, haber_id=haber_id, format_turu=hedef_fmt)
    if oto_yayin is None:
        return onay.haber_onayina_sun(haber_id)
    return onay.haber_onayina_sun(haber_id, oto_yayin=oto_yayin)
