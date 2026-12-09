"""
threads.py — Meta Threads API Yayın Modülü
Instabot / Daily Brief mimarisinden uyarlanmıştır.

Metin, tekil görsel ve çoklu slayt (Carousel) paylaşımları yapar.

ÖNEMLİ SAHA TECRÜBELERİ (instabot bulguları):
1. 2207052 / 2207003 ("An unknown error occurred"): Meta'nın medya işleme hattı görseli
   hemen indiremediğinde HTTP 400 altında bu kodları döner. 15 saniye bekleyip tekrar
   denendiğinde kendiliğinden geçer.
2. CONTAINER_ARASI_SANIYE: Threads art arda gelen medya isteklerini reddeder; carousel
   öğeleri arasında 12-15 sn aralık bırakmak zorunludur.
3. 4279009 ("Media Not Found"): Konteyner FINISHED olduktan hemen sonra publish çağrıldığında
   oluşan yarış durumu. Publish öncesi 2 sn bekleme bunu önler.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import requests

from . import config, filtre, gizlilik, haber_alanlari

log = logging.getLogger(__name__)

_TH_HATA = threading.local()


def _hata_notu_temizle() -> None:
    _TH_HATA.mesaj = ""


def _hata_notu_kaydet(mesaj: str) -> None:
    _TH_HATA.mesaj = gizlilik.maskele(str(mesaj or "").strip())[:240]


def son_hata_nedeni(temizle: bool = False) -> str:
    """Son Threads API çağrısında kaydedilen hata özetini döner."""
    mesaj = str(getattr(_TH_HATA, "mesaj", "") or "")
    if temizle:
        _TH_HATA.mesaj = ""
    return mesaj


def jeton_suresi_doldu_mu(hata_metni: str) -> bool:
    """Hata mesajının Threads OAuth jetonu süre dolumu/yetki düşüşü olup olmadığını döner."""
    m = str(hata_metni or "")
    return (
        "Session has expired" in m
        or "Error validating access token" in m
        or '"code": 190' in m
        or '"code":190' in m
        or "OAuthException" in m
    )

THREADS_TABAN = "https://graph.threads.net/v1.0"
GECICI_HATALAR = {429, 500, 502, 503, 504}
GECICI_ALT_KODLAR = {2207003, 2207032, 2207052}
MEDYA_BEKLEME_SANIYE = 15
CONTAINER_ARASI_SANIYE = 12
PUBLISH_ONCESI_SANIYE = 2
MEDYA_YOK_ALT_KODU = 4279009
AZAMI_DENEME = 5


def _hesap_bilgileri() -> Tuple[str, str]:
    token = config.env_al("THREADS_ACCESS_TOKEN")
    kullanici_id = config.env_al("THREADS_USER_ID")
    return kullanici_id, token


def kullanilabilir_mi() -> bool:
    kid, tok = _hesap_bilgileri()
    return bool(kid and tok)


def _konteyner_olustur(url: str, payload: Dict[str, Any]) -> Optional[str]:
    """
    Threads konteynerini geçici hatalara ve Meta medya indirme gecikmelerine
    (2207003 / 2207052) karşı dayanıklı biçimde oluşturur.
    """
    for deneme in range(1, AZAMI_DENEME + 1):
        try:
            resp = requests.post(url, data=payload, timeout=30)
            if resp.status_code == 200:
                return resp.json().get("id")

            # Hata kodlarını çözümle
            alt_kod = None
            try:
                hata_detay = resp.json().get("error", {})
                alt_kod = hata_detay.get("error_subcode")
            except Exception:
                pass

            if alt_kod in GECICI_ALT_KODLAR:
                log.warning(
                    "Threads geçici medya gecikmesi (subcode %s, %d sn bekleniyor, deneme %d/%d)",
                    alt_kod,
                    MEDYA_BEKLEME_SANIYE,
                    deneme,
                    AZAMI_DENEME,
                )
                time.sleep(MEDYA_BEKLEME_SANIYE)
                continue

            if resp.status_code in GECICI_HATALAR:
                bekle = 3 * deneme
                log.warning("Threads geçici HTTP %d hatası, %d sn sonra tekrar", resp.status_code, bekle)
                time.sleep(bekle)
                continue

            _hata_notu_kaydet(f"HTTP {resp.status_code}: {resp.text[:220]}")
            log.warning("Threads konteyner oluşturma başarısız [%d]: %s", resp.status_code, resp.text[:200])
            break
        except requests.RequestException as e:
            _hata_notu_kaydet(f"{type(e).__name__}: {e}")
            log.warning("Threads ağ hatası (deneme %d/%d): %s", deneme, AZAMI_DENEME, e)
            time.sleep(3 * deneme)

    return None


def _konteyner_bekle(creation_id: str, access_token: str, max_bekleme: int = 60) -> bool:
    url = f"{THREADS_TABAN}/{creation_id}"
    params = {"fields": "status", "access_token": access_token}

    baslangic = time.time()
    while time.time() - baslangic < max_bekleme:
        try:
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code == 200:
                durum = resp.json().get("status")
                if durum == "FINISHED":
                    # FINISHED ile yayın anı arasındaki küçük yarış durumunu önle (instabot 4279009 dersi)
                    time.sleep(PUBLISH_ONCESI_SANIYE)
                    return True
                elif durum == "ERROR":
                    log.error("Threads konteyner hatası: %s", resp.text)
                    return False
        except Exception as e:
            log.warning("Threads durum sorgulama hatası: %s", e)
        time.sleep(3)
    return False


def _yayina_al(creation_id: str, kullanici_id: str, access_token: str) -> Optional[str]:
    url = f"{THREADS_TABAN}/{kullanici_id}/threads_publish"
    payload = {"creation_id": creation_id, "access_token": access_token}

    for deneme in range(1, 4):
        try:
            resp = requests.post(url, data=payload, timeout=25)
            if resp.status_code == 200:
                post_id = resp.json().get("id")
                log.info("Threads yayını başarılı! ID: %s", post_id)
                return post_id

            # Media Not Found (4279009) geçici işleme gecikmesi olabilir
            alt_kod = None
            try:
                alt_kod = resp.json().get("error", {}).get("error_subcode")
            except Exception:
                pass

            if alt_kod == MEDYA_YOK_ALT_KODU:
                log.warning("Threads 4279009 Media Not Found, 4 sn bekleniyor (deneme %d/3)", deneme)
                time.sleep(4)
                continue

            if resp.status_code in GECICI_HATALAR:
                time.sleep(3 * deneme)
                continue

            _hata_notu_kaydet(f"HTTP {resp.status_code}: {resp.text[:220]}")
            log.warning("Threads yayınlama denemesi %d başarısız: %s", deneme, resp.text[:200])
            break
        except Exception as e:
            _hata_notu_kaydet(f"{type(e).__name__}: {e}")
            log.error("Threads yayınlama hatası (deneme %d): %s", deneme, e)
            time.sleep(3 * deneme)
    return None


def paylas(metin: str, gorsel_urlleri: Optional[List[str]] = None) -> Optional[str]:
    """Threads'te paylaşım yapar (Salt metin, tek görsel veya çoklu slayt)."""
    _hata_notu_temizle()
    kullanici_id, token = _hesap_bilgileri()
    if not kullanici_id or not token:
        log.warning("Threads kimlik bilgileri eksik (.env kontrol edin).")
        _hata_notu_kaydet("Threads kimlik bilgileri eksik")
        return None

    # Markdown yıldızlarını ve literal kaçış dizilerini temizle
    temiz_metin = filtre.markdown_temizle(metin)
    if len(temiz_metin) > 500:
        # Threads API katı 500 karakter sınırına sahiptir; kelime sınırından güvenli kırp
        kirpilmis = temiz_metin[:496]
        son_bosluk = kirpilmis.rfind(" ")
        if son_bosluk > 400:
            temiz_metin = kirpilmis[:son_bosluk] + "..."
        else:
            temiz_metin = kirpilmis + "..."
    url = f"{THREADS_TABAN}/{kullanici_id}/threads"

    # 1. Salt Metin Paylaşımı
    if not gorsel_urlleri:
        payload = {"media_type": "TEXT", "text": temiz_metin, "access_token": token}
        creation_id = _konteyner_olustur(url, payload)
        if creation_id:
            return _yayina_al(creation_id, kullanici_id, token)
        return None

    # 2. Tek Görsel
    if len(gorsel_urlleri) == 1:
        payload = {
            "media_type": "IMAGE",
            "image_url": gorsel_urlleri[0],
            "text": temiz_metin,
            "access_token": token,
        }
        creation_id = _konteyner_olustur(url, payload)
        if creation_id and _konteyner_bekle(creation_id, token):
            return _yayina_al(creation_id, kullanici_id, token)
        return None

    # 3. Carousel (Çoklu Slayt)
    cocuk_idler = []
    for idx, g_url in enumerate(gorsel_urlleri[:10]):
        payload = {
            "media_type": "IMAGE",
            "image_url": g_url,
            "is_carousel_item": "true",
            "access_token": token,
        }
        cid = _konteyner_olustur(url, payload)
        if cid:
            cocuk_idler.append(cid)
        else:
            log.warning("Threads carousel slaytı oluşturulamadı: %s", g_url)
            if jeton_suresi_doldu_mu(son_hata_nedeni()):
                return None

        # Meta'nın ardışık istek sınırlamasına karşı güvenli bekleme
        if idx < len(gorsel_urlleri[:10]) - 1:
            time.sleep(CONTAINER_ARASI_SANIYE)

    if len(cocuk_idler) < 2:
        log.error("Threads carousel için en az 2 geçerli görsel gerekli, %d adet elde edildi.", len(cocuk_idler))
        return None

    payload = {
        "media_type": "CAROUSEL",
        "children": ",".join(cocuk_idler),
        "text": temiz_metin,
        "access_token": token,
    }
    creation_id = _konteyner_olustur(url, payload)
    if creation_id and _konteyner_bekle(creation_id, token):
        return _yayina_al(creation_id, kullanici_id, token)

    return None


