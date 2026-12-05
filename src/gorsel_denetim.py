"""
gorsel_denetim.py — Yayına çıkacak fotoğrafın İÇİNE bakar (Gemini Vision Denetimi).

Bu modül seçilen veya indirilen görselin içeriği (haber, gayrimenkul, arsa, imar,
hukuk vb.) gerçekten anlatıp anlatmadığını, konu ve bağlamla çelişip çelişmediğini
Gemini Vision çok modlu modeliyle denetler.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional

import requests
from PIL import Image

from . import config

log = logging.getLogger(__name__)

# Fotoğrafa bakan model de kota/yoğunluk yüzünden düşebiliyor; zincir ve toplam süre sınırı var.
MODELLER = ["gemini-3.8-flash", "gemini-3.6-flash"]
ZAMAN_ASIMI = 25
AZAMI_TOPLAM_SURE = 45

UC_NOKTA = (
    "https://generativelanguage.googleapis.com/v1beta/"
    "models/{model}:generateContent"
)

AZAMI_KENAR = 512

CEVAP_SEMASI = {
    "type": "object",
    "properties": {
        "fotografta_ne_var": {"type": "string"},
        "konuyu_gosteriyor_mu": {"type": "boolean"},
        "baglam_uyuyor_mu": {"type": "boolean"},
        "filigran_veya_logo_var_mi": {"type": "boolean"},
        "odak_x_yuzde": {"type": "integer"},
        "sebep": {"type": "string"},
    },
    "required": [
        "fotografta_ne_var",
        "konuyu_gosteriyor_mu",
        "baglam_uyuyor_mu",
        "filigran_veya_logo_var_mi",
        "sebep",
    ],
}

CEVAP_SEMASI_EDITOR = {
    "type": "object",
    "properties": {
        "degerlendirmeler": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "kisa_tarif": {"type": "string"},
                    "yazili_banner_mi": {"type": "boolean"},
                    "detay_kirpinti_mi": {"type": "boolean"},
                    "konu_uygun_mu": {"type": "boolean"},
                    "puan": {"type": "integer"},
                },
                "required": [
                    "id",
                    "kisa_tarif",
                    "yazili_banner_mi",
                    "detay_kirpinti_mi",
                    "konu_uygun_mu",
                    "puan",
                ],
            },
        },
        "en_iyi_id": {"type": "integer"},
        "en_iyi_puan": {"type": "integer"},
        "odak_x_yuzde": {"type": "integer"},
        "sebep": {"type": "string"},
    },
    "required": [
        "degerlendirmeler",
        "en_iyi_id",
        "en_iyi_puan",
        "odak_x_yuzde",
        "sebep",
    ],
}

FOTO_EDITORU_ISTEM = """Sen EDM Yapı & Gayrimenkul Haber Masasının Kıdemli FOTO EDİTÖRÜSÜN.
Aşağıdaki {aday_sayisi} fotoğraf adayını (0'dan {son_id}'e kadar) YAN YANA inceleyip bu haberin kapak slaytı için EN İYİ, en temiz ve haberi doğrudan anlatan TEK fotoğrafı seçeceksin.

HABER BAŞLIĞI: {baslik}
KATEGORİ: {kategori}
ÖZNE TİPİ: {ozne_tipi}
BEKLENEN ANA ÖZNE / KONU: {konu}
GÜNCEL BAĞLAM: {baglam}

