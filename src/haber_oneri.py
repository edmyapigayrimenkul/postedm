"""
haber_oneri.py — Taze emlak haberlerini Telegram'a ÖNERİ olarak düşürür.

2026-09-24 kararı: içerik günde bir; emlak haberleri içerikten bağımsız, günde
birkaç kez taranıp gruba öneri olarak gelir. Hangi haberin içeriğe çevrileceğine
insan karar verir ("📝 İçeriğe çevir"), sistem değil.

Neden triyaj burada yok: eski akışta LLM triyajı haberi hem süzüyor hem içeriğe
çeviriyordu ve 14 günde 98 haberin hiçbiri geçmedi; tek "haber" diye çıkanlar
iki deneme kaydıydı (#170, #171). Öneri ucuz ve kural tabanlı; triyaj yalnızca
insan "İçeriğe çevir" dediğinde çalışır ve orada da haberde doğrulanabilir bir
kural/süre/oran yoksa içerik üretmeyi reddeder.

Tarih her öneride yazılır: haberin yaşı, içeriğe çevirip çevirmeme kararının
yarısıdır.

2026-09-26 kararı: öneri Instabot'un öneri taslağıyla aynı biçimde gelir — günde
iki tur, tek mesajda en fazla beş numaralı başlık (bağlantılı, tek cümlelik özet,
kaynak · sütun · tarih · /incele). Numaralarla çoklu seçim yapılır, "▶️ Hazırla"
seçilenleri sırayla içeriğe çevirir. Seçim Worker'da yapılır, GitHub'a gitmez.
"""

from __future__ import annotations

import html
import json
import logging
import os
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from . import aday, config, db, fetch_article, fetch_news, generate_text, otomatik_onay, secim, sutun

log = logging.getLogger(__name__)

# Kural tabanlı önem puanı (haber_puanlama). Öneriye insan/otomasyon baktığı için config'den okunur.
ONERI_ESIGI = config.ayar_al("haberler.onem_puani_esigi", 6)
TAZELIK_SAAT = config.ayar_al("haberler.yayin_yasi_siniri_saat", 36)
TUR_BASI_AZAMI = config.ayar_al("haberler.gunluk_azami_oneri", 5)      # Tek mesajda en fazla 5 haber (1️⃣–5️⃣)
GUNLUK_AZAMI = int(config.ayar_al("haberler.gunluk_toplam_oneri_azami", 50) or 50)  # Saatlik akış için esnek üst öneri tavanı
OTO_GUNLUK_ASGARİ = 1
OTO_GUNLUK_AZAMI = 3
OTO_AZAMI_HAZIRLIK = 6
_RAKAMLAR = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
_OTO_ELENDI_ANAHTAR = "oto_elendi_idler"

_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
          "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
TR = timezone(timedelta(hours=3))

_DURAK_KELIMELER: Set[str] = {
    "ve", "ile", "veya", "bir", "bu", "şu", "o", "da", "de", "ta", "te",
    "icin", "için", "gibi", "kadar", "sonra", "once", "önce", "gore", "göre",
    "cok", "çok", "daha", "en", "mi", "mı", "mu", "mü", "ne", "nasil", "nasıl",
    "neden", "kim", "her", "tum", "tüm", "olan", "olarak", "etti", "oldu", "dedi",
    "yeni", "son", "dakika",
}


def _haber_kelimeleri(baslik: str) -> Set[str]:
    """Başlıktan bağlaç ve durak kelimeleri ayıklar, anlamlı gövde kümesini döner."""
    temiz = re.sub(r"[^\w\s]", " ", (baslik or "").lower())
    return {k for k in temiz.split() if len(k) >= 3 and k not in _DURAK_KELIMELER}


def _ayni_konu_mu(k1: Set[str], k2: Set[str]) -> bool:
    """İki başlığın aynı olayı/haberi işleyip işlemediğini Jaccard ve ortak kelimeyle denetler."""
    if not k1 or not k2:
        return False
    kesisim = len(k1 & k2)
    birlesim = len(k1 | k2)
    return (kesisim / birlesim >= 0.35) or (kesisim >= 3)


def tarih_metni(iso: Optional[str], simdi: Optional[datetime] = None) -> str:
    """'2026-09-24T11:05:00+00:00' → '24 Eylül 2026 Perşembe, 14:05 · 3 saat önce' (TR saati)."""
    try:
        dt = datetime.fromisoformat(str(iso))
    except (TypeError, ValueError):
        return "tarih bilinmiyor"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    yerel = dt.astimezone(TR)
    simdi = simdi or datetime.now(timezone.utc)
    fark = simdi - dt
    saat = int(fark.total_seconds() // 3600)
    if fark.total_seconds() < 3600:
        yas = f"{max(1, int(fark.total_seconds() // 60))} dakika önce"
    elif saat < 48:
        yas = f"{saat} saat önce"
    else:
        yas = f"{saat // 24} gün önce"
    return (f"{yerel.day} {_AYLAR[yerel.month - 1]} {yerel.year} {_GUNLER[yerel.weekday()]}, "
            f"{yerel:%H:%M} · {yas}")


def tarih_kisa(iso: Optional[str], simdi: Optional[datetime] = None) -> str:
    """Listede tek satıra sığan tarih: '24 Eylül 14:05 · 3 saat önce' (TR saati)."""
    uzun = tarih_metni(iso, simdi)
    if uzun == "tarih bilinmiyor":
        return uzun
    gun, _, yas = uzun.partition(" · ")
    parca = gun.split(" ")  # ['24', 'Eylül', '2026', 'Perşembe,', '14:05']
    return f"{parca[0]} {parca[1]} {parca[-1]} · {yas}"


def _gunluk_sayac_anahtari(simdi: datetime) -> str:
    return simdi.astimezone(TR).date().isoformat()


def _bugun_onerilen(simdi: datetime) -> int:
    ham = str(db.ayar_oku("haber_oneri_gunluk") or "")
    gun, _, sayi = ham.partition(":")
    return int(sayi) if gun == _gunluk_sayac_anahtari(simdi) and sayi.isdigit() else 0


def _sayaci_artir(simdi: datetime, adet: int) -> None:
    db.ayar_yaz("haber_oneri_gunluk", f"{_gunluk_sayac_anahtari(simdi)}:{_bugun_onerilen(simdi) + adet}")


def bugunku_haber_oto_sayisi() -> int:
    """Bugün (TR günü) otomatik/tekil yayınlanmış haber sayısını döner (kotalar buna bakar)."""
    try:
        with db._baglanti_al() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM haberler "
                "WHERE COALESCE(son_dakika, 0) = 1 AND durum = 'yayinlandi' "
                "AND date(COALESCE(gonderim_zamani, yayin_zamani, eklenme_tarihi), '+3 hours') = date('now', '+3 hours')"
            ).fetchone()
            return int(row[0]) if row else 0
    except Exception:
        return 0


def _oneri_genis_ozet(h: Dict[str, Any], kuru: bool = False) -> str:
    """Öneri kartı genişleyen bloğu için tam makaleden zenginleştirilmiş özet döner."""
    govde = (h.get("makale_metni") or "").strip()
    url = str(h.get("orijinal_url") or h.get("link") or "").strip()
    baslik = str(h.get("orijinal_baslik") or h.get("baslik_orj") or "").strip()
    if len(govde) < 120 and not kuru and not config.test_modu() and url.startswith("http"):
        try:
            cekilen = fetch_article.makale_metni_cek(url, baslik=baslik, zaman_asimi=8)
            if cekilen and len(cekilen.strip()) >= 120:
                govde = cekilen.strip()
                if h.get("id"):
                    db.haber_guncelle(int(h["id"]), makale_metni=govde)
                h["makale_metni"] = govde
        except Exception as e:
            log.debug("Öneri özeti çekilemedi #%s: %s", h.get("id"), e)

    if len(govde) >= 120:
        satirlar = [s.strip() for s in re.split(r"\n+", govde) if s.strip() and not s.strip().startswith("[")]
        temiz = " ".join(satirlar)
        if baslik and temiz.lower().startswith(baslik.lower()):
            temiz = temiz[len(baslik):].lstrip(" :.-—")
        if temiz:
            return temiz[:480]
    return str(h.get("slayt_ozet") or h.get("orijinal_ozet") or h.get("ozet_orj") or "")