def _metni_sinirla(metin: str, sinir: int = 480) -> str:
    temiz = filtre.markdown_temizle(metin)
    if len(temiz) <= sinir:
        return temiz
    kirpilmis = temiz[: max(1, sinir - 4)]
    son_bosluk = kirpilmis.rfind(" ")
    if son_bosluk > max(40, int(sinir * 0.6)):
        kirpilmis = kirpilmis[:son_bosluk]
    return kirpilmis.rstrip(" ,;:") + "..."


def _kaynak_etiketi(detay: Dict[str, Any]) -> str:
    ham = str(detay.get("kaynak") or "").strip()
    if not ham:
        return ""
    k = filtre.kucult(ham)
    if k == "edm" or k.startswith(("edm ", "edm\t")):
        return ""
    return ham


def _b5_haber_mi(detay: Dict[str, Any]) -> bool:
    fmt = str(detay.get("format_turu") or detay.get("format") or "").strip().lower()
    bicim = str(detay.get("bicim") or "").strip().upper()
    return (
        bicim == "B5"
        or fmt in ("dailybrief", "haber", "haber_dailybrief", "b5")
        or bool(detay.get("detay_yazisi"))
    )


def _bloklari_birlestir(bloklar: List[str], hedef_adet: int, sinir: int = 460) -> List[str]:
    """Fazla detay bloğu varsa cümle/paragraf kaybetmeden hedef sayfa sayısına paketler."""
    temizler = [b.strip() for b in bloklar if b and b.strip()]
    if hedef_adet <= 0:
        return []
    if len(temizler) <= hedef_adet:
        return temizler
    sonuc = list(temizler)
    while len(sonuc) > hedef_adet:
        en_kisa_birlesim = None
        for idx in range(len(sonuc) - 1):
            aday = f"{sonuc[idx]}\n\n{sonuc[idx + 1]}"
            if len(aday) <= sinir:
                puan = len(aday)
                if en_kisa_birlesim is None or puan < en_kisa_birlesim[0]:
                    en_kisa_birlesim = (puan, idx, aday)
        if en_kisa_birlesim is not None:
            _, idx, aday = en_kisa_birlesim
            sonuc[idx : idx + 2] = [aday]
        else:
            break
    # Hâlâ hedef sayfadan fazlaysa önce ardışık detay paragraflarını, yoksa en kısa komşu çifti sığdır
    while len(sonuc) > hedef_adet and len(sonuc) >= 2:
        secilen_idx = None
        for idx in range(len(sonuc) - 1):
            if sonuc[idx].startswith("🔍 Detay") and sonuc[idx + 1].startswith("🔍 Detay"):
                secilen_idx = idx
                break
        if secilen_idx is None:
            secilen_idx = min(
                range(len(sonuc) - 1),
                key=lambda i: len(sonuc[i]) + len(sonuc[i + 1]),
            )
        birlesik = _metni_sinirla(f"{sonuc[secilen_idx]}\n\n{sonuc[secilen_idx + 1]}", sinir)
        sonuc[secilen_idx : secilen_idx + 2] = [birlesik]
    return sonuc


