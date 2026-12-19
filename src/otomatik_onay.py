"""
otomatik_onay.py — 7/24 Akıllı Haber Otomatik Yayını İçin Çok Katmanlı Doğrulama Kapısı (Instabot Paritesi)

Temel ilke — ŞÜPHEDE REDDET:
  0. Mükerrer denetimi (son 48 saat yayın/onay tekrarı yok) + ban riski filtresi
  1. Deterministik denetim (`dogrula.icerigi_denetle(..., anlam=False)`)
  2. İkinci kaynak teyidi (kurumsal ağırlık muafiyeti veya başka kaynak doğrulaması)
  3. LLM çapraz denetim (anlam kayması hakemi)
  4. Riskli kategori / kesin can kaybı sayısı + hassas görsel güvenlik (Vision) denetimi
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import requests

from . import config, db, dogrula

log = logging.getLogger(__name__)


def _tr_kucult(metin: str) -> str:
    """Türkçe şapkalı/aksanlı harfleri (`ö`, `ü`, `ç`, `ş`, `ğ`, `ı`, `i`) koruyarak küçültür."""
    return (metin or "").replace("İ", "i").replace("I", "ı").lower()


def _alan(haber: Any, *adlar: str, varsayilan: Any = "") -> Any:
    if haber is None:
        return varsayilan
    keys = haber.keys() if hasattr(haber, "keys") else ()
    for ad in adlar:
        if ad in keys:
            val = haber[ad]
            if val is not None and val != "":
                return val
    return varsayilan


RISKLI_KELIMELER = (
    "öldü", "ölü", "can kaybı", "hayatını kaybetti", "yaşamını yitirdi",
    "yaralı", "cenaze", "katliam", "saldırı", "patlama", "çatışma",
    "tutuklandı", "gözaltı", "şüpheli", "iddia", "soruşturma",
    "istismar", "taciz", "cinayet", "infaz", "idam",
)

_CAN_KAYBI_SAYI_KELIMELERI = (
    "öldü", "ölü", "can kaybı", "hayatını kaybetti", "yaşamını yitirdi",
    "yaralı", "cenaze", "katliam", "saldırı", "patlama", "çatışma",
)

BAN_RISKI_KOKLER = (
    "intihar", "canına kıy", "kendini as", "kendini vur", "köprüden atla",
    "balkondan atla", "hayatına son ver", "çocuk istismar", "tecavüz",
    "fuhuş", "porno", "uyuşturucu", "kokain", "eroin", "esrar",
    "cinayet", "katlet", "infaz", "idam", "işkence", "katliam",
    "taciz", "istismar",
    "parti genel başkanı", "partisi genel başkanı", "yeniden refah partisi",
    "zafer partisi", "saadet partisi", "deva partisi", "gelecek partisi",
)

GORSEL_GUVENLIK_KELIMELERI = (
    "öldü", "ölü", "ölüm", "hayatını kaybetti", "yaşamını yitirdi",
    "vefat", "şehit", "cenaze", "otopsi", "morg", "kaza", "deprem",
    "patlama", "saldırı", "yaralı", "göçük", "enkaz", "yangın",
)

GERCEK_BASIN_KATMANLARI = ("haber", "web_haber", "gorsel_url", "basin")

SAYI_IHTIYATI = (
    "en az", "yaklaşık", "civarında", "bildirildi", "açıklandı",
    "tahmin", "iddia edildi", "aktarıldı",
)

_K0_GENEL_KALIP = {
    "hayatını", "kaybetti", "yaşamını", "yitirdi", "vefat", "yaşında",
    "gözaltına", "alındı", "tutuklandı", "soruşturma", "başlatıldı",
    "türkiye", "turkiye", "türk", "haberleri", "haber", "ekonomi", "son",
    "dakika", "piyasa", "piyasası", "piyasasında", "sektör", "sektörü",
    "sektöründe", "artış", "arttı", "düşüş", "düştü", "yükseldi", "geriledi",
    "rekor", "zirve", "yılın", "yıllık", "aylık", "yüksek", "düşük", "yeni",
    "genel", "genelinde", "açıklandı", "duyurdu", "bildirdi", "verileri",
    "rakamları", "oranı", "oranları",
    "ocak", "şubat", "mart", "nisan", "mayıs", "haziran", "temmuz",
    "ağustos", "eylül", "ekim", "kasım", "aralık",
    "2024", "2025", "2026", "2027", "2028",
}

_K0_SEKTOR_GENEL = {
    "konut", "emlak", "gayrimenkul", "daire", "kira", "kiracı",
    "tapu", "arsa", "fiyat", "satış", "kredi", "faiz",
}


def _sektor_genel_mi(kelime: str) -> bool:
    from . import secim
    return any(secim._ayni_kok(kelime, g) for g in _K0_SEKTOR_GENEL)

UC_NOKTA = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

DENETIM_ISTEMI = """Aşağıda bir haberin KAYNAK metni ve ondan üretilmiş sosyal medya metni var.
Görevin: üretilen metnin kaynakla TUTARLI olup olmadığını denetlemek.