def toplu_haberleri_puanla(taze_saat: int = 12, azami_aday: int = 24) -> int:
    """Havuzdaki taze ve henüz LLM puanı almamış haberleri TEK Gemini çağrısıyla puanlar."""
    if config.test_modu():
        return 0
    with db._baglanti_al() as conn:
        sinir = (datetime.now(timezone.utc) - timedelta(hours=taze_saat)).isoformat()
        havuz = [
            dict(r) for r in conn.execute(
                """SELECT * FROM haberler
                   WHERE durum IN ('yeni', 'onerildi')
                     AND COALESCE(kategori, '') != 'rehber'
                     AND COALESCE(sadece_tur, 0) = 0
                     AND COALESCE(paylasim_puani, 0) = 0
                     AND COALESCE(yayin_tarihi, eklenme_tarihi) >= ?
                   ORDER BY id DESC LIMIT 120""",
                (sinir,),
            ).fetchall()
        ]
    if not havuz:
        return 0
    secilen = secim.oneri_adaylari(havuz, config.AYARLAR, azami=int(config.ayar_al("genel.oneri_aday_adedi", azami_aday) or azami_aday))
    if not secilen:
        return 0
    puanlar = generate_text.basliklari_puanla(secilen, config.AYARLAR)
    if puanlar:
        for hid, (onem, paylasim) in puanlar.items():
            try:
                # Paylaşım 0 dönerse her saat başı yeniden Gemini çağrısı tetiklenmesin
                db.haber_guncelle(int(hid), onem_puani=int(onem), paylasim_puani=max(1, int(paylasim)))
            except Exception as e:
                log.debug("Puan DB güncelleme hatası #%s: %s", hid, e)
        for h in secilen:
            hid = int(h["id"])
            if hid not in puanlar:
                try:
                    db.haber_guncelle(hid, paylasim_puani=1)
                except Exception as e:
                    log.debug("Eksik puan işaretleme hatası #%s: %s", hid, e)
    return len(puanlar)


def _govde_dolu(h: Dict[str, Any]) -> bool:
    return len(str(h.get("makale_metni") or "").strip()) >= 200


def _temsilci_tercih_edilir_mi(
    mevcut: Dict[str, Any], aday: Dict[str, Any], elendi_set: Set[int],
) -> bool:
    """Küme temsilcisinde elenmemiş ve gövdesi tam haber kaynağını önceler."""
    m_elendi = int(mevcut.get("id") or 0) in elendi_set
    a_elendi = int(aday.get("id") or 0) in elendi_set
    if m_elendi != a_elendi:
        return m_elendi and not a_elendi
    if not _govde_dolu(mevcut) and _govde_dolu(aday):
        return int(aday.get("onem_puani") or 0) >= int(mevcut.get("onem_puani") or 0) - 1
    return False


def _kume_tekillestir(
    ham_adaylar: List[Dict[str, Any]],
    elendi_idler: Optional[Set[int]] = None,
) -> List[Dict[str, Any]]:
    """Konu bazlı kümeleme + mutabakat sayımı (elenmemiş ve tam gövdeli temsilci seçilir)."""
    elendi_set = set(elendi_idler or ())
    ham_adaylar.sort(
        key=lambda h: (secim.gizli_oncelik(h, config.AYARLAR), h.get("yayin_tarihi") or ""),
        reverse=True,
    )
    kume_listesi: List[Tuple[Dict[str, Any], Set[str], Tuple[Set[str], Set[str]]]] = []
    for h in ham_adaylar:
        bas = h.get("orijinal_baslik") or h.get("baslik_orj") or ""
        kelimeler = _haber_kelimeleri(bas)
        imza = secim.konu_imzasi(bas)
        eslesen_idx: Optional[int] = None
        for idx, (_, kok_kelimeler, kok_imza) in enumerate(kume_listesi):
            if _ayni_konu_mu(kelimeler, kok_kelimeler) or secim.olay_tekrari_mi(imza, kok_imza, ortak_esik=2, gecmis_esik=3):
                eslesen_idx = idx
                break
        if eslesen_idx is not None:
            kok_h, kok_kelimeler, kok_imza = kume_listesi[eslesen_idx]
            yeni_mut = kok_h.get("mutabakat", 1) + 1
            if _temsilci_tercih_edilir_mi(kok_h, h, elendi_set):
                h["mutabakat"] = yeni_mut
                kume_listesi[eslesen_idx] = (h, kelimeler, imza)
            else:
                kok_h["mutabakat"] = yeni_mut
        else:
            h["mutabakat"] = 1
            kume_listesi.append((h, kelimeler, imza))

    tekil = [kok_h for kok_h, _, _ in kume_listesi]
    tekil.sort(
        key=lambda h: (secim.gizli_oncelik(h, config.AYARLAR, mutabakat=h.get("mutabakat", 1)), h.get("yayin_tarihi") or ""),
        reverse=True,
    )
    return tekil


def adaylari_sec(limit: int, offset: int = 0) -> List[Dict[str, Any]]:
    """Önerilecek haberler: taze, rehber değil, eşiği geçen; `gizli_oncelik` + mutabakat sıralı.

    Aynı konuyu işleyen farklı ajans haberleri kümelenir; en yüksek puanlı olan
    aday listesine girerken diğerleri 'mutabakat' (consensus) sayacını artırır.
    """
    esik = config.ayar_al("haberler.onem_puani_esigi", ONERI_ESIGI)
    pay_esik = int(config.ayar_al("genel.paylasim_esigi", 8) or 8)
    pay_taban = int(config.ayar_al("genel.paylasim_taban_onem", 5) or 5)
    ham_adaylar = []
    for h in db.bekleyen_haberleri_getir(limit=max(200, limit + offset)):
        if (h.get("kategori") or "") == "rehber":
            continue  # rehber makaleleri haftalık konu madenciliğine gidiyor
        yas = fetch_news._saat_farki_saat(h.get("yayin_tarihi") or h.get("eklenme_tarihi") or "")
        if yas > TAZELIK_SAAT:
            continue
        puan = int(h.get("onem_puani") or 0)
        paylasim = int(h.get("paylasim_puani") or 0)
        muaf = pay_esik > 0 and paylasim >= pay_esik and puan >= pay_taban
        if puan < esik and not muaf:
            continue
        ham_adaylar.append(h)

    tekil_adaylar = _kume_tekillestir(ham_adaylar, elendi_idler=_oto_elendi_oku())
    return tekil_adaylar[offset:offset + max(0, limit)]


def _tek_cumle(metin: str, azami: int = 180) -> str:
    """Özetin ilk cümlesi; Instabot'taki gibi başlığın altında tek satırlık 💬."""
    metin = " ".join((metin or "").split())
    cumle = metin.split(". ")[0].rstrip(".") + "." if metin else ""
    if len(cumle) > azami:
        cumle = cumle[:azami].rsplit(" ", 1)[0] + "…"
    return cumle