def _orta_parcalari_derle(detay: Dict[str, Any], haber_mi: bool) -> List[str]:
    """Şemaya göre kapak dışındaki detay ve analiz bloklarını sırayla derler."""
    parcalar: List[str] = []

    # 1. Güncel B5 / dailybrief haber alanları (detay_yazisi, alinti, neden_onemli, sana_etkisi, sırada_ne_var)
    paragraflar = haber_alanlari.detay_paragraflari(detay, kalin=False) if detay.get("detay_yazisi") else []
    if paragraflar:
        for idx, p in enumerate(paragraflar, 1):
            parcalar.append(f"🔍 Detay ({idx}):\n\n{p}")
        soz, sahibi = haber_alanlari.alinti(detay)
        if soz:
            parcalar.append(f"💬 “{soz}”" + (f" — {sahibi}" if sahibi else ""))
        neden = haber_alanlari.kalin_sil(detay.get("neden_onemli")).strip()
        if neden:
            parcalar.append(f"📊 Neden Önemli?\n\n{neden}")
        etki = haber_alanlari.sana_etkisi(detay)
        if etki:
            parcalar.append(f"💡 Ne Anlama Geliyor?\n\n{etki}")
        sirada = haber_alanlari.kalin_sil(detay.get("sirada_ne_var")).strip()
        if sirada:
            parcalar.append(f"⏭️ Sırada Ne Var?\n\n{sirada}")
        return parcalar

    # 2. Otorite / İlan Şeması: slayt_2_detay
    s2 = detay.get("slayt_2_detay", {})
    if isinstance(s2, dict) and s2:
        if "kart_1" in s2:
            k1 = s2["kart_1"]
            parcalar.append(f"⚠️ {k1.get('baslik', '')}\n\n{k1.get('aciklama', '')}".strip())
        if "kart_2" in s2:
            k2 = s2["kart_2"]
            parcalar.append(f"⚖️ {k2.get('baslik', '')}\n\n{k2.get('aciklama', '')}".strip())
        elif "kartlar" in s2 and isinstance(s2["kartlar"], list):
            for k in s2["kartlar"]:
                parcalar.append(f"🔹 {k.get('baslik', '')}\n\n{k.get('aciklama', '')}".strip())
    elif detay.get("yanlis_metin") or detay.get("dogru_metin"):
        yanlis = str(detay.get("yanlis_metin") or "").strip()
        dogru = str(detay.get("dogru_metin") or "").strip()
        altin = str(detay.get("altin_kural") or "").strip()
        if yanlis:
            parcalar.append(f"❌ Yaygın Yanlış:\n\n{yanlis}")
        if dogru or altin:
            ek = f"\n\n💡 Altın Kural: {altin}" if altin else ""
            parcalar.append(f"✅ Doğrusu:\n\n{dogru}{ek}".strip())
    elif detay.get("olay_detay") or detay.get("yargitay_hukmu"):
        olay = str(detay.get("olay_detay") or "").strip()
        hukum = str(detay.get("yargitay_hukmu") or "").strip()
        ders = str(detay.get("cikarilacak_ders") or "").strip()
        if olay:
            parcalar.append(f"📂 Örnek Olay:\n\n{olay}")
        if hukum or ders:
            ek = f"\n\n📌 Çıkarılacak Ders: {ders}" if ders else ""
            parcalar.append(f"⚖️ Kanuna Göre Sonuç:\n\n{hukum}{ek}".strip())
    elif detay.get("net_cevap"):
        cevap = str(detay.get("net_cevap") or "").strip()
        aciklama = str(detay.get("aciklama") or "").strip()
        tavsiye = str(detay.get("tavsiye_metin") or "").strip()
        blok = f"💬 Net Cevap:\n\n{cevap}" + (f"\n\n{aciklama}" if aciklama else "")
        parcalar.append(blok.strip())
        if tavsiye:
            parcalar.append(f"📌 Resmi Adım:\n\n{tavsiye}")

    # 2b. Eski Haber Şeması: Detay Maddeleri (B5 dışındaki eski kayıtlar)
    detay_maddeleri = detay.get("detay_maddeleri") or []
    if detay_maddeleri and not s2:
        for idx, dm in enumerate(detay_maddeleri, 1):
            if isinstance(dm, dict):
                etiket = dm.get("etiket", f"Madde {idx}").strip()
                metin = dm.get("metin", "").strip()
                txt = f"🔹 {etiket}\n\n{metin}".strip()
            else:
                txt = f"🔹 Madde {idx}: {str(dm)}".strip()
            parcalar.append(txt)

    # 3. Çözüm Adımları (slayt_3_cozum)
    s3 = detay.get("slayt_3_cozum", {})
    if isinstance(s3, dict):
        for idx, m in enumerate(s3.get("maddeler", []), start=1):
            if isinstance(m, dict):
                txt = f"✅ Adım {idx}: {m.get('baslik', '')}\n\n{m.get('aciklama', '')}".strip()
            else:
                txt = f"✅ Adım {idx}: {str(m)}".strip()
            parcalar.append(txt)

    if haber_mi and not parcalar:
        yedek = (
            haber_alanlari.sana_etkisi(detay)
            or str(detay.get("neden_onemli") or "").strip()
            or str(detay.get("caption_threads") or detay.get("threads_metin") or "").strip()
        )
        if yedek:
            parcalar.append(f"🔍 Özet:\n\n{yedek}")
    return [p for p in parcalar if p]