Şunlara bak:
1. Üretilen metindeki her iddia, kanun maddesi, oran ve tarih kaynakta var mı?
2. Anlam tersine dönmüş mü?
3. Kaynakta ihtiyatlı olan ifade kesinleştirilmiş mi?
4. Kaynakta olmayan bir yorum veya sayı eklenmiş mi?
5. Açıklama sonundaki sabit kurum imzası (web/telefon), yeni olgusal iddia taşımayan kısa etkileşim sorusu, kapanış çağrısı ('kaydedin/gönderin/paylaşın') ve #EDMYapıGayrimenkul / #Silivri gibi standart marka-bölge etiketleri şablondur; bunlar tek başına tutarsızlık sayılmaz.

Küçük bir kuşkun bile varsa tutarli=false ver. Bu metin insan onayı olmadan yayınlanacak.

--- KAYNAK ---
{kaynak}

--- ÜRETİLEN BAŞLIK ---
{baslik}

--- ÜRETİLEN ÖZET ---
{ozet}

--- ÜRETİLEN AÇIKLAMA ---
{caption}
"""

CEVAP_SEMASI = {
    "type": "object",
    "properties": {
        "tutarli": {"type": "boolean"},
        "gerekce": {"type": "string"},
    },
    "required": ["tutarli", "gerekce"],
}


def katman0_mukerrer_denetimi(con, haber: Any, ayarlar: dict) -> Tuple[bool, str]:
    """Son 48 saat içinde veritabanında veya Instagram'da benzer konu var mı denetler."""
    from . import secim
    hid = _alan(haber, "id", varsayilan=None)
    mid = _alan(haber, "telegram_message_id", varsayilan=None)
    gecmis = secim.yayinlanmis_konular(
        con, ayarlar,
        haric_haber_id=int(hid) if hid else None,
        haric_mesaj_id=int(mid) if mid else None,
    )
    baslik = _alan(haber, "manset", "ig_baslik", "orijinal_baslik", "baslik_orj")
    kelimeler, isimler = secim.konu_imzasi(baslik)
    ozgun_kelimeler = kelimeler - _K0_GENEL_KALIP
    ozgun_isimler = isimler - _K0_GENEL_KALIP

    for onceki_k, onceki_i in gecmis:
        ortak_k = secim.ortak_kelime(ozgun_kelimeler, onceki_k - _K0_GENEL_KALIP)
        ortak_i = secim.ortak_kelime(ozgun_isimler, onceki_i - _K0_GENEL_KALIP)
        k_ayirt_edici = any(not _sektor_genel_mi(w) for w in ortak_k)
        i_ayirt_edici = any(not _sektor_genel_mi(w) for w in ortak_i)
        if (
            len(ortak_k) >= 3
            or (len(ortak_k) >= 2 and len(ortak_i) >= 1 and k_ayirt_edici)
            or (len(ortak_i) >= 2 and i_ayirt_edici)
        ):
            cakisan = ", ".join(sorted(ortak_i)[:2] or sorted(ortak_k)[:3])
            return False, f"son 48 saatte benzer haber yayınlanmış/onayda ({cakisan})"
    return True, "mükerrer değil, taze ve özgün konu"