def oneri_listesi_mesaji(haberler: List[Dict[str, Any]], offset: int = 0) -> Tuple[str, Dict[str, Any]]:
    """Instabot'un öneri taslağı: tek mesaj, numaralı başlıklar, çoklu seçim düğmeleri.

    callback_data yalnızca haber id'si taşır (64 bayt sınırı); başlık düğme
    metninde bile yok, numara yeter. Seçim sayacı ("Hazırla (n)") Worker'da güncellenir.
    Telegram modern <blockquote expandable> kutusu ile spot, künye ve mutabakat rozeti taşır.
    """
    satirlar = ["📰 <b>Günün Öne Çıkan Haber Adayları</b>", ""]
    secim, incele = [], []
    gosterilecek = haberler[:len(_RAKAMLAR)]
    for i, h in enumerate(gosterilecek):
        rakam = _RAKAMLAR[i]
        puan = f"[{h['onem_puani']}] " if h.get("onem_puani") is not None else ""
        baslik = html.escape(h.get("orijinal_baslik") or "")
        url = str(h.get("orijinal_url") or "")
        if url.startswith("http"):
            satirlar.append(f"{rakam} <a href=\"{html.escape(url, quote=True)}\"><b>{puan}{baslik}</b></a>")
        else:
            satirlar.append(f"{rakam} <b>{puan}{baslik}</b>")
        ham_baslik = (h.get("orijinal_baslik") or "").lower()
        spot = _tek_cumle(h.get("makale_metni") or h.get("orijinal_ozet") or "")
        spot_str = f"💬 <i>{html.escape(spot)}</i>\n" if (spot and spot.lower().rstrip(".…") not in ham_baslik and ham_baslik not in spot.lower()) else ""
        sutun_adi = sutun.SUTUN_ADLARI.get(sutun.sutun_bul(h.get("kategori")) or "", "")
        kunye = " · ".join(html.escape(x) for x in (h.get("kaynak") or "", sutun_adi) if x)
        rozetler = []
        mut = h.get("mutabakat") or 1
        if mut >= 2:
            rozetler.append(f"🔥 {mut} kaynak")
        if int(h.get("paylasim_puani") or 0) >= 8:
            rozetler.append("💾 paylaşımlık")
        if h.get("_oto_rozet"):
            rozetler.append(str(h["_oto_rozet"]))
        rozet_str = (" · " + " · ".join(rozetler)) if rozetler else ""
        tarih_str = f" · 🗓 {tarih_kisa(h.get('yayin_tarihi'))}" if h.get("yayin_tarihi") else ""
        satirlar.append(
            f"<blockquote expandable>{spot_str}"
            f"📌 <i>{kunye}</i>{rozet_str}{tarih_str} · <code>/incele_{h['id']}</code></blockquote>"
        )
        satirlar.append("")
        secim.append({"text": rakam, "callback_data": f"sec:{h['id']}"})
        incele.append({"text": f"🔍 {i + 1}", "callback_data": f"incele:{h['id']}"})
    satirlar.append("<i>Numaralara basarak haber seçebilir, 🔍 butonlarıyla veya /incele &lt;id&gt; "
                    "ile detaylarını önizleyebilirsin.</i>")

    ileri_offset = offset + len(gosterilecek)
    klavye = {"inline_keyboard": [
        secim,
        incele,
        [{"text": "▶️ Hazırla (0)", "callback_data": "hazirla_secilenler"}],
        [
            {"text": "🔄 Başka Öner", "callback_data": f"oneri_baska:{ileri_offset}"},
            {"text": "❌ Hiçbiri", "callback_data": "oneri_gec"},
        ],
    ]}
    return "\n".join(satirlar), klavye


def _oto_elendi_oku() -> Set[int]:
    try:
        ham = json.loads(str(db.ayar_oku(_OTO_ELENDI_ANAHTAR) or "[]"))
        return {int(x) for x in ham if str(x).isdigit()}
    except Exception:
        return set()


def _oto_elendi_ekle(haber_id: int) -> None:
    if not haber_id:
        return
    try:
        mevcut = list(_oto_elendi_oku())
        if int(haber_id) not in mevcut:
            mevcut.append(int(haber_id))
        db.ayar_yaz(_OTO_ELENDI_ANAHTAR, json.dumps(mevcut[-150:]))
    except Exception:
        pass


def _haber_hazirla_ve_dogrula(haber_id: int) -> Optional[Dict[str, Any]]:
    """Haber için gövde + basın görseli + triyaj + metin üretir, güncel DB kaydını döner."""
    from . import haber_triyaj
    haber = db.haber_getir(haber_id)
    if not haber:
        return None
    _oneri_genis_ozet(haber, kuru=False)
    url = str(haber.get("orijinal_url") or "").strip()
    if not haber.get("detay_metni") or not haber.get("manset"):
        govde = str(haber.get("makale_metni") or "").strip()
        if len(govde) < 200:
            ozet = str(haber.get("orijinal_ozet") or "").strip()
            if len(ozet) >= 240:
                log.info(
                    "Haber #%s tam metin kısa (%d krk), zengin RSS özeti kullanılıyor (%d krk).",
                    haber_id, len(govde), len(ozet),
                )
                haber["makale_metni"] = ozet
            else:
                log.info("Haber #%s tam makale metni alınamadığı için oto-üretim atlanıyor (%d krk).", haber_id, len(govde))
                db.haber_guncelle(haber_id, golge_karar=f"oto_atla | bos_govde:{len(govde)}")
                return None
    if not haber.get("gorsel_url") and not config.test_modu() and url.startswith("http"):
        try:
            gorsel_adaylar = fetch_article.haber_gorsel_adaylari_cek(
                url, baslik=str(haber.get("orijinal_baslik") or "")
            )
            if gorsel_adaylar and gorsel_adaylar[0].get("url"):
                sec_url = str(gorsel_adaylar[0]["url"])
                db.haber_guncelle(haber_id, gorsel_url=sec_url, gorsel_kaynagi="haber")
                haber["gorsel_url"] = sec_url
                haber["gorsel_kaynagi"] = "haber"
        except Exception as e:
            log.debug("Haber görsel adayı çekilemedi #%s: %s", haber_id, e)
    if not haber.get("detay_metni") or not haber.get("manset"):
        brief = haber_triyaj.triyaj_et(haber, asgari_guven=0, zorla=True)
        if not brief:
            db.haber_guncelle(haber_id, golge_karar="oto_atla | triyaj_yok")
            return None
        zengin_makale = generate_text._makaleye_teyit_ekle(
            baslik=str(haber.get("orijinal_baslik") or ""),
            ozet=str(haber.get("orijinal_ozet") or ""),
            makale=str(haber.get("makale_metni") or "").strip(),
            kaynak=str(haber.get("kaynak") or ""),
            haber_id=haber_id,
        )
        zengin_eklendi = (
            isinstance(zengin_makale, str)
            and zengin_makale != (haber.get("makale_metni") or "")
            and ("[ÇOKLU AJANS" in zengin_makale or "[GÜNCEL BASIN TEYİT" in zengin_makale)
        )
        if zengin_eklendi:
            brief["_makale"] = zengin_makale
        veri = generate_text.konudan_uret(brief, format_turu="dailybrief")
        if not veri:
            db.haber_guncelle(haber_id, golge_karar="oto_atla | uretim_yok")
            return None
        guncelle_kw = dict(
            manset=generate_text.manset_birlestir(veri),
            detay_metni=json.dumps(veri, ensure_ascii=False),
            ig_caption=veri.get("caption_instagram"),
            threads_metin=veri.get("caption_threads"),
            slayt_ozet=veri.get("spot"),
            gorsel_konu=veri.get("gorsel_arama_ingilizce"),
        )
        if zengin_eklendi:
            guncelle_kw["makale_metni"] = zengin_makale
        db.haber_guncelle(haber_id, **guncelle_kw)
    return db.haber_getir(haber_id)


def _simdi_utc() -> datetime:
    """Güncel UTC zamanını döner (prime-time hesaplamalarında test edilebilirlik için ayrı yardımcı)."""
    return datetime.now(timezone.utc)


def _oto_jitter_dakika(taban_dk: int, acil: bool = False) -> int:
    """Canlıda :14/:15/:16 robotik dakika imzasını kırmak için rastgele kaydırma üretir."""
    if os.environ.get("POSTEDM_TEST_MODU") == "1":
        return int(taban_dk)
    if acil:
        return random.randint(6, 17)
    j_min = int(config.ayar_al("haberler.oto_jitter_min_dk", 14) or 14)
    j_max = int(config.ayar_al("haberler.oto_jitter_max_dk", 42) or 42)
    return max(int(taban_dk), random.randint(min(j_min, j_max), max(j_min, j_max)))


def son_oto_yayin_saat_farki(conn, simdi_utc: Optional[datetime] = None) -> Optional[float]:
    """Son yayınlanan haberden (`EDM %` slotları hariç) bu yana geçen süreyi saat cinsinden döner."""
    simdi = simdi_utc or _simdi_utc()
    if simdi.tzinfo is None:
        simdi = simdi.replace(tzinfo=timezone.utc)
    satir = conn.execute(
        """SELECT COALESCE(yayin_zamani, yayin_tarihi, gonderim_zamani) AS son_zaman
           FROM haberler
           WHERE durum = 'yayinlandi'
             AND COALESCE(kaynak, '') NOT LIKE 'EDM %'
             AND COALESCE(yayin_zamani, yayin_tarihi, gonderim_zamani) IS NOT NULL
           ORDER BY COALESCE(yayin_zamani, yayin_tarihi, gonderim_zamani) DESC
           LIMIT 1"""
    ).fetchone()
    if not satir or not satir[0]:
        return None
    try:
        dt = datetime.fromisoformat(str(satir[0]).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (simdi - dt).total_seconds() / 3600.0)
    except (TypeError, ValueError):
        return None