ADAYLARI DEĞERLENDİRME VE ELEME KURALLARI:
1) YAZILI BANNER / FİLİGRAN / EKRAN GÖRÜNTÜSÜ KESİN YASAK (yazili_banner_mi=true, puan=1..2):
   - Üzerine haber sitesi veya YouTube kapak metni, kırmızı/renkli manşet kutusu, dev site logosu, TV alt bandı (chyron) sonradan basılmış görselleri REDDET.
   - Getty Images / Shutterstock / iStock / Alamy çapraz filigranlarını, sosyal medya ekran görüntülerini, video play ▶ ikonlu kareleri ve çoklu bölünmüş kolajları REDDET.
   - ⚠️ İSTİSNA: Anadolu Ajansı (AA), TRT, İHA, DHA gibi ajansların yalnızca köşedeki küçük logosu/filigranı sorun DEĞİLDİR (gerçek basın karesi kabul edilir; yalnızca dev metin banner'ları yasaktır).

2) ANA ÖZNE TAM KADRAJ KURALI (detay_kirpinti_mi):
   - Arsa/konut/bina/şantiye/altyapı haberlerinde yapının, arazinin veya şantiyenin bütününü net gösteren geniş açı kareye YÜKSEK PUAN (8-10) ver.
   - Buna karşılık alakasız yakın çekim, belge taraması, boş ofis masası veya belirsiz detay kırpıntılarını detay_kirpinti_mi=true işaretle ve puan<=4 ver.
   - Kişi/kurum haberlerinde (TCMB, Bakan, Belediye Başkanı) yüzün/yapının net göründüğü temiz kareye yüksek puan ver.

3) KONU VE GÜNCEL BAĞLAM UYUMU (konu_uygun_mu):
   - Konuyla ilgisiz stok, belge taraması, aşırı bulanık kare, düz zemin üstünde sadece şirket logosu (gerçek fotoğraf varken) veya yanlış bölge/kişi görseli varsa konu_uygun_mu=false ve puan=1 ver.

4) KAZANAN SEÇİMİ (en_iyi_id):
   - Yalnızca yazili_banner_mi=false ve konu_uygun_mu=true olan adaylardan en yüksek puanlı (>=6) olanı seç. detay_kirpinti_mi=false olan uygun kare varsa DAİMA onu tercih et.
   - HİÇBİR aday uygun değilse en_iyi_id=-1 ve en_iyi_puan=0 ver.

5) odak_x_yuzde:
   - Kazanan fotoğraftaki ana öznenin/binanın/kişinin yatay merkezini 0..100 tamsayı ver (0=en sol, 50=tam orta, 100=en sağ). Genel manzara/en_iyi_id=-1 ise 50 ver."""

CEVAP_SEMASI_GUVENLIK = {
    "type": "object",
    "properties": {
        "fotografta_ne_var": {"type": "string"},
        "grafik_siddet_var_mi": {"type": "boolean"},
        "guvenli_mi": {"type": "boolean"},
        "sebep": {"type": "string"},
    },
    "required": ["fotografta_ne_var", "grafik_siddet_var_mi", "guvenli_mi", "sebep"],
}

ISTEM_GUVENLIK = """Sen Instagram/Facebook topluluk ve hassas içerik güvenlik denetçisisin.
Bu görsel bir otomatik haber paylaşımında (kaza/afet/yıkım haberi olabilir) kullanılacak.
Yalnızca ARKA PLAN FOTOĞRAFININ KENDİSİNİ değerlendir.

HABER BAŞLIĞI: {baslik}

Kan, kan izi, açık yara, ceset, örtülü naaş, enkazdan ağır yaralı/şokta mağdur, doğrultulmuş silah veya travmatik sahne varsa grafik_siddet_var_mi=true ve guvenli_mi=false ver.
Bina, şehir, enkazsız genel plan, yetkili/kişi portresi veya temiz saha görseli ise grafik_siddet_var_mi=false ve guvenli_mi=true ver.

Yanıtı JSON döndür."""

ISTEM = """Sen bir haber ve gayrimenkul editoryal ekibinin FOTO EDİTÖRÜSÜN. Bu fotoğrafın bu içerikte/haberde \
kullanılıp kullanılamayacağına karar vereceksin.

İÇERİK BAŞLIĞI / KONUSU: {baslik}
FOTOĞRAFTA GÖRÜNMESİ BEKLENEN: {konu}
GEREKLİ GÜNCEL BAĞLAM: {baglam}