def katman1_deterministik(haber: Any) -> Tuple[bool, str]:
    """EDM sayı/isim/mevzuat/başlık/suçlama denetimi (`dogrula.icerigi_denetle`)."""
    h = dict(haber) if hasattr(haber, "keys") else dict(haber or {})
    detay_ham = h.get("detay_metni") or ""
    veri: Dict[str, Any] = {}
    if isinstance(detay_ham, str) and detay_ham.strip().startswith("{"):
        try:
            veri = json.loads(detay_ham)
        except Exception:
            veri = {}
    elif isinstance(detay_ham, dict):
        veri = dict(detay_ham)
    if not veri:
        veri = {
            "manset": _alan(h, "manset", "ig_baslik", "orijinal_baslik", "baslik_orj"),
            "spot": _alan(h, "slayt_ozet", "orijinal_ozet", "ozet_orj"),
            "caption_instagram": _alan(h, "ig_caption"),
            "format_turu": "dailybrief",
        }
    uyarilar = dogrula.icerigi_denetle(veri, haber=h, anlam=False)
    kritikler = [u for u in uyarilar if "⛔" in u]
    if not kritikler and not uyarilar:
        return True, "deterministik denetim temiz"
    return False, "; ".join((kritikler or uyarilar)[:3])


def katman2_ikinci_kaynak(con, haber: Any, ayarlar: dict) -> Tuple[bool, str]:
    """Kurumsal ağırlık muafiyeti veya aynı olayın ikinci haber kaynağında doğrulanması."""
    g = (ayarlar.get("genel") or {})
    esik = int(g.get("tek_basina_yeterli_agirlik", 8) or 8)
    agirlik = int(_alan(haber, "agirlik", varsayilan=5) or 5)
    kaynak = _alan(haber, "kaynak")
    if agirlik <= 5 and kaynak:
        # Eskiden db.haber_kaydet ağırlığı kaydetmediği için DB'deki mevcut kayıtlar 5 kalmış olabilir
        for k in ((ayarlar.get("haberler") or {}).get("kaynaklar") or []):
            if isinstance(k, dict) and str(k.get("ad") or "").strip() == str(kaynak).strip():
                agirlik = max(agirlik, int(k.get("agirlik") or 5))
                break
    if agirlik >= esik:
        return True, f"{kaynak} tek başına yeterli (ağırlık {agirlik})"

    from . import secim

    def _kok_kumesi(metin: str) -> set[str]:
        kel, isim = secim.konu_imzasi(metin)
        return {dogrula._kok(k) for k in (kel | isim) if len(k) >= 3}

    baslik = _alan(haber, "orijinal_baslik", "baslik_orj", "manset")
    kendi_kok = _kok_kumesi(baslik)
    if len(kendi_kok) < 3:
        return False, "başlık çok kısa, ikinci kaynak eşleştirilemedi"

    sutunlar = {col[1] for col in con.execute("PRAGMA table_info(haberler)").fetchall()}
    baslik_kol = "orijinal_baslik" if "orijinal_baslik" in sutunlar else "baslik_orj"
    if {"yayin_tarihi", "eklenme_tarihi"} <= sutunlar:
        tarih_ifade = "COALESCE(yayin_tarihi, eklenme_tarihi)"
    elif "yayin_tarihi" in sutunlar:
        tarih_ifade = "yayin_tarihi"
    else:
        tarih_ifade = "eklenme_tarihi"
    adaylar = con.execute(
        f"SELECT kaynak, {baslik_kol} AS baslik FROM haberler "
        f"WHERE kaynak != ? AND {tarih_ifade} >= datetime('now', '-24 hours')",
        (kaynak,),
    ).fetchall()
    for aday in adaylar:
        aday_kok = _kok_kumesi(aday["baslik"] or "")
        if len(kendi_kok & aday_kok) >= 3:
            return True, f"{aday['kaynak']} da doğruluyor"

    brief = dogrula.haberden_brief(dict(haber) if hasattr(haber, "keys") else haber) or {}
    if brief:
        kaynaklar = dogrula._kaynak_bolumlerini_coz(brief)
        diger = [ad for ad, _, _ in kaynaklar if ad and ad != kaynak]
        if diger:
            return True, f"{', '.join(dict.fromkeys(diger[:2]))} de doğruluyor"

    return False, f"tek kaynak ({kaynak}, ağırlık {agirlik}) ve başka kaynak doğrulamıyor"