def prime_time_hedef_hesapla(
    simdi_utc: Optional[datetime] = None,
    dakika: int = 30,
    acil: bool = False,
) -> Tuple[datetime, bool]:
    """Oto-yayın zamanını aktif prime-time (varsayılan 12:00-23:30 TSİ; 9+ acil 09:00-23:30 TSİ) penceresine hizalar.

    Döner: `(hedef_utc, prime_time_kaydirildi_mi)`.
    """
    simdi = simdi_utc or _simdi_utc()
    if simdi.tzinfo is None:
        simdi = simdi.replace(tzinfo=timezone.utc)
    ham = simdi + timedelta(minutes=dakika)
    if not config.ayar_al("haberler.prime_time_aktif", True):
        return ham, False

    bas_varsayilan = 9 if acil else 12
    bas_saat = int(
        config.ayar_al(
            "haberler.prime_time_acil_baslangic_saat" if acil else "haberler.prime_time_baslangic_saat",
            bas_varsayilan,
        )
        or bas_varsayilan
    )
    bit_saat = int(config.ayar_al("haberler.prime_time_bitis_saat", 23) or 23)
    bit_dk = int(config.ayar_al("haberler.prime_time_bitis_dakika", 30) or 0)
    tr_ham = ham.astimezone(TR)
    if (bas_saat, 0) <= (tr_ham.hour, tr_ham.minute) < (bit_saat, bit_dk):
        return ham, False
    kaydirma_dk = 5 if os.environ.get("POSTEDM_TEST_MODU") == "1" else random.randint(7, 34)
    if (tr_ham.hour, tr_ham.minute) < (bas_saat, 0):
        tr_hedef = tr_ham.replace(hour=bas_saat, minute=kaydirma_dk, second=0, microsecond=0)
    else:
        yarin = tr_ham + timedelta(days=1)
        tr_hedef = yarin.replace(hour=bas_saat, minute=kaydirma_dk, second=0, microsecond=0)
    return tr_hedef.astimezone(timezone.utc), True


def _acil_aninda_saat_uygun_mu(simdi_utc: Optional[datetime] = None) -> bool:
    """9+ son dakika haberinin beklemeden anında yayınlanabileceği saat aralığında mıyız (09:00-23:30 TSİ)?"""
    if not config.ayar_al("haberler.prime_time_aktif", True):
        return True
    simdi = simdi_utc or _simdi_utc()
    if simdi.tzinfo is None:
        simdi = simdi.replace(tzinfo=timezone.utc)
    bas_saat = int(config.ayar_al("haberler.prime_time_acil_baslangic_saat", 9) or 9)
    bit_saat = int(config.ayar_al("haberler.prime_time_bitis_saat", 23) or 23)
    bit_dk = int(config.ayar_al("haberler.prime_time_bitis_dakika", 30) or 0)
    tr_simdi = simdi.astimezone(TR)
    return (bas_saat, 0) <= (tr_simdi.hour, tr_simdi.minute) < (bit_saat, bit_dk)


def _oto_zamanli_planla(
    haber: Dict[str, Any],
    katman_raporu: List[str],
    dakika: int = 30,
    etiket: str = "",
) -> bool:
    """8+ veya gün sonu taban (7+) haberini prime-time penceresine uygun planlar; müdahale düğmeleriyle bildirir."""
    from . import telegram_bot
    from .telegram.akislar import onay_slayt

    haber_id = int(haber["id"])
    oto_veri, fmt = onay_slayt.otorite_verisini_oku(haber)
    slaytlar = onay_slayt.mevcut_slaytlar(haber, yeniden_ciz=False) or onay_slayt.slaytlari_ciz(haber_id, haber, oto_veri, fmt)
    urller = onay_slayt.cdn_yukle(slaytlar)
    if not urller:
        return False

    simdi = _simdi_utc()
    acil = int(haber.get("onem_puani") or 0) >= 9
    utc_hedef, kaydirildi = prime_time_hedef_hesapla(simdi, dakika=dakika, acil=acil)
    tr_hedef = utc_hedef.astimezone(TR)
    saat_str = f"{tr_hedef:%H:%M}"
    baslik_esc = html.escape(str(haber.get("manset") or haber.get("orijinal_baslik") or ""))
    rapor_metin = "\n".join(html.escape(r) for r in katman_raporu)
    etiket_satir = f" ({html.escape(etiket)})" if etiket else ""
    sure_etiket = f"Prime-Time · TR {saat_str}" if kaydirildi else f"{dakika} dk sonra"

    hedef_simdi = (
        telegram_bot.hedefleri_filtrele("reels,story,th,fb,yt,tt,li,ses_muzikli", is_reels=True)
        or "reels,ses_muzikli"
    )
    album_mids: List[int] = []
    if slaytlar or urller:
        try:
            album_res = telegram_bot.medya_grubu_gonder(
                slaytlar or urller,
                caption=f"⏳ <b>OTOMATİK YAYIN PLANLANDI ({sure_etiket}) · #{haber_id}</b>\n📌 {baslik_esc}",
                yedek_urller=urller,
            )
            if isinstance(album_res, list):
                album_mids = [int(m) for m in album_res if m]
        except Exception as e:
            log.debug("Oto plan slayt önizlemesi gönderilemedi #%s: %s", haber_id, e)

    mesaj_id = telegram_bot.mesaj_gonder(
        f"⏳ <b>OTOMATİK YAYIN PLANLANDI ({sure_etiket}) · #{haber_id}</b>\n\n"
        f"📰 <b>{baslik_esc}</b>\n"
        f"📊 Puan: <b>{haber.get('onem_puani')}/10</b>{etiket_satir} · "
        f"🕒 <b>Yayın saati: TR {saat_str}</b>\n\n"
        f"{rapor_metin}\n\n"
        "<i>Durdurmak veya hemen yayınlamak için:</i>",
        reply_markup={
            "inline_keyboard": [[
                {"text": "🚀 Beklemeden Şimdi Yayınla", "callback_data": f"onayla:haber:{hedef_simdi}:{haber_id}"},
                {"text": "⏹ Oto Yayını İptal Et", "callback_data": f"oto_plan_iptal:{haber_id}"},
            ]]
        },
    )
    db.haber_guncelle(
        haber_id,
        durum="onay_bekliyor",
        son_dakika=1,
        slayt_yollari=json.dumps(slaytlar),
        slayt_urlleri=json.dumps(urller),
        planlanan_yayin=utc_hedef.isoformat(),
        gonderim_zamani=datetime.now(timezone.utc).isoformat(),
    )
    simdi_iso = datetime.now(timezone.utc).isoformat()
    mid = 0
    if mesaj_id:
        mid = int(mesaj_id) if not isinstance(mesaj_id, dict) else int(mesaj_id.get("message_id") or 0)
    if album_mids or mid:
        with db._baglanti_al() as conn:
            for amid in album_mids:
                conn.execute(
                    "INSERT INTO onay_istekleri (tur, referans_id, telegram_mesaj_id, durum, olusturma_tarihi) VALUES (?, ?, ?, 'bekliyor', ?)",
                    ("haber_album", str(haber_id), amid, simdi_iso),
                )
            if mid:
                conn.execute(
                    "INSERT INTO onay_istekleri (tur, referans_id, telegram_mesaj_id, durum, olusturma_tarihi) VALUES (?, ?, ?, 'bekliyor', ?)",
                    ("haber", str(haber_id), mid, simdi_iso),
                )
            conn.commit()
    if mid:
        otomatik_onay.oto_plan_isaretle(mid)
    return True