Sırayla cevapla:

1) fotografta_ne_var: Fotoğrafta gerçekten NE gördüğünü tarif et. Mekânı, nesneleri, yapıları veya kişileri nesnel olarak yaz. Tahmin etme, GÖRDÜĞÜNÜ yaz.

2) konuyu_gosteriyor_mu: Fotoğraf "görünmesi beklenen" şeyi gösteriyor mu?
   ⚠️ Temsili fotoğraf da GEÇERLİDİR: gayrimenkul, arsa, konut, şantiye, tapu, imar, mahkeme, ekonomi veya ilgili temsili görseller true'dur. Yalnızca fotoğraf tamamen alakasız bir şeyi (ör. alakasız magazin, kedi/köpek, soyut çizim vb.) gösteriyorsa false ver.

3) baglam_uyuyor_mu: "Gerekli güncel bağlam" boşsa her zaman true ver.
   Doluysa fotoğraf o bağlama uyuyor mu? Bağlamla ÇELİŞEN bir şey görmüyorsan true ver — emin olamamak çelişki değildir.

4) filigran_veya_logo_var_mi: Fotoğrafın üzerinde göze batan başka bir haber sitesi/ajansı logosu (örn. AA, DHA, İHA, NTV vb.), TV kanalı amblemi, kırmızı/mavi 'SON DAKİKA' şeridi veya büyük bir filigran (watermark) var mı? Varsa true, temiz profesyonel fotoğrafsa false ver.