def katman3_llm_capraz(haber: Any, ayarlar: dict) -> Tuple[bool, str]:
    """Üreten modelden bağımsız çağrıyla kaynak-özet tutarlılık denetimi."""
    from . import generate_text
    if config.test_modu():
        return False, "test modu — LLM çapraz denetim atlandı"
    anahtarlar = [(ad, val) for ad, val in generate_text._anahtarlari_al() if (val or "").strip()]
    if not anahtarlar:
        return False, "GEMINI_API_KEY yok, çapraz denetim yapılamadı"

    kaynak = (_alan(haber, "makale_metni", "orijinal_ozet", "ozet_orj") or "").strip()
    if len(kaynak) < 300:
        return False, "kaynak metni çok kısa, çapraz denetim güvenilmez"

    g = (ayarlar.get("gemini") or {})
    istem = DENETIM_ISTEMI.format(
        kaynak=kaynak[: int(g.get("azami_makale_uzunlugu", 12000) or 12000)],
        baslik=_alan(haber, "manset", "ig_baslik", "orijinal_baslik"),
        ozet=_alan(haber, "slayt_ozet", "orijinal_ozet"),
        caption=_alan(haber, "ig_caption"),
    )
    modeller = [m for m in dict.fromkeys([g.get("yedek_model"), *generate_text.MODELLER, g.get("model")]) if m]
    son_hata = "denetim yapılamadı"

    for anahtar_adi, anahtar in anahtarlar:
        for model in modeller:
            if (model, anahtar_adi) in generate_text._TUKENMIS:
                continue
            try:
                cevap = requests.post(
                    UC_NOKTA.format(model=model),
                    headers={"x-goog-api-key": anahtar},
                    json={
                        "contents": [{"parts": [{"text": istem}]}],
                        "generationConfig": {
                            "temperature": 0,
                            "responseMimeType": "application/json",
                            "responseSchema": CEVAP_SEMASI,
                        },
                    },
                    timeout=int(g.get("zaman_asimi", 35) or 35),
                )
            except requests.RequestException as e:
                son_hata = f"ağ hatası ({type(e).__name__})"
                continue
            if cevap.status_code == 200:
                try:
                    ham = cevap.json()["candidates"][0]["content"]["parts"][0]["text"]
                    sonuc = json.loads(ham)
                    if sonuc.get("tutarli"):
                        try:
                            from . import dogrula
                            dogrula.k3_onayli_isaretle(haber)
                        except Exception:
                            pass
                        return True, f"LLM doğruladı: {sonuc.get('gerekce', '')}"
                    return False, f"LLM tutarsızlık buldu: {sonuc.get('gerekce', '')}"
                except Exception as e:
                    son_hata = f"cevap okunamadı: {e}"
                    continue
            if cevap.status_code == 429:
                try:
                    if generate_text._gunluk_kota_hatasi(cevap.json()):
                        generate_text._TUKENMIS.add((model, anahtar_adi))
                except Exception:
                    pass
                son_hata = "HTTP 429"
                continue
            if cevap.status_code in (400, 403):
                son_hata = f"HTTP {cevap.status_code}"
                break
            son_hata = f"HTTP {cevap.status_code}"
    return False, f"çapraz denetim yapılamadı ({son_hata})"


def katman4_risk_ve_resmiyet(haber: Any) -> Tuple[bool, str]:
    """Riskli can kaybı/afet olaylarında kesin sayı iddiasını denetler."""
    metin = _tr_kucult(
        " ".join(str(_alan(haber, k)) for k in ("manset", "ig_baslik", "orijinal_baslik", "slayt_ozet", "detay_metni", "ig_caption"))
    )
    bulunan = [k for k in _CAN_KAYBI_SAYI_KELIMELERI if re.search(r"\b" + re.escape(_tr_kucult(k)), metin)]
    if not bulunan:
        return True, "riskli kategori değil"
    temiz = re.sub(
        r"\b\d{1,3}\s*yaş[ıi]nda(?:ki)?\b", "",
        f"{_alan(haber, 'manset', 'ig_baslik')} {_alan(haber, 'slayt_ozet', 'orijinal_ozet')}",
        flags=re.IGNORECASE,
    )
    if not dogrula._sayilar(temiz):
        return True, f"riskli konu ('{bulunan[0]}') ama sayı iddiası yok"
    if any(_tr_kucult(i) in metin for i in SAYI_IHTIYATI):
        return True, "riskli konu ama sayı ihtiyatlı verilmiş"
    return False, f"riskli konu ('{bulunan[0]}') + kesin sayı — ihtiyat ifadesi yok"