def _havuzdan_oto_yedekler(
    haric_idler: Optional[Set[int]] = None,
    min_puan: int = 8,
    limit: int = 12,
) -> List[Dict[str, Any]]:
    """Son 12 saatte DB'de bekleyen ('yeni', 'onerildi', 'metin_hazir') yedek oto adaylarını döner."""
    haric = set(haric_idler or ())
    tazelik = int(config.ayar_al("genel.son_dakika_tazelik_saat", 12) or 12)
    sinir = (datetime.now(timezone.utc) - timedelta(hours=tazelik)).isoformat()
    try:
        with db._baglanti_al() as conn:
            satirlar = [
                dict(r) for r in conn.execute(
                    """SELECT * FROM haberler
                       WHERE durum IN ('yeni', 'onerildi', 'metin_hazir')
                         AND COALESCE(kategori, '') != 'rehber'
                         AND COALESCE(onem_puani, 0) >= ?
                         AND COALESCE(son_dakika, 0) = 0
                         AND COALESCE(sadece_tur, 0) = 0
                         AND atlanma_zamani IS NULL
                         AND (length(COALESCE(makale_metni, '')) >= 200 OR COALESCE(golge_karar, '') NOT LIKE 'oto_atla | bos_govde%')
                         AND COALESCE(yayin_tarihi, eklenme_tarihi) >= ?
                       ORDER BY COALESCE(onem_puani, 0) DESC, id DESC
                       LIMIT 40""",
                    (min_puan, sinir),
                ).fetchall()
            ]
    except Exception:
        return []

    adaylar: List[Dict[str, Any]] = []
    for r in satirlar:
        if int(r["id"]) in haric:
            continue
        gk = str(r.get("gorsel_kaynagi") or "").strip().lower()
        if r.get("durum") == "metin_hazir" and gk and gk not in otomatik_onay.GERCEK_BASIN_KATMANLARI:
            continue
        r["_havuz_yedek"] = True
        adaylar.append(r)

    adaylar.sort(
        key=lambda h: (
            1 if _govde_dolu(h) else 0,
            int(h.get("onem_puani") or 0),
            secim.gizli_oncelik(h, config.AYARLAR, mutabakat=1),
        ),
        reverse=True,
    )
    return adaylar[:limit]


def _bekleyen_oto_plan_var_mi(conn) -> bool:
    """Halihazırda 5/30 dk onay penceresinde bekleyen oto-planlı haber olup olmadığını döner."""
    return conn.execute(
        "SELECT 1 FROM haberler WHERE durum IN ('onay_bekliyor', 'ertelendi') "
        "AND planlanan_yayin IS NOT NULL AND COALESCE(son_dakika, 0) = 1 LIMIT 1"
    ).fetchone() is not None


def _adayi_oto_sinavdan_gecir(
    conn,
    aday_h: Dict[str, Any],
    elendi: Set[int],
    denenen: Set[int],
) -> Tuple[Optional[Dict[str, Any]], List[str], bool]:
    """Tek bir oto adayında ban → K0 → hazırlık → K1-K5 kapılarını işletir: (hazir, rapor, llm_harcandi)."""
    hid = int(aday_h["id"])
    if hid in elendi or hid in denenen:
        return None, [], False
    denenen.add(hid)

    ban_var, ban_not = otomatik_onay.ban_riski_var_mi(aday_h)
    if ban_var:
        log.info("Haber #%d oto-yayından önce elendi (ban riski): %s", hid, ban_not)
        db.haber_guncelle(hid, golge_karar=f"oto_ban | {ban_not[:200]}")
        _oto_elendi_ekle(hid)
        elendi.add(hid)
        return None, [], False

    ok_m, not_m = otomatik_onay.katman0_mukerrer_denetimi(conn, aday_h, config.AYARLAR)
    if not ok_m:
        log.info("Haber #%d oto-yayından önce elendi (K0 mükerrer): %s", hid, not_m)
        db.haber_guncelle(hid, golge_karar=f"oto_k0 | {not_m[:200]}")
        return None, [], False

    govde_oncesi = str(aday_h.get("makale_metni") or "").strip()
    hazir = _haber_hazirla_ve_dogrula(hid)
    guncel_kayit = db.haber_getir(hid) or {}
    guncel_makale = str(guncel_kayit.get("makale_metni") or govde_oncesi).strip()
    llm_harcandi = (hazir is not None) or (len(guncel_makale) >= 200)
    if not hazir:
        return None, [], llm_harcandi

    ok, rapor = otomatik_onay.otomatik_yayinlanabilir(conn, hazir, config.AYARLAR, gorsel_kontrol=True)
    if not ok:
        log.info("Haber #%d oto-yayın kapısından geçemedi: %s", hid, "; ".join(rapor))
        db.haber_guncelle(hid, golge_karar=f"oto_ret | {'; '.join(rapor)[:220]}")
        gecici_ret = bool(rapor) and all(
            r.startswith("✓ ") or "çapraz denetim yapılamadı" in r for r in rapor
        )
        k0_reddi = any(r.startswith("✗ K0 ") or r.startswith("✗ 0 mükerrer") for r in rapor)
        if not gecici_ret and not k0_reddi:
            _oto_elendi_ekle(hid)
            elendi.add(hid)
        return None, rapor, llm_harcandi

    return hazir, rapor, llm_harcandi