5) sebep: Kararını tek kısa cümleyle açıkla."""


def _anahtarlar() -> List[str]:
    """Denenecek Gemini anahtarları. Test modunda ağ yok: boş döner (testler bunu yamalar)."""
    if config.test_modu():
        return []
    anahtarlar = []
    for ad in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_YEDEK", "GEMINI_API_KEY_YEDEK2",
               "GEMINI_IMAGE_API_KEY", "GOOGLE_API_KEY"):
        deger = (os.getenv(ad) or "").strip()
        if deger and deger not in anahtarlar:
            anahtarlar.append(deger)
    return anahtarlar


def _kucult(foto: Image.Image) -> bytes:
    """Fotoğrafı RGBA/P/CMYK modlarından güvenle RGB JPEG baytına çevirir ve küçültür."""
    if foto.mode in ("RGBA", "LA") or (foto.mode == "P" and "transparency" in getattr(foto, "info", {})):
        rgba = foto.convert("RGBA")
        zemin = Image.new("RGB", rgba.size, (18, 19, 22))
        zemin.paste(rgba, mask=rgba.split()[3])
        kopya = zemin
    else:
        kopya = foto.convert("RGB")
    if max(kopya.size) > AZAMI_KENAR:
        oran = AZAMI_KENAR / max(kopya.size)
        kopya = kopya.resize(
            (max(1, int(kopya.width * oran)), max(1, int(kopya.height * oran))),
            Image.LANCZOS,
        )
    tampon = io.BytesIO()
    kopya.save(tampon, "JPEG", quality=80)
    return tampon.getvalue()


def _gemini_json_cagir(
    parts: List[Dict[str, Any]],
    sema: Dict[str, Any],
    modeller: List[str],
    anahtarlar: List[str],
    zaman_asimi: int = ZAMAN_ASIMI,
    temperature: float = 0.1,
    etiket: str = "görsel denetimi",
) -> tuple[Optional[Dict[str, Any]], str]:
    """Ortak Gemini Vision JSON çağrı yardımcısı; model ve anahtar yedeklemesi uygular."""
    govde = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": sema,
            "temperature": temperature,
        },
    }
    from . import generate_text
    anahtar_adlari = {k: ad for ad, k in generate_text._anahtarlari_al()}
    baslangic = time.monotonic()
    son_hata = "yanıt alınamadı"
    for model in modeller:
        for idx, anahtar in enumerate(anahtarlar):
            anahtar_adi = anahtar_adlari.get(anahtar, f"gd:{idx}:{anahtar[:8]}")
            if (model, anahtar_adi) in generate_text._TUKENMIS:
                continue
            if time.monotonic() - baslangic > AZAMI_TOPLAM_SURE:
                log.warning("%s süre sınırını aştı, atlanıyor", etiket)
                return None, "süre sınırı"
            try:
                cevap = requests.post(
                    UC_NOKTA.format(model=model),
                    headers={"x-goog-api-key": anahtar},
                    json=govde,
                    timeout=zaman_asimi,
                )
            except requests.RequestException as e:
                log.warning("%s ağ hatası (%s): %s", etiket, model, e)
                son_hata = f"ağ hatası ({type(e).__name__})"
                continue
            if cevap.status_code == 200:
                try:
                    ham = cevap.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(ham), ""
                except Exception as e:
                    log.warning("%s cevabı çözülemedi (%s): %s", etiket, model, e)
                    son_hata = f"cevap çözülemedi: {e}"
                    continue
            if cevap.status_code == 429:
                try:
                    if generate_text._gunluk_kota_hatasi(cevap.json()):
                        generate_text._TUKENMIS.add((model, anahtar_adi))
                except Exception:
                    pass
            son_hata = f"HTTP {cevap.status_code}"
            log.info("%s %s HTTP %s: %s", etiket, model, cevap.status_code, cevap.text[:120])
    return None, son_hata


def gorseli_denetle(
    foto: Image.Image,
    baslik: str,
    konu: str = "",
    baglam: str = "",
    ayarlar: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Fotoğrafın içeriğe uygunluğunu Gemini Vision'a sorar.

    Döner: şema sözlüğü, ya da denetim YAPILAMADIYSA None.
    ⚠️ None ile `konuyu_gosteriyor_mu=False` AYNI ŞEY DEĞİL. None 'soramadık'
    demektir (kota, ağ, anahtar yok) ve o durumda içerik akışını tıkamamak için
    fotoğraf kabul edilir.
    """
    anahtarlar = _anahtarlar()
    if not anahtarlar:
        log.warning("Gemini anahtarı yok, görsel denetimi atlanıyor")
        return None

    g = (ayarlar or {}).get("gemini", {}) or {}
    modeller = [g["model"]] if g.get("model") else list(MODELLER)
    zaman_asimi = g.get("zaman_asimi", ZAMAN_ASIMI)

    try:
        veri = base64.b64encode(_kucult(foto)).decode("ascii")
    except Exception as e:
        log.warning("görsel denetim için küçültülemedi: %s", e)
        return None

    govde = {
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": veri}},
                    {
                        "text": ISTEM.format(
                            baslik=baslik or "(yok)",
                            konu=konu or "(belirtilmemiş)",
                            baglam=baglam or "",
                        )
                    },
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": CEVAP_SEMASI,
            "temperature": 0.1,
        },
    }

    baslangic = time.monotonic()
    for model in modeller:
        for anahtar in anahtarlar:
            if time.monotonic() - baslangic > AZAMI_TOPLAM_SURE:
                log.warning("görsel denetimi süre sınırını aştı, atlanıyor")
                return None
            try:
                cevap = requests.post(
                    UC_NOKTA.format(model=model),
                    headers={"x-goog-api-key": anahtar},
                    json=govde,
                    timeout=zaman_asimi,
                )
            except requests.RequestException as e:
                log.warning("görsel denetimi ağ hatası (%s): %s", model, e)
                continue
            if cevap.status_code == 200:
                try:
                    ham = cevap.json()["candidates"][0]["content"]["parts"][0]["text"]
                    return json.loads(ham)
                except Exception as e:
                    log.warning("görsel denetim cevabı çözülemedi (%s): %s", model, e)
                    continue
            log.info("görsel denetimi %s HTTP %s: %s", model, cevap.status_code, cevap.text[:120])
    return None