def ban_riski_var_mi(haber: Any) -> Tuple[bool, str]:
    parcalar = " ".join(
        str(_alan(haber, a))
        for a in ("orijinal_baslik", "baslik_orj", "orijinal_ozet", "ozet_orj", "manset", "ig_baslik", "slayt_ozet", "detay_metni", "ig_caption")
    )
    metin_tr = _tr_kucult(parcalar)
    metin_sade = dogrula._sadelestir(parcalar)
    for kok in BAN_RISKI_KOKLER:
        kok_tr = _tr_kucult(kok)
        kok_sade = dogrula._sadelestir(kok).strip()
        if re.search(r"\b" + re.escape(kok_tr), metin_tr) or (kok_sade and re.search(r"\b" + re.escape(kok_sade), metin_sade)):
            return True, f"yasaklı/ban riski konusu ('{kok}') — yalnız insan onayıyla çıkar"
    return False, "ban riski yok"


def gercek_basin_fotograf_mi(haber: Any) -> Tuple[bool, str]:
    katman = str(_alan(haber, "gorsel_kaynagi")).strip().lower()
    gorsel_url = str(_alan(haber, "gorsel_url")).strip()
    foto_yolu = str(_alan(haber, "foto_yolu")).strip()
    if katman in GERCEK_BASIN_KATMANLARI or gorsel_url.startswith("http"):
        return True, f"gerçek basın görseli ({katman or 'haber_url'})"
    if "pexels" in foto_yolu.lower() or "stok" in katman:
        return False, "stok/arşiv görseli — gerçek basın fotoğrafı değil"
    return False, "gerçek basın fotoğrafı doğrulanamadı"


def katman_gorsel_guvenligi(haber: Any, ayarlar: dict, gorsel_yolu=None) -> Tuple[bool, str]:
    ok_foto, not_foto = gercek_basin_fotograf_mi(haber)
    if not ok_foto:
        return False, not_foto
    metin = _tr_kucult(" ".join(str(_alan(haber, k)) for k in ("manset", "ig_baslik", "orijinal_baslik", "orijinal_ozet")))
    tetik = [k for k in GORSEL_GUVENLIK_KELIMELERI if re.search(r"\b" + re.escape(_tr_kucult(k)), metin)]
    if not tetik:
        return True, f"{not_foto} · grafik şiddet taraması gerekmedi"

    from pathlib import Path
    from PIL import Image
    from . import gorsel_denetim
    hedef = gorsel_yolu or _alan(haber, "foto_yolu", "gorsel_url")
    foto = None
    if isinstance(hedef, Image.Image):
        foto = hedef
    elif isinstance(hedef, (str, Path)) and Path(str(hedef)).exists():
        try:
            foto = Image.open(str(hedef)).convert("RGB")
        except Exception:
            foto = None
    if foto is None:
        return False, f"hassas konu ('{tetik[0]}') — kapak görseli Vision'a gönderilemedi"
    return gorsel_denetim.gorsel_guvenligi_denetle(foto, _alan(haber, "manset", "orijinal_baslik"), ayarlar)


