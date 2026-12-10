"""
src/telegram/menuler_panel.py — Slayt/format seçimi, kontrol merkezi, duraklatma ve ayar menüleri.

Katman 1 (kural): saf düğme üreticileri (`ayar_menusu` yalnız `src.ayar`dan okur).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)


def slayt_secim_menusu(adet: int = 2, kanallar: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """Instabot slayt düzenleme ve format seçim alt menüsü."""
    tuslar = []
    if adet > 1:
        toplam = min(adet, 10)
        for bas in range(1, toplam + 1, 5):
            satir = [{"text": str(i), "callback_data": f"slayt:{i}:{adet}"} for i in range(bas, min(bas + 5, toplam + 1))]
            tuslar.append(satir)
    tuslar.extend([
        [
            {"text": "📰 DailyBrief Haber", "callback_data": "format_uygula:dailybrief"},
            {"text": "📖 Sözlük Formatı", "callback_data": "format_uygula:sozluk"},
        ],
        [
            {"text": "⚖️ Nedir Doğrusu?", "callback_data": "format_uygula:nedir_dogrusu"},
            {"text": "📂 Örnek Olay", "callback_data": "format_uygula:vaka"},
        ],
        [
            {"text": "❓ Net Cevap", "callback_data": "format_uygula:net_cevap"},
            {"text": "🎬 9:16 Dikey Reels", "callback_data": "format_uygula:reels"},
        ],
        [
            {"text": "🏛️ Klasik Otorite (B1)", "callback_data": "format_uygula:b1"},
            {"text": "← Geri", "callback_data": f"geri:{adet}"},
        ],
    ])
    return {"inline_keyboard": tuslar}


def slayt_islem_menusu(sira: int, adet: int, kanallar: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """Seçilen slayt için yapılabilecekler (sıralama, silme, metin ve başlık aksiyonları)."""
    tuslar: List[List[Dict[str, str]]] = []
    if adet > 1:
        if sira > 1:
            tuslar.append([{"text": f"🔝 {sira}. Slaytı EN BAŞA Al (Manşet Yap)", "callback_data": f"slayt_basa:{sira}"}])
        sira_satiri = []
        if sira > 1:
            sira_satiri.append({"text": "⬆️ 1 Yukarı Taşı", "callback_data": f"slayt_yukari:{sira}"})
        if sira < adet:
            sira_satiri.append({"text": "⬇️ 1 Aşağı Taşı", "callback_data": f"slayt_asagi:{sira}"})
        if sira_satiri:
            tuslar.append(sira_satiri)

    tuslar.extend([
        [{"text": f"🔥 {sira}. Slayt: Başlığı Daha Çarpıcı Yap", "callback_data": f"slayt_carpici:{sira}"}],
        [{"text": f"✍️ {sira}. Slayt: Başlığı Elle Düzenle (Reply)", "callback_data": f"slayt_elle:{sira}"}],
        [
            {"text": f"➕ {sira}. Slayt: Metni Uzat", "callback_data": f"slayt_uzat:{sira}"},
            {"text": f"➖ {sira}. Slayt: Metni Kısalt", "callback_data": f"slayt_kisalt:{sira}"},
        ],
    ])
    if adet > 2:
        tuslar.append([{"text": f"🗑 {sira}. Slaytı Çıkar", "callback_data": f"slayt_sil:{sira}"}])

    tuslar.append([{"text": "← Slayt Seçimine Dön", "callback_data": f"slayt_menu:{adet}"}])
    return {"inline_keyboard": tuslar}


def format_secim_menusu(haber_id: int) -> Dict[str, Any]:
    """İçeriğin görsel formatını tek tıkla değiştirmek için sunulan menü."""
    return {
        "inline_keyboard": [
            [
                {"text": "📰 DailyBrief Haber", "callback_data": f"format_uygula:dailybrief:{haber_id}"},
                {"text": "📖 EDM Sözlük", "callback_data": f"format_uygula:sozluk:{haber_id}"},
            ],
            [
                {"text": "⚖️ Nedir Doğrusu?", "callback_data": f"format_uygula:nedir_dogrusu:{haber_id}"},
                {"text": "📂 Örnek Olay", "callback_data": f"format_uygula:vaka:{haber_id}"},
            ],
            [
                {"text": "❓ Net Cevap", "callback_data": f"format_uygula:net_cevap:{haber_id}"},
                {"text": "🎬 9:16 Dikey Reels", "callback_data": f"format_uygula:reels:{haber_id}"},
            ],
            [
                {"text": "🏛️ Klasik Otorite (B1)", "callback_data": f"format_uygula:b1:{haber_id}"},
            ],
            [
                {"text": "← Onay Menüsüne Dön", "callback_data": f"onay_menu_don:haber:{haber_id}"},
            ],
        ]
    }


def kontrol_merkezi_menusu(duraklatildi: bool = False, kalan_sure: str = "") -> Dict[str, Any]:
    """Telegram /panel ve /menu komutları için sade ana kontrol paneli (sık kullanılanlar)."""
    return {
        "inline_keyboard": [
            [
                {"text": "📰 Günün Gönderisi", "callback_data": "hizli_uret:rotasyon"},
                {"text": "🎬 Reels (9:16)", "callback_data": "hizli_uret:reels"},
            ],
            [
                {"text": "🌐 Taze Haber", "callback_data": "hizli_uret:haber"},
                {"text": "📖 Sözlük", "callback_data": "hizli_uret:sozluk"},
            ],
            [
                {"text": "🔥 Popüler", "callback_data": "populer_tara"},
                {"text": "☕ Bülten", "callback_data": "bulten_derle"},
            ],
            [
                {"text": "📊 Durum & Takvim", "callback_data": "durum"},
                {"text": "📰 Son Postlar", "callback_data": "sonpostlar"},
            ],
            [
                {"text": "⚙️ Ayarlar", "callback_data": "ayar"},
                {"text": "🔧 Sistem & Diğer", "callback_data": "panel_sistem"},
            ],
        ]
    }


def kontrol_sistem_menusu(duraklatildi: bool = False, kalan_sure: str = "") -> Dict[str, Any]:
    """Seyrek formatlar ve sistem yönetim araçları alt sekmesi."""
    duraklat_butonu = (
        {"text": f"▶️ Devam Et ({kalan_sure})", "callback_data": "devam_et"}
        if duraklatildi
        else {"text": "⏸️ Duraklat", "callback_data": "duraklat_menu"}
    )
    return {
        "inline_keyboard": [
            [
                {"text": "⚖️ Nedir Doğrusu?", "callback_data": "hizli_uret:nedir_dogrusu"},
                {"text": "📂 Vaka Analizi", "callback_data": "hizli_uret:vaka"},
            ],
            [
                {"text": "❓ Net Cevap", "callback_data": "hizli_uret:net_cevap"},
                {"text": "🏛️ Klasik (B1)", "callback_data": "hizli_uret:b1"},
            ],
            [
                {"text": "🤖 Mod (Oto/Onaylı)", "callback_data": "mod_degistir"},
                duraklat_butonu,
            ],
            [
                {"text": "🩺 Sağlık", "callback_data": "saglik_testi"},
                {"text": "📈 Kota Raporu", "callback_data": "kota_goster"},
                {"text": "🔄 Havuz", "callback_data": "havuz_durum"},
            ],
            [
                {"text": "⏰ Planlar", "callback_data": "planlar"},
                {"text": "⏰ Hatırlat", "callback_data": "hatirlat_tetikle"},
                {"text": "📋 Komutlar", "callback_data": "komut_guncelle"},
            ],
            [
                {"text": "⌨️ Alt Menü", "callback_data": "altmenu_ac"},
                {"text": "← Ana Panel", "callback_data": "panel"},
            ],
        ]
    }


def kalici_alt_menu_klavyesi() -> Dict[str, Any]:
    """Ekranın en altında duran sade 2x2 hızlı erişim klavyesi (ReplyKeyboardMarkup)."""
    return {
        "keyboard": [
            [{"text": "⚡ Son Dakika"}, {"text": "✍️ Günün Gönderisi"}],
            [{"text": "🎛 Kontrol Paneli"}, {"text": "📊 Durum"}],
        ],
        "resize_keyboard": True,
        "is_persistent": False,
        "input_field_placeholder": "Komut seçin, haber linki yapıştırın veya fotoğraflı metin atın...",
    }


def cope_secim_menusu(adet: int = 2, kanallar: Optional[Dict[str, bool]] = None) -> Dict[str, Any]:
    """Red sebebi kayıt menüsü (db.red_gunlugu tablosunu besler)."""
    from . import menuler
    return {
        "inline_keyboard": [
            *menuler.kanal_butonlari(kanallar),
            [{"text": "❌ Olgusal hata / yanlış bilgi", "callback_data": "cope_neden:hata"}],
            [
                {"text": "😐 İlgi çekmez / sıkıcı", "callback_data": "cope_neden:ilgisiz"},
                {"text": "🔁 Zaten paylaştık", "callback_data": "cope_neden:tekrar"},
            ],
            [
                {"text": "🖼 Görsel kötü / alakasız", "callback_data": "cope_neden:gorsel"},
                {"text": "✍️ Başlık / metin kötü", "callback_data": "cope_neden:dil"},
            ],
            [
                {"text": "⚠️ Hassas / riskli konu", "callback_data": "cope_neden:riskli"},
                {"text": "🗑️ Sebepsiz çöpe at", "callback_data": "cope_at", "style": "danger"},
            ],
            [{"text": "↩️ Ana Menüye Dön", "callback_data": f"geri:{adet}"}],
        ]
    }


def duraklatma_secenekleri_menusu() -> Dict[str, Any]:
    """Duraklatma süresi seçim menüsü."""
    return {
        "inline_keyboard": [
            [
                {"text": "⏸️ 1 Saat Duraklat", "callback_data": "duraklat:1"},
                {"text": "⏸️ 6 Saat Duraklat", "callback_data": "duraklat:6"},
            ],
            [
                {"text": "⏸️ 24 Saat Duraklat", "callback_data": "duraklat:24"},
                {"text": "⏸️ Süresiz Duraklat", "callback_data": "duraklat:0"},
            ],
            [
                {"text": "← Kontrol Paneline Dön", "callback_data": "panel"},
            ],
        ]
    }


def ayar_menusu() -> Dict[str, Any]:
    """Çalışma ayarları interaktif toggle menüsü."""
    try:
        from .. import ayar
        return ayar.ayar_menusu()
    except Exception as e:
        log.warning("Ayar menüsü üretilemedi: %s", e)
        return {"inline_keyboard": [[{"text": "← Kontrol Paneli", "callback_data": "panel"}]]}