def metinleri_slaytlara_dagit(
    haber_veya_detay: Dict[str, Any],
    gorsel_urlleri: List[str],
) -> List[Dict[str, str]]:
    """
    Her slayt görseli için Threads karakter limitine (<= 500) tam uygun,
    parça parça zincir metinleri üretir.
    """
    if not isinstance(haber_veya_detay, dict) or not gorsel_urlleri:
        return []

    detay = dict(haber_veya_detay)
    if "detay_metni" in haber_veya_detay and isinstance(haber_veya_detay["detay_metni"], str):
        try:
            ayristirilmis = json.loads(haber_veya_detay["detay_metni"])
            if isinstance(ayristirilmis, dict):
                detay = {
                    **haber_veya_detay,
                    **{k: v for k, v in ayristirilmis.items() if v not in (None, "")},
                }
        except Exception:
            detay = haber_veya_detay

    toplam_slayt = len(gorsel_urlleri)
    if toplam_slayt == 0:
        return []

    haber_mi = _b5_haber_mi(detay)
    manset_p1 = detay.get("manset_parca_1") or detay.get("manset") or detay.get("orijinal_baslik") or ""
    manset_v = detay.get("manset_vurgu", "")
    manset_p2 = detay.get("manset_parca_2", "")
    tam_manset = f"{manset_p1} {manset_v} {manset_p2}".strip()
    spot = str(detay.get("spot") or detay.get("slayt_ozet") or detay.get("orijinal_ozet") or "").strip()
    kaynak = _kaynak_etiketi(detay)

    # 1. Kapak Metni (Kanca & Merak Boşluğu ile Zincir Başlangıcı)
    if haber_mi:
        on_ek = "🚨 SON DAKİKA | " if detay.get("son_dakika") else "📰 "
        baslik_satir = f"{on_ek}{tam_manset}".strip()
        alt_satirlar = ([f"Kaynak: {kaynak}"] if kaynak else []) + ["👇 Ayrıntılar ve değerlendirme zincirde 🧵"]
        if spot:
            aday = "\n\n".join([baslik_satir, spot, *alt_satirlar])
            if len(filtre.markdown_temizle(aday)) > 480:
                sabit_uzunluk = len(filtre.markdown_temizle("\n\n".join([baslik_satir, *alt_satirlar]))) + 6
                spot_sinir = max(40, 480 - sabit_uzunluk)
                kapak_metin = "\n\n".join([baslik_satir, _metni_sinirla(spot, spot_sinir), *alt_satirlar])
            else:
                kapak_metin = aday
        else:
            kapak_metin = "\n\n".join([baslik_satir, *alt_satirlar])
    elif spot:
        kapak_metin = f"📌 {tam_manset}\n\n{spot}\n\n👇 Detaylar ve yasal haklar zincirde 🧵".strip()
    else:
        kapak_metin = f"📌 {tam_manset}\n\n👇 Kritik detaylar ve çözüm adımları zincirde 🧵".strip()

    orta_bloklar = _orta_parcalari_derle(detay, haber_mi)
    if toplam_slayt > 1:
        orta_bloklar = _bloklari_birlestir(orta_bloklar, max(1, toplam_slayt - 1))

    # 4. Kapanış / CTA (Soru sorulmaz, doğrudan kaydet ve koru çağrısı)
    cta = (detay.get("slayt_4_cta") or {}).get("kaydet_metni") or (detay.get("slayt_4_cta") or {}).get("cagri_metni") or ""
    if not cta:
        cta = (
            "Silivri ve Trakya gayrimenkul gündemini takip etmek için bu zinciri kaydedin."
            if haber_mi
            else "Mülk ve kira kararlarınızda yasal haklarınızı korumak için bu zinciri kaydedin."
        )
    kapanis_metin = (
        f"🤝 {cta}\n\n"
        "Silivri ve Trakya gayrimenkul yatırımlarınızda yanınızdayız.\n\n"
        "EDM Yapı & Gayrimenkul · edmyapigayrimenkul.com\n"
        "#EDMYapıGayrimenkul #Silivri #Gayrimenkul #Yatırım"
    ).strip()

    sayfalar: List[Dict[str, str]] = []
    toplam_hedef = len(gorsel_urlleri)
    for i, g_url in enumerate(gorsel_urlleri):
        orta_idx = i - 1
        if i == 0:
            metin = kapak_metin
        elif i == toplam_hedef - 1 and toplam_hedef > 1:
            if orta_idx < len(orta_bloklar):
                # Son slaytta son detay/özet bloğu ile kısa kurumsal CTA'yı birleştir; sığmazsa detayı koru
                kalan_madde = orta_bloklar[orta_idx]
                kisa_cta = f"🤝 {cta}\n\nEDM Yapı & Gayrimenkul · edmyapigayrimenkul.com"
                birlesik = f"{kalan_madde}\n\n{kisa_cta}"
                if len(filtre.markdown_temizle(birlesik)) <= 480:
                    metin = birlesik
                else:
                    yer = max(120, 480 - len(filtre.markdown_temizle(kisa_cta)) - 6)
                    metin = f"{_metni_sinirla(kalan_madde, yer)}\n\n{kisa_cta}"
            else:
                metin = kapanis_metin
        elif orta_idx < len(orta_bloklar):
            metin = orta_bloklar[orta_idx]
        else:
            # Orta slaytta detay bloğu azsa kapanış CTA'sını tekrarlama; kısa özet/bağlam ver
            yedek_orta = (
                haber_alanlari.sana_etkisi(detay)
                or str(detay.get("caption_threads") or detay.get("threads_metin") or "").strip()
                or spot
                or tam_manset
            )
            metin = f"📌 {yedek_orta}".strip() if yedek_orta else f"📌 {tam_manset}".strip()
        sayfalar.append({"gorsel_url": g_url, "metin": _metni_sinirla(metin, 480)})

    return sayfalar