def otomatik_yayinlanabilir(
    con,
    haber: Any,
    ayarlar: dict,
    gorsel_kontrol: bool = False,
    gorsel_yolu=None,
) -> Tuple[bool, List[str]]:
    """Dört doğrulama katmanı (+ ban/görsel güvenlik). Şüphede REDDET ilkesi."""
    ban_var, ban_not = ban_riski_var_mi(haber)
    if ban_var:
        return False, [f"❌ Ban/Güvenlik Riski: {ban_not}"]

    k0 = ("K0 Mükerrer", katman0_mukerrer_denetimi(con, haber, ayarlar))
    k1 = ("K1 Kurallar", katman1_deterministik(haber))
    k2 = ("K2 İkinci kaynak", katman2_ikinci_kaynak(con, haber, ayarlar))
    k4 = ("K4 Risk", katman4_risk_ve_resmiyet(haber))
    deterministik = [k0, k1, k2, k4]
    if not all(ok for _, (ok, _) in deterministik):
        rapor = [f"{'✓' if ok else '✗'} {ad}: {aciklama}" for ad, (ok, aciklama) in deterministik]
        return False, rapor

    # Yalnız K0/K1/K2/K4 temiz geçerse LLM (K3) ve Vision (K5) kotası harcanır
    kararlar: List[Tuple[str, Tuple[bool, str]]] = [
        k0,
        k1,
        k2,
        ("K3 Çapraz denetim", katman3_llm_capraz(haber, ayarlar)),
        k4,
    ]
    if gorsel_kontrol:
        kararlar.append(("K5 Görsel güvenlik", katman_gorsel_guvenligi(haber, ayarlar, gorsel_yolu=gorsel_yolu)))

    rapor = [f"{'✓' if ok else '✗'} {ad}: {aciklama}" for ad, (ok, aciklama) in kararlar]
    return all(ok for _, (ok, _) in kararlar), rapor


def golge_degerlendir(con, haber: Any, ayarlar: dict) -> Tuple[str, str]:
    """Yayın kararını değiştirmeden K0/K1/K2/K4 (+ opsiyonel K3) sonucunu `golge_karar`a kaydeder."""
    ban_var, ban_not = ban_riski_var_mi(haber)
    if ban_var:
        ozet = f"reddeder | ban_riski: {ban_not[:100]}"
        hid = _alan(haber, "id", varsayilan=None)
        if con is not None and hid:
            con.execute("UPDATE haberler SET golge_karar = ? WHERE id = ?", (ozet, int(hid)))
            con.commit()
        return "reddeder", ozet

    k0, n0 = katman0_mukerrer_denetimi(con, haber, ayarlar)
    k1, n1 = katman1_deterministik(haber)
    k2, n2 = katman2_ikinci_kaynak(con, haber, ayarlar)
    k4, n4 = katman4_risk_ve_resmiyet(haber)
    sonuclar = [("K0", k0, n0), ("K1", k1, n1), ("K2", k2, n2), ("K4", k4, n4)]
    if (ayarlar.get("genel") or {}).get("golge_llm", False):
        k3, n3 = katman3_llm_capraz(haber, ayarlar)
        sonuclar.append(("K3", k3, n3))

    retler = [f"{ad}:{ac}" for ad, ok, ac in sonuclar if not ok]
    karar = "gecer" if not retler else "reddeder"
    ozet = f"{karar} | " + ("; ".join(retler) if retler else "K0,K1,K2,K4 temiz")
    hid = _alan(haber, "id", varsayilan=None)
    if con is not None and hid:
        try:
            con.execute("UPDATE haberler SET golge_karar = ? WHERE id = ?", (ozet[:240], int(hid)))
            con.commit()
        except Exception:
            pass
    return karar, ozet


def oto_planli_mi(mesaj_id: Any) -> bool:
    return bool(mesaj_id and db.ayar_oku(f"oto_plan_{mesaj_id}") == "1")


def oto_plan_isaretle(mesaj_id: Any) -> None:
    if mesaj_id:
        db.ayar_yaz(f"oto_plan_{mesaj_id}", "1")


def oto_plan_temizle(mesaj_id: Any) -> None:
    if mesaj_id:
        with db._baglanti_al() as conn:
            conn.execute("DELETE FROM ayarlar WHERE anahtar = ?", (f"oto_plan_{mesaj_id}",))
            conn.commit()


def bos_tur_sayaci_oku() -> int:
    try:
        return int(db.ayar_oku("oto_yayin_bos_tur", 0) or 0)
    except (TypeError, ValueError):
        return 0


def bos_tur_sayaci_artir() -> int:
    yeni = bos_tur_sayaci_oku() + 1
    db.ayar_yaz("oto_yayin_bos_tur", yeni)
    return yeni


def bos_tur_sayaci_sifirla() -> None:
    db.ayar_yaz("oto_yayin_bos_tur", 0)