def en_iyi_gorseli_sec(
    adaylar: List[Dict[str, Any]],
    baslik: str,
    konu: str = "",
    baglam: str = "",
    ozne_tipi: str = "",
    kategori: str = "",
    ayarlar: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Birden fazla aday fotoğrafı TEK Gemini 3.8 Flash Vision çağrısında kıyaslayıp
    yazılı banner / alakasız kırpıntı / bağlam uyumsuzluklarını eler ve en iyi kapağı seçer."""
    if not adaylar:
        return None
    anahtarlar = _anahtarlar()
    if not anahtarlar:
        log.warning("Gemini anahtarı yok, AI Foto Editörü atlanıyor")
        return None

    g = (ayarlar or {}).get("gemini", {}) or {}
    modeller = [m for m in dict.fromkeys([g.get("foto_editor_model") or g.get("model"), *MODELLER]) if m]
    zaman_asimi = min(25, int(g.get("zaman_asimi", ZAMAN_ASIMI) or ZAMAN_ASIMI))

    parts: List[Dict[str, Any]] = []
    gecerli_idler: List[int] = []
    for idx, aday in enumerate(adaylar):
        foto = aday.get("foto")
        if foto is None:
            continue
        try:
            veri = base64.b64encode(_kucult(foto)).decode("ascii")
        except Exception as e:
            log.debug("Foto Editörü aday #%d küçültülemedi: %s", idx, e)
            continue
        kaynak = aday.get("kaynak") or "bilinmiyor"
        parts.append({"text": f"[ADAY {idx} — Kaynak: {kaynak}, Boyut: {foto.width}x{foto.height}]"})
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": veri}})
        gecerli_idler.append(idx)

    if not gecerli_idler:
        return None

    parts.append({
        "text": FOTO_EDITORU_ISTEM.format(
            aday_sayisi=len(gecerli_idler),
            son_id=max(gecerli_idler),
            baslik=baslik or "(yok)",
            kategori=kategori or "(genel)",
            ozne_tipi=ozne_tipi or "(belirtilmemiş)",
            konu=konu or "(belirtilmemiş)",
            baglam=baglam or "",
        )
    })

    sonuc, _ = _gemini_json_cagir(
        parts, CEVAP_SEMASI_EDITOR, modeller, anahtarlar,
        zaman_asimi=zaman_asimi, temperature=0.1, etiket="AI Foto Editörü",
    )
    if not isinstance(sonuc, dict):
        return None

    degerlendirmeler: Dict[int, Dict[str, Any]] = {}
    for d in (sonuc.get("degerlendirmeler") or []):
        if not isinstance(d, dict) or not isinstance(d.get("id"), int):
            continue
        d_id = d["id"]
        if d_id in degerlendirmeler and (degerlendirmeler[d_id].get("yazili_banner_mi") or not degerlendirmeler[d_id].get("konu_uygun_mu", True)):
            continue
        degerlendirmeler[d_id] = d

    secilen_id = sonuc.get("en_iyi_id")
    if isinstance(secilen_id, int) and secilen_id in degerlendirmeler:
        d_sec = degerlendirmeler[secilen_id]
        sec_puan = int(d_sec.get("puan") or sonuc.get("en_iyi_puan") or 0)
        daha_temiz_var = any(
            d_id in gecerli_idler
            and not d.get("yazili_banner_mi")
            and not d.get("detay_kirpinti_mi")
            and d.get("konu_uygun_mu", True)
            and int(d.get("puan") or 0) >= 6
            for d_id, d in degerlendirmeler.items()
        )
        if (
            d_sec.get("yazili_banner_mi")
            or not d_sec.get("konu_uygun_mu", True)
            or sec_puan < 6
            or (d_sec.get("detay_kirpinti_mi") and daha_temiz_var)
        ):
            secilen_id = -1
    elif isinstance(secilen_id, int) and secilen_id in gecerli_idler:
        if int(sonuc.get("en_iyi_puan") or 0) < 6:
            secilen_id = -1

    if secilen_id not in gecerli_idler:
        temiz_adaylar = [
            d for d_id, d in degerlendirmeler.items()
            if d_id in gecerli_idler
            and not d.get("yazili_banner_mi")
            and d.get("konu_uygun_mu", True)
            and int(d.get("puan") or 0) >= 6
        ]
        if temiz_adaylar:
            temiz_adaylar.sort(key=lambda d: (0 if not d.get("detay_kirpinti_mi") else 1, -int(d.get("puan") or 0)))
            sonuc["en_iyi_id"] = temiz_adaylar[0]["id"]
            sonuc["en_iyi_puan"] = int(temiz_adaylar[0].get("puan") or 0)
        else:
            sonuc["en_iyi_id"] = -1
            sonuc["en_iyi_puan"] = 0
    else:
        sonuc["en_iyi_id"] = secilen_id
        if secilen_id in degerlendirmeler:
            sonuc["en_iyi_puan"] = int(degerlendirmeler[secilen_id].get("puan") or sonuc.get("en_iyi_puan") or 0)

    odak = sonuc.get("odak_x_yuzde")
    sonuc["odak_x_yuzde"] = max(0, min(100, int(odak))) if isinstance(odak, (int, float)) else 50
    return sonuc


def gorsel_guvenligi_denetle(
    foto: Image.Image,
    baslik: str,
    ayarlar: Optional[Dict[str, Any]] = None,
) -> tuple[bool, str]:
    """Kaza/yıkım/afet haberlerinde görselin hassas içerik riskini FAIL-CLOSED denetler."""
    anahtarlar = _anahtarlar()
    if not anahtarlar:
        return False, "GEMINI_API_KEY yok, görsel güvenlik doğrulanamadı"
    g = (ayarlar or {}).get("gemini", {}) or {}
    modeller = [m for m in dict.fromkeys([g.get("model"), *MODELLER]) if m]
    try:
        veri = base64.b64encode(_kucult(foto)).decode("ascii")
    except Exception as e:
        return False, f"görsel küçültülemedi: {e}"
    parts = [
        {"inline_data": {"mime_type": "image/jpeg", "data": veri}},
        {"text": ISTEM_GUVENLIK.format(baslik=baslik or "(yok)")},
    ]
    sonuc, son_hata = _gemini_json_cagir(
        parts, CEVAP_SEMASI_GUVENLIK, modeller, anahtarlar,
        zaman_asimi=min(25, int(g.get("zaman_asimi", ZAMAN_ASIMI) or ZAMAN_ASIMI)),
        temperature=0.0, etiket="görsel güvenlik",
    )
    if not isinstance(sonuc, dict):
        return False, f"görsel güvenlik denetimi yapılamadı ({son_hata})"
    if sonuc.get("grafik_siddet_var_mi") or not sonuc.get("guvenli_mi"):
        return False, f"grafik/hassas görsel riski: {(sonuc.get('sebep') or '')[:120]}"
    return True, f"görsel güvenli: {(sonuc.get('fotografta_ne_var') or '')[:80]}"


def odak_noktasi_tespit_et(
    foto: Image.Image,
    baslik: str = "",
    konu: str = "",
    ayarlar: Optional[Dict[str, Any]] = None,
) -> int:
    """Fotoğraftaki ana öznenin yatay odak yüzdesini (0-100) tespit eder."""
    try:
        sonuc = gorseli_denetle(foto, baslik=baslik, konu=konu, ayarlar=ayarlar)
        if sonuc and isinstance(sonuc.get("odak_x_yuzde"), (int, float)):
            return max(0, min(100, int(sonuc["odak_x_yuzde"])))
    except Exception as e:
        log.debug("odak noktası tespit edilemedi: %s", e)
    return 50