def zincir_paylas(sayfalar: List[Dict[str, str]]) -> Optional[str]:
    """Zinciri yayınlar, kök gönderi kimliğini döner (geriye uyumlu arayüz)."""
    return zincir_paylas_sonuc(sayfalar)["kok_id"]


def zincir_paylas_sonuc(sayfalar: List[Dict[str, str]]) -> Dict[str, Any]:
    """
    Threads'te 4:5 görselleri ve her sayfanın metnini parça parça
    birbirine bağlı bir yanıt zinciri (Thread Chain) olarak yayınlar.

    Kaç parçanın GERÇEKTEN yayınlandığını da döner: {"kok_id", "yayinlanan",
    "toplam", "eksik"}. Önceki arayüz yalnızca kök kimliği dönüyordu ve rapor
    planlanan sayıyı basıyordu — #241'de 6 parçanın 4'ü yayınlandığı halde
    "6 parçalı zincir paylaşıldı ✓" yazdı; eksik olanlar kapanış slaytlarıydı.
    """
    _hata_notu_temizle()
    sonuc: Dict[str, Any] = {"kok_id": None, "yayinlanan": 0, "toplam": len(sayfalar or []), "eksik": []}
    kullanici_id, token = _hesap_bilgileri()
    if not kullanici_id or not token:
        log.warning("Threads kimlik bilgileri eksik (.env kontrol edin).")
        return sonuc

    if not sayfalar:
        log.warning("Zincir için sayfa verisi bulunamadı.")
        return sonuc

    url = f"{THREADS_TABAN}/{kullanici_id}/threads"
    kok_id: Optional[str] = None
    onceki_id: Optional[str] = None

    for idx, sayfa in enumerate(sayfalar):
        g_url = sayfa.get("gorsel_url")
        metin = filtre.markdown_temizle(sayfa.get("metin", ""))
        if len(metin) > 500:
            metin = metin[:495].rsplit(" ", 1)[0] + "..."

        payload: Dict[str, Any] = {
            "media_type": "IMAGE",
            "image_url": g_url,
            "text": metin,
            "access_token": token,
        }
        if onceki_id:
            payload["reply_to_id"] = onceki_id

        log.info("Threads zincir parçası %d/%d oluşturuluyor...", idx + 1, len(sayfalar))
        cid = _konteyner_olustur(url, payload)
        if not cid or not _konteyner_bekle(cid, token):
            log.warning("Threads zincir parçası %d hazırlanamadı.", idx + 1)
            sonuc["eksik"].append(idx + 1)
            if jeton_suresi_doldu_mu(son_hata_nedeni()):
                break
            continue

        yeni_id = _yayina_al(cid, kullanici_id, token)
        if yeni_id:
            if not kok_id:
                kok_id = yeni_id
            onceki_id = yeni_id
            sonuc["yayinlanan"] += 1
            log.info("Threads zincir parçası %d yayınlandı: ID=%s", idx + 1, yeni_id)
        else:
            log.warning("Threads zincir parçası %d yayına alınamadı.", idx + 1)
            sonuc["eksik"].append(idx + 1)

        if idx < len(sayfalar) - 1:
            time.sleep(CONTAINER_ARASI_SANIYE)

    sonuc["kok_id"] = kok_id
    return sonuc