def _oto_yayin_uygula(
    aday_h: Dict[str, Any],
    hazir: Dict[str, Any],
    rapor: List[str],
    oto_sayac: int,
    bugunku: int,
    asgari: int,
    son_fark_saat: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Geçen oto adayı puana ve asgari aralığa göre anında yayınlar (ilk 9+) veya jitter ile planlar."""
    from . import telegram_bot
    hid = int(hazir["id"])
    puan = int(hazir.get("onem_puani") or 0)
    rutin_aralik = float(config.ayar_al("haberler.oto_min_aralik_saat", 2.5) or 2.5)
    gerekli_aralik = 1.0 if puan >= 9 else rutin_aralik
    kalan_dk = 0
    if son_fark_saat is not None and son_fark_saat < gerekli_aralik:
        kalan_dk = max(5, int((gerekli_aralik - son_fark_saat) * 60) + 5)

    if puan >= 9:
        if oto_sayac == 0 and _acil_aninda_saat_uygun_mu() and kalan_dk == 0:
            if telegram_bot.haber_onayina_sun(hid, yeniden_ciz=True, oto_yayin=True):
                guncel = db.haber_getir(hid)
                if guncel and guncel.get("durum") == "yayinlandi":
                    db.haber_guncelle(hid, son_dakika=1)
                aday_h["_oto_rozet"] = "⚡ OTO YAYIN (9+)"
                return {"id": hid, "mod": "hemen", "puan": puan}
        elif oto_sayac == 0 and kalan_dk > 0:
            plan_dk = max(kalan_dk, _oto_jitter_dakika(kalan_dk, acil=True))
            if _oto_zamanli_planla(hazir, rapor, dakika=plan_dk, etiket="aralık koruması · 9+"):
                aday_h["_oto_rozet"] = "⏳ ARALIK PLANLI OTO"
                return {"id": hid, "mod": "planli", "puan": puan}
        elif oto_sayac == 0:
            if _oto_zamanli_planla(hazir, rapor, dakika=_oto_jitter_dakika(5, acil=True), etiket="gece sessizliği · prime-time"):
                aday_h["_oto_rozet"] = "⏳ PRIME-TIME PLANLI OTO"
                return {"id": hid, "mod": "planli", "puan": puan}
        elif _oto_zamanli_planla(hazir, rapor, dakika=max(kalan_dk, _oto_jitter_dakika(5, acil=True)), etiket="2. 9+ haber (5 dk)"):
            aday_h["_oto_rozet"] = "⏳ 5 DK PLANLI OTO"
            return {"id": hid, "mod": "planli", "puan": puan}
        return None

    if puan >= 7:
        etiket = "gündem tabanı" if puan == 7 and bugunku < asgari else ""
        plan_dk = max(kalan_dk, _oto_jitter_dakika(30, acil=False))
        if _oto_zamanli_planla(hazir, rapor, dakika=plan_dk, etiket=etiket):
            aday_h["_oto_rozet"] = f"⏳ {plan_dk} DK PLANLI OTO"
            return {"id": hid, "mod": "planli", "puan": puan}
    return None


def _oto_yayin_degerlendir(adaylar: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """7/24 Akıllı Haber Oto-Yayın Yöneticisi (rutin 3/gün + 1 acil 9+, asgari 2.5 sa aralık + jitter):
    - 1. Aşama (9+): ilk haber anında (aralık uygunsa), değilse veya 2. 9+ haberde planlı oto-yayın.
    - 2. Aşama (8): rutin kota ve bekleyen plan uygunsa 1 adet jitter'lı planlı.
    - 3. Aşama (7): boş tur >= 1 veya (gün içi 0 yayın ve TR >= 18) iken taban telafisi.
    - 4. Aşama: güncel önerilerde yoksa `adaylar` içindeki 12 saatlik DB yedeklerinden tamamlanır."""
    from . import telegram_bot
    if not telegram_bot.oto_yayin_modu_acik_mi():
        return None
    durak, _ = telegram_bot.bot_duraklatildi_mi()
    if durak or not config.ayar_al("genel.otomatik_yayin_aktif", True):
        return None

    azami = int(config.ayar_al("haberler.gunluk_azami_oto", OTO_GUNLUK_AZAMI) or OTO_GUNLUK_AZAMI)
    acil_ek_pay = max(0, int(config.ayar_al("haberler.oto_acil_ek_pay", 1) or 0))
    ust_tavan = azami + acil_ek_pay
    asgari = int(config.ayar_al("haberler.gunluk_asgari_oto", OTO_GUNLUK_ASGARİ) or OTO_GUNLUK_ASGARİ)
    bugunku = bugunku_haber_oto_sayisi()
    if bugunku >= ust_tavan:
        log.info("Günlük haber oto-yayın tavanı (acil dahil) dolu (%d/%d).", bugunku, ust_tavan)
        return None
    yalniz_acil = bugunku >= azami

    elendi = _oto_elendi_oku()
    bos_tur = otomatik_onay.bos_tur_sayaci_oku()
    yedi_acik = (not yalniz_acil) and ((bos_tur >= 1) or (bugunku == 0 and datetime.now(TR).hour >= 18))
    asgari_puan = 9 if yalniz_acil else (7 if yedi_acik else int(config.ayar_al("genel.oneri_otomatik_uretim_esigi", 8) or 8))
    tur_limiti = min(2, max(1, ust_tavan - bugunku))
    azami_hazirlik = int(config.ayar_al("haberler.oto_azami_hazirlik", OTO_AZAMI_HAZIRLIK) or OTO_AZAMI_HAZIRLIK)

    sirali = sorted(
        [a for a in adaylar if int(a.get("onem_puani") or 0) >= asgari_puan and int(a["id"]) not in elendi],
        key=lambda x: (
            0 if x.get("_havuz_yedek") else 1,
            1 if _govde_dolu(x) else 0,
            int(x.get("onem_puani") or 0),
            secim.gizli_oncelik(x, config.AYARLAR, mutabakat=x.get("mutabakat", 1)),
        ),
        reverse=True,
    )
    if not sirali:
        otomatik_onay.bos_tur_sayaci_artir()
        return None

    with db._baglanti_al() as conn:
        bekleyen_plan = _bekleyen_oto_plan_var_mi(conn)
        son_fark = son_oto_yayin_saat_farki(conn)
        denenen: Set[int] = set()
        llm_deneme = 0
        oto_sayac = 0
        secili_8_7 = False
        ilk_sonuc: Optional[Dict[str, Any]] = None
        bekleyen_8ler: List[Tuple[Dict[str, Any], Dict[str, Any], List[str]]] = []

        # 1. Aşama: 9+ puanlılar (tur başına azami 2 — ilki aralık uygunsa anında, değilse planlı)
        for aday_h in sirali:
            if oto_sayac >= tur_limiti or llm_deneme >= azami_hazirlik:
                break
            if int(aday_h.get("onem_puani") or 0) < 9:
                continue
            hazir, rapor, harcandi = _adayi_oto_sinavdan_gecir(conn, aday_h, elendi, denenen)
            if harcandi:
                llm_deneme += 1
            if not hazir:
                continue
            final_puan = int(hazir.get("onem_puani") or 0)
            if final_puan >= 9:
                sonuc = _oto_yayin_uygula(aday_h, hazir, rapor, oto_sayac, bugunku, asgari, son_fark_saat=son_fark)
                if sonuc:
                    oto_sayac += 1
                    ilk_sonuc = ilk_sonuc or sonuc
                    if sonuc.get("mod") == "planli":
                        secili_8_7 = True
            elif final_puan == 8 and not yalniz_acil:
                bekleyen_8ler.append((aday_h, hazir, rapor))

        # 2. Aşama: 8 puanlılar (rutin kota açıksa ve bekleyen plan yoksa 1 adet jitter'lı planlı)
        if not yalniz_acil and oto_sayac < tur_limiti and not secili_8_7 and not bekleyen_plan:
            for aday_8, hazir_8, rapor_8 in bekleyen_8ler:
                ok_ek, _ = otomatik_onay.katman0_mukerrer_denetimi(conn, hazir_8, config.AYARLAR)
                if not ok_ek:
                    continue
                sonuc = _oto_yayin_uygula(aday_8, hazir_8, rapor_8, oto_sayac, bugunku, asgari, son_fark_saat=son_fark)
                if sonuc:
                    oto_sayac += 1
                    secili_8_7 = True
                    ilk_sonuc = ilk_sonuc or sonuc
                    break

            if not secili_8_7:
                for aday_h in sirali:
                    if oto_sayac >= tur_limiti or llm_deneme >= azami_hazirlik:
                        break
                    ham_puan = int(aday_h.get("onem_puani") or 0)
                    if not (8 <= ham_puan < 9):
                        continue
                    hazir, rapor, harcandi = _adayi_oto_sinavdan_gecir(conn, aday_h, elendi, denenen)
                    if harcandi:
                        llm_deneme += 1
                    if not hazir:
                        continue
                    final_puan = int(hazir.get("onem_puani") or 0)
                    if final_puan >= 9 or final_puan == 8 or (final_puan == 7 and yedi_acik and oto_sayac == 0):
                        sonuc = _oto_yayin_uygula(aday_h, hazir, rapor, oto_sayac, bugunku, asgari, son_fark_saat=son_fark)
                        if sonuc:
                            oto_sayac += 1
                            ilk_sonuc = ilk_sonuc or sonuc
                            if final_puan < 9 or sonuc.get("mod") == "planli":
                                secili_8_7 = True
                                break

        # 3. Aşama: boş tur telafisi (bos_tur >= 1) veya akşam 0-yayın tabanı için 7 puanlı aday
        if oto_sayac == 0 and yedi_acik and not bekleyen_plan:
            for aday_h in sirali:
                if llm_deneme >= azami_hazirlik:
                    break
                if int(aday_h.get("onem_puani") or 0) != 7:
                    continue
                hazir, rapor, harcandi = _adayi_oto_sinavdan_gecir(conn, aday_h, elendi, denenen)
                if harcandi:
                    llm_deneme += 1
                if not hazir:
                    continue
                if int(hazir.get("onem_puani") or 0) >= 7:
                    sonuc = _oto_yayin_uygula(aday_h, hazir, rapor, oto_sayac, bugunku, asgari, son_fark_saat=son_fark)
                    if sonuc:
                        oto_sayac += 1
                        ilk_sonuc = ilk_sonuc or sonuc
                        break

    if ilk_sonuc:
        otomatik_onay.bos_tur_sayaci_sifirla()
        return ilk_sonuc
    otomatik_onay.bos_tur_sayaci_artir()
    return None


def bekleyen_oto_planlari_yayinla() -> int:
    """Vakti gelen 30 dk planlı otomatik haber yayınlarını tetikler (4 saati aşmışsa iptal eder)."""
    from . import telegram_bot
    simdi = datetime.now(timezone.utc)
    yayinlanan = 0
    with db._baglanti_al() as conn:
        bekleyen = conn.execute(
            "SELECT id, manset, orijinal_baslik, planlanan_yayin FROM haberler "
            "WHERE planlanan_yayin IS NOT NULL AND durum IN ('onay_bekliyor', 'ertelendi')"
        ).fetchall()
    for satir in bekleyen:
        hid = int(satir["id"])
        try:
            hedef_dt = datetime.fromisoformat(str(satir["planlanan_yayin"]))
            if hedef_dt.tzinfo is None:
                hedef_dt = hedef_dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            db.haber_guncelle(hid, planlanan_yayin=None)
            continue
        if simdi < hedef_dt:
            continue
        gecikme_saat = (simdi - hedef_dt).total_seconds() / 3600.0
        db.haber_guncelle(hid, planlanan_yayin=None)
        if gecikme_saat > 4.0:
            log.info("Planlı oto yayın #%d zaman aşımı (%.1f sa), onay kuyruğunda bekliyor.", hid, gecikme_saat)
            continue
        durak, _ = telegram_bot.bot_duraklatildi_mi()
        if durak or not telegram_bot.oto_yayin_modu_acik_mi():
            continue
        haber = db.haber_getir(hid)
        if not haber:
            continue
        with db._baglanti_al() as conn:
            ok_m, not_m = otomatik_onay.katman0_mukerrer_denetimi(conn, haber, config.AYARLAR)
        if not ok_m:
            log.info("Planlı oto yayın #%d mükerrer engeline takıldı: %s", hid, not_m)
            continue
        if telegram_bot.haber_onayina_sun(hid, yeniden_ciz=False, oto_yayin=True):
            yayinlanan += 1
    return yayinlanan


def onerileri_gonder(
    tara: bool = True,
    bos_ise_bildir: bool = False,
    offset: int = 0,
    oto_yayin: bool = False,
) -> int:
    """RSS'i tarar, taze adayları (ve istenirse Gemini toplu puanlama + oto yayını) çalıştırıp Telegram'a önerir."""
    from . import telegram_bot

    if tara:
        yeni = fetch_news.rss_tara()
        log.info("RSS taraması: %d yeni kayıt", len(yeni))

    oto_tavan = int(config.ayar_al("haberler.gunluk_azami_oto", OTO_GUNLUK_AZAMI) or OTO_GUNLUK_AZAMI)
    oto_ust = oto_tavan + max(0, int(config.ayar_al("haberler.oto_acil_ek_pay", 1) or 0))
    oto_acik = bool(oto_yayin and offset == 0)
    if oto_yayin:
        bekleyen_oto_planlari_yayinla()
        if bugunku_haber_oto_sayisi() < oto_ust:
            toplu_haberleri_puanla()
        else:
            log.info("Günlük oto-yayın tavanı (%d) dolu; toplu Gemini puanlama atlanıyor.", oto_ust)

    simdi = datetime.now(timezone.utc)
    if offset == 0:
        kalan = max(0, GUNLUK_AZAMI - _bugun_onerilen(simdi))
        istenen = min(TUR_BASI_AZAMI, kalan)
    else:
        kalan = TUR_BASI_AZAMI
        istenen = TUR_BASI_AZAMI

    oto_aday_lazim = oto_acik and bugunku_haber_oto_sayisi() < oto_tavan
    if offset == 0 and kalan <= 0 and not oto_aday_lazim:
        log.info("Günlük öneri sınırı (%d) doldu.", GUNLUK_AZAMI)
        return 0

    gonderilen = 0
    havuz_limiti = max(TUR_BASI_AZAMI, 40) if oto_aday_lazim else istenen
    aday_havuzu = adaylari_sec(havuz_limiti, offset=offset) if havuz_limiti > 0 else []
    if oto_aday_lazim:
        yedek_havuz = _havuzdan_oto_yedekler(
            haric_idler={int(a["id"]) for a in aday_havuzu} | _oto_elendi_oku(),
            min_puan=7,
            limit=12,
        )
        oto_adaylar = aday_havuzu + yedek_havuz
        if oto_adaylar:
            _oto_yayin_degerlendir(oto_adaylar)

    if offset == 0 and kalan <= 0:
        log.info("Günlük öneri sınırı (%d) doldu (oto-yayın değerlendirmesi çalıştı).", GUNLUK_AZAMI)
        return 0

    adaylar = [a for a in aday_havuzu if not a.get("_oto_rozet")][:istenen]
    if adaylar:
        if not config.test_modu():
            for a in adaylar:
                _oneri_genis_ozet(a, kuru=False)

        metin, klavye = oneri_listesi_mesaji(adaylar, offset=offset)
        if telegram_bot.mesaj_gonder(metin, reply_markup=klavye):
            for h in adaylar:
                db.haber_guncelle(h["id"], durum="onerildi", oneri_gonderildi=1)
            gonderilen = len(adaylar)
    if gonderilen and offset == 0:
        _sayaci_artir(simdi, gonderilen)
    elif not gonderilen and bos_ise_bildir:
        esik = config.ayar_al("haberler.onem_puani_esigi", ONERI_ESIGI)
        telegram_bot.mesaj_gonder(
            f"📭 Şu an önerilecek taze haber yok (son {TAZELIK_SAAT} saat, puan ≥ {esik})."
        )
    telegram_bot.durum_mesajini_temizle()
    log.info("%d haber önerisi gönderildi (offset=%d, oto_yayin=%s).", gonderilen, offset, oto_yayin)
    return gonderilen


def havuzda_ara_ve_oner(sorgu: str, limit: int = 5) -> int:
    """`/haber <kelime>`: Son 7 günün haber havuzunda anahtar kelime arayıp seçim kartı olarak sunar."""
    from . import telegram_bot

    temiz = " ".join(str(sorgu or "").split()).strip()
    if len(temiz) < 2:
        telegram_bot.durum_mesajini_temizle()
        telegram_bot.mesaj_gonder("⚠️ Aramak istediğin kelimeyi yaz:\n<code>/haber silivri imar</code>")
        return 0

    kelimeler = [k for k in temiz.split() if len(k) >= 2][:4]
    if not kelimeler:
        kelimeler = [temiz]
    sinir = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    kosul = " AND ".join("(orijinal_baslik LIKE ? OR COALESCE(orijinal_ozet, '') LIKE ? OR COALESCE(manset, '') LIKE ?)" for _ in kelimeler)
    paramlar: List[Any] = [sinir]
    for k in kelimeler:
        kalip = f"%{k}%"
        paramlar.extend([kalip, kalip, kalip])
    with db._baglanti_al() as conn:
        eslesen = [
            dict(r) for r in conn.execute(
                f"SELECT * FROM haberler WHERE COALESCE(kategori, '') != 'rehber' "
                f"AND COALESCE(yayin_tarihi, eklenme_tarihi) >= ? AND ({kosul}) "
                f"ORDER BY onem_puani DESC, id DESC LIMIT ?",
                (*paramlar, max(1, min(int(limit), 5))),
            ).fetchall()
        ]
    telegram_bot.durum_mesajini_temizle()
    if not eslesen:
        telegram_bot.mesaj_gonder(f"🔎 <b>\"{html.escape(temiz)}\"</b> için son 7 günlük havuzda eşleşen haber bulunamadı.")
        return 0

    metin, klavye = oneri_listesi_mesaji(eslesen, offset=0)
    baslik = f"🔎 <b>Havuz Arama: “{html.escape(temiz)}”</b>"
    metin = metin.replace("📰 <b>Günün Öne Çıkan Haber Adayları</b>", baslik, 1)
    if telegram_bot.mesaj_gonder(metin, reply_markup=klavye):
        return len(eslesen)
    return 0


def populer_onerileri_gonder(tara: bool = True, limit: int = 5) -> int:
    """`/populer`: Sosyal medya etkileşim & merak potansiyeli yüksek en iyi haberleri tarar ve sunar."""
    from . import telegram_bot
    telegram_bot.durum_adimi("Popüler Haberler Taranıyor", 2, 4, "Son haberler çekilip değerlendiriliyor…")
    if tara:
        fetch_news.rss_tara()
    sinir = (datetime.now(timezone.utc) - timedelta(hours=TAZELIK_SAAT)).isoformat()
    with db._baglanti_al() as conn:
        havuz = [
            dict(r) for r in conn.execute(
                "SELECT * FROM haberler WHERE durum IN ('yeni', 'onerildi') "
                "AND COALESCE(kategori, '') != 'rehber' AND COALESCE(yayin_tarihi, eklenme_tarihi) >= ? "
                "ORDER BY id DESC LIMIT 60",
                (sinir,),
            ).fetchall()
        ]
    if not havuz:
        telegram_bot.durum_mesajini_temizle()
        telegram_bot.mesaj_gonder("📭 Popülerlik için değerlendirilecek taze haber bulunamadı.")
        return 0
    telegram_bot.durum_adimi("Popüler Haberler Taranıyor", 3, 4, "Etkileşim potansiyeli puanlanıyor…")
    pop_puanlar = generate_text.basliklari_populerlik_puanla(havuz[:24], config.AYARLAR)
    for h in havuz:
        hid = int(h["id"])
        pop = pop_puanlar.get(hid, int(h.get("paylasim_puani") or h.get("onem_puani") or 5))
        h["onem_puani"] = pop
        h["_oto_rozet"] = f"🔥 Popülerlik {pop}/10"
    havuz.sort(key=lambda h: (h.get("onem_puani", 0), h.get("yayin_tarihi") or ""), reverse=True)
    secilen = havuz[:max(1, min(limit, 5))]
    metin, klavye = oneri_listesi_mesaji(secilen, offset=0)
    metin = metin.replace("📰 <b>Günün Öne Çıkan Haber Adayları</b>", "🔥 <b>Sosyal Medya Etkileşimi Yüksek Popüler Haberler</b>", 1)
    telegram_bot.durum_mesajini_temizle()
    if telegram_bot.mesaj_gonder(metin, reply_markup=klavye):
        return len(secilen)
    return 0


def kahve_bulteni_derle(tara: bool = True, limit: int = 5) -> Optional[int]:
    """`/bulten`: Taze sektör ve ekonomi haberlerinden 1 adet özet 'Kahve Bülteni' carouseli üretip onaya sunar."""
    from . import generate_text, telegram_bot
    if tara:
        fetch_news.rss_tara()
    sinir = (datetime.now(timezone.utc) - timedelta(hours=TAZELIK_SAAT)).isoformat()
    with db._baglanti_al() as conn:
        adaylar = [
            dict(r) for r in conn.execute(
                "SELECT * FROM haberler WHERE durum IN ('yeni', 'onerildi') "
                "AND COALESCE(kategori, '') != 'rehber' AND COALESCE(yayin_tarihi, eklenme_tarihi) >= ? "
                "AND onem_puani >= 6 ORDER BY onem_puani DESC, yayin_tarihi DESC LIMIT 12",
                (sinir,),
            ).fetchall()
        ]
    secilen = _kume_tekillestir(adaylar)[:max(3, min(limit, 5))]
    if len(secilen) < 2:
        telegram_bot.durum_mesajini_temizle()
        telegram_bot.mesaj_gonder("📭 Kahve bülteni için yeterli taze haber adayı bulunamadı.")
        return None
    maddeler = [f"• {h.get('orijinal_baslik', '').strip()} ({h.get('kaynak', '')})" for h in secilen]
    ozet_metin = "\n".join(maddeler)
    konu = {
        "kod": f"BULTEN_{int(datetime.now(timezone.utc).timestamp())}",
        "sutun": "S4",
        "kategori": "SEKTOREL_HABER_VE_ANALIZ",
        "bicim": "B5",
        "baslik": "Günün Emlak & Ekonomi Kahve Bülteni",
        "aci": f"Günün öne çıkan gelişmelerini tek kısa bültende özetle:\n{ozet_metin}",
        "kaynak": "EDM Kahve Bülteni",
        "_dayanak": ozet_metin[:800],
        "_makale": "\n\n".join(str(h.get("makale_metni") or h.get("orijinal_ozet") or h.get("orijinal_baslik") or "") for h in secilen)[:7000],
    }
    veri = generate_text.konudan_uret(konu, format_turu="dailybrief")
    if not veri:
        telegram_bot.mesaj_gonder("❌ Kahve bülteni üretilemedi.")
        return None
    veri["format_turu"] = "dailybrief"
    veri["bicim"] = "B5"
    veri["kaynak"] = "EDM Kahve Bülteni"
    gorsel = next((h.get("gorsel_url") for h in secilen if h.get("gorsel_url")), None)
    if gorsel:
        veri["gorsel_url"] = gorsel
    manset = generate_text.manset_birlestir(veri) or konu["baslik"]
    simdi = datetime.now(timezone.utc).isoformat()
    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum, gorsel_url)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor', ?)""",
            (
                "EDM Kahve Bülteni",
                konu["baslik"],
                f"edm://bulten/{konu['kod']}",
                ozet_metin[:400],
                konu["_makale"],
                simdi,
                8,
                veri.get("kategori_kodu") or "SEKTOREL_HABER_VE_ANALIZ",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
                gorsel,
            ),
        )
        hid = int(cur.lastrowid)
        conn.commit()
    telegram_bot.haber_onayina_sun(hid)
    return hid