def zincir_halkalari(ana_id: str) -> List[Dict[str, Any]]:
    """Zincirdeki mevcut yanıtları yayın sırasına göre döner (ana gönderi hariç)."""
    _, token = _hesap_bilgileri()
    if not token or not ana_id:
        return []
    try:
        r = requests.get(
            f"{THREADS_TABAN}/{ana_id}/conversation",
            params={"access_token": token, "fields": "id,timestamp"},
            timeout=15,
        )
        if r.status_code == 200:
            yanitlar = r.json().get("data", []) or []
            return sorted(yanitlar, key=lambda x: x.get("timestamp", ""))
    except Exception as e:
        log.warning("Threads zincir halkaları okunamadı (%s): %s", ana_id, e)
    return []


def zinciri_tamamla(ana_id: str, sayfalar: List[Dict[str, str]]) -> Tuple[int, int]:
    """Yarım kalmış bir Threads zincirine eksik halkaları kaldığı yerden ekler."""
    kullanici_id, token = _hesap_bilgileri()
    if not kullanici_id or not token or not ana_id or not sayfalar:
        return 0, len(sayfalar or [])

    mevcut = zincir_halkalari(ana_id)
    yayinlanmis = len(mevcut) + 1
    if yayinlanmis >= len(sayfalar):
        return yayinlanmis, len(sayfalar)

    url = f"{THREADS_TABAN}/{kullanici_id}/threads"
    onceki_id = mevcut[-1]["id"] if mevcut else ana_id
    for sira in range(yayinlanmis, len(sayfalar)):
        sayfa = sayfalar[sira]
        time.sleep(CONTAINER_ARASI_SANIYE)
        metin = filtre.markdown_temizle(sayfa.get("metin", ""))
        if len(metin) > 500:
            metin = _metni_sinirla(metin, 495)
        payload: Dict[str, Any] = {
            "media_type": "IMAGE" if sayfa.get("gorsel_url") else "TEXT",
            "text": metin,
            "reply_to_id": onceki_id,
            "access_token": token,
        }
        if sayfa.get("gorsel_url"):
            payload["image_url"] = sayfa["gorsel_url"]
        cid = _konteyner_olustur(url, payload)
        if not cid or (sayfa.get("gorsel_url") and not _konteyner_bekle(cid, token)):
            log.warning("Threads tamamlama %d. halkada durdu.", sira + 1)
            return sira, len(sayfalar)
        yeni_id = _yayina_al(cid, kullanici_id, token)
        if not yeni_id:
            return sira, len(sayfalar)
        onceki_id = yeni_id
    return len(sayfalar), len(sayfalar)