def saatlik_haber_dongusu(tara: bool = True, offset: int = 0, oto_yayin: bool = True, zorla: bool = False) -> int:
    """Saatlik Cloudflare/Actions çalıştırması (15 dk tekrar korumalı): tarar, puanlar, oto-yayınlar ve önerir."""
    simdi_ts = int(datetime.now(timezone.utc).timestamp())
    if not zorla and offset == 0 and not config.test_modu():
        son_ts = int(db.ayar_oku("son_dakika_calisma_zamani", 0) or 0)
        if simdi_ts - son_ts < 15 * 60:
            log.info("Saatlik haber turu 15 dk bekleme süresi içinde (%d sn), atlanıyor.", simdi_ts - son_ts)
            return 0
        db.ayar_yaz("son_dakika_calisma_zamani", simdi_ts)
    return onerileri_gonder(tara=tara, bos_ise_bildir=False, offset=offset, oto_yayin=oto_yayin)


def ham_haber_mi(h: Optional[Dict[str, Any]]) -> bool:
    """Kayıt içeriğe çevrilmemiş bir haber önerisi mi (içerik kartı yerine haber ayrıntısı)?"""
    return bool(h) and not h.get("detay_metni") and h.get("durum") in ("yeni", "onerildi", "elendi")


def haber_detay_karti(h: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]]]:
    """🔍 / /incele: haberin ayrıntısı ve (henüz işlenmediyse) "İçeriğe çevir" düğmesi."""
    govde = " ".join((h.get("makale_metni") or h.get("orijinal_ozet") or "").split())
    if len(govde) > 900:
        govde = govde[:900].rsplit(" ", 1)[0] + "…"
    sutun_adi = sutun.SUTUN_ADLARI.get(sutun.sutun_bul(h.get("kategori")) or "", "")
    puan_fmt = min(10, int(h.get("onem_puani", 8))) if str(h.get("onem_puani", "")).isdigit() else 8
    kunye = " · ".join(x for x in (html.escape(h.get("kaynak") or ""), html.escape(sutun_adi),
                                   f"puan {puan_fmt}/10") if x)
    metin = (
        f"🔍 <b>Haber #{h['id']}</b>\n<b>{html.escape(h.get('orijinal_baslik') or '')}</b>\n\n"
        f"🗓 {tarih_metni(h.get('yayin_tarihi'))}\n🏷 {kunye}\n"
        f"📌 Durum: <code>{html.escape(str(h.get('durum')))}</code>\n"
    )
    if govde:
        metin += f"\n{html.escape(govde)}\n"
    if h.get("orijinal_url"):
        metin += f"\n🔗 <a href=\"{html.escape(h['orijinal_url'], quote=True)}\">Haberi kaynağında aç</a>"
    klavye = None
    if h.get("durum") in ("onerildi", "yeni", "elendi"):
        klavye = {"inline_keyboard": [[{"text": "📝 İçeriğe çevir", "callback_data": f"haber_uret:{h['id']}"}]]}
    return metin, klavye