def post_baglantisi(post_id: str) -> str:
    """Threads post bağlantısı — Telegram sonucunda göstermek için."""
    if not post_id:
        return ""
    try:
        token = config.env_al("THREADS_ACCESS_TOKEN")
        if token:
            url = f"https://graph.threads.net/v1.0/{post_id}?fields=permalink&access_token={token}"
            r = requests.get(url, timeout=10)
            if r.status_code == 200:
                p = r.json().get("permalink")
                if p:
                    return p
    except Exception:
        pass
    return f"https://www.threads.net/@edmyapigayrimenkul/post/{post_id}"


def zinciri_sil(ana_id: str) -> Tuple[int, int]:
    """Bir Threads zincirini veya tekil gönderiyi tamamen siler (Instabot standardı).

    (silinen, toplam) döner.
    Önce yanıtlar, en sonda ana gönderi silinir.
    """
    _, token = _hesap_bilgileri()
    if not token or not ana_id:
        return 0, 0

    yanitlar: List[str] = []
    try:
        url = f"{THREADS_TABAN}/{ana_id}/conversation"
        r = requests.get(url, params={"access_token": token, "fields": "id"}, timeout=15)
        if r.status_code == 200:
            yanitlar = [x["id"] for x in r.json().get("data", [])]
    except Exception as e:
        log.warning("Threads zinciri okunamadı (%s): %s", ana_id, e)

    hedefler = yanitlar + [ana_id]
    silinen = 0
    for h in hedefler:
        try:
            res = requests.delete(f"{THREADS_TABAN}/{h}", params={"access_token": token}, timeout=15)
            if res.status_code in (200, 204) or (res.json() if res.content else {}).get("success"):
                silinen += 1
                log.info("Threads gönderisi silindi: %s", h)
            else:
                log.warning("Threads gönderisi silinemedi (%s): %s", h, res.text[:120])
        except Exception as e:
            log.warning("Threads silme hatası (%s): %s", h, e)

    return silinen, len(hedefler)


def postu_sil(post_id: str) -> bool:
    """Tekil Threads gönderisini siler."""
    silinen, _ = zinciri_sil(post_id)
    return silinen > 0