def haberlerden_icerige(haber_idleri: List[int]) -> int:
    """Listeden seçilenler sırayla içeriğe çevrilir; her biri kendi onay mesajıyla gelir."""
    return sum(1 for haber_id in dict.fromkeys(haber_idleri) if haberden_icerige(haber_id))


def haberden_icerige(haber_id: int) -> bool:
    """"📝 İçeriğe çevir": triyaj haberden brief çıkarır, içerik onaya sunulur.

    Kullanıcı açıkça bu haberi seçtiği için (insan iradesi) triyaj haberi
    reddetmez (`zorla=True`), sektörel B5 formatında içerik onaya sunulur.
    """
    from . import haber_triyaj, telegram_bot

    haber = db.haber_getir(haber_id)
    if not haber:
        telegram_bot.mesaj_gonder(f"⚠️ Haber #{haber_id} bulunamadı (14 günden eskiyse havuzdan silinmiş olabilir).")
        return False
    if haber.get("durum") not in ("onerildi", "yeni", "elendi"):
        telegram_bot.mesaj_gonder(
            f"ℹ️ Haber #{haber_id} zaten işlenmiş (durum: <code>{html.escape(str(haber.get('durum')))}</code>)."
        )
        return False

    brief = haber_triyaj.triyaj_et(haber, asgari_guven=0, zorla=True)
    if not brief:
        gerekce = haber.get("_red_gerekcesi") or "triyaj yanıtı alınamadı"
        db.haber_guncelle(haber_id, durum="elendi")
        telegram_bot.mesaj_gonder(
            f"🚫 <b>Haber #{haber_id} içeriğe çevrilmedi.</b>\n"
            f"Neden: {html.escape(gerekce)}.\n"
            "<i>Haber metninden brief çıkarılamadı.</i>"
        )
        return False
    return telegram_bot.haberden_icerik_hazirla(haber, brief)
