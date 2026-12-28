"""
instagram.py — Instagram Graph API Yayın Modülü
Tekil görsel, çoklu slayt (Carousel) ve Reels (video) yayınlar.
Instabot mimarisinden uyarlanmıştır.
"""

from __future__ import annotations

import io
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps
import requests

from . import config, gizlilik, upload_image

log = logging.getLogger(__name__)

_TH_HATA = threading.local()


def son_hata_nedeni(temizle: bool = False) -> str:
    """Son Instagram yayın çağrısındaki en güncel Graph API veya ağ hatası özetini döner."""
    mesaj = str(getattr(_TH_HATA, "mesaj", "") or "")
    if temizle:
        _TH_HATA.mesaj = ""
    return mesaj


def _hata_notu_kaydet(mesaj: str) -> None:
    temiz = gizlilik.maskele(str(mesaj or "").strip())
    _TH_HATA.mesaj = temiz[:240]


def _hata_notu_temizle() -> None:
    _TH_HATA.mesaj = ""


def _cevap_hata_ozeti(resp: requests.Response) -> str:
    try:
        err = (resp.json() or {}).get("error") or {}
        kod = err.get("code")
        alt = err.get("error_subcode")
        msg = err.get("error_user_msg") or err.get("message") or resp.text[:140]
        kod_str = f"{kod}/{alt}" if alt else (f"{kod}" if kod else str(resp.status_code))
        return f"HTTP {resp.status_code} ({kod_str}): {msg}"
    except Exception:
        return f"HTTP {resp.status_code}: {resp.text[:140]}"

GRAPH_TABAN = "https://graph.facebook.com/v21.0"
CIKTI_KLASORU = Path("data/output")

GECICI_HATALAR = {429, 500, 502, 503, 504}
# Instagram Graph API geçici alt hata kodları:
# 2207003: Medyanın indirilmesi çok uzun sürüyor (Timeout)
# 2207032: Medya geçici olarak işlenemedi
# 2207052: Only photo or video can be accepted (Medya indirme başarısız / geçici erişim gecikmesi)
# Instagram 'is_transient: false' dese dahi bu hatalar karşı tarafın anlık durumundan kaynaklıdır ve geçicidir.
GECICI_ALT_KODLAR = {2207003, 2207032, 2207052}
MEDYA_BEKLEME_SANIYE = 15
MEDYA_AZAMI_DENEME = 6


def _alt_kod(cevap: requests.Response) -> Optional[int]:
    """Graph API hata cevabından `error_subcode`'u çıkarır."""
    try:
        return cevap.json().get("error", {}).get("error_subcode")
    except Exception:
        return None


def _hesap_bilgileri() -> Tuple[str, str]:
    token = config.env_al("INSTAGRAM_ACCESS_TOKEN")
    hesap_id = config.env_al("INSTAGRAM_ACCOUNT_ID")
    return hesap_id, token


def _konteyner_durumu_bekle(creation_id: str, access_token: str, max_bekleme: int = 60) -> bool:
    """Yüklenen medyanın işlenmesini bekler (FINISHED durumuna gelene kadar)."""
    url = f"{GRAPH_TABAN}/{creation_id}"
    params = {"fields": "status_code,status", "access_token": access_token}

    baslangic = time.time()
    while time.time() - baslangic < max_bekleme:
        try:
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code == 200:
                durum = resp.json().get("status_code")
                if durum == "FINISHED":
                    return True
                elif durum in ("ERROR", "EXPIRED"):
                    log.error("Konteyner işleme başarısız: %s", resp.text)
                    _hata_notu_kaydet(f"konteyner {durum}: {resp.text[:160]}")
                    return False
        except Exception as e:
            log.warning("Durum sorgulama hatası: %s", e)
        time.sleep(3)
    _hata_notu_kaydet(f"konteyner zaman aşımı ({creation_id})")
    return False


def _yayina_al(creation_id: str, hesap_id: str, access_token: str) -> Optional[str]:
    """Hazır konteyneri yayına alır (media_publish)."""
    url = f"{GRAPH_TABAN}/{hesap_id}/media_publish"
    payload = {"creation_id": creation_id, "access_token": access_token}

    son_hata = "media_publish başarısız"
    for deneme in range(3):
        try:
            resp = requests.post(url, data=payload, timeout=25)
            if resp.status_code == 200:
                post_id = resp.json().get("id")
                log.info("Instagram yayını başarılı! Post ID: %s", post_id)
                return post_id
            son_hata = _cevap_hata_ozeti(resp)
            log.warning("Yayınlama denemesi %d başarısız: %s", deneme + 1, resp.text)
            time.sleep(3)
        except Exception as e:
            son_hata = f"{type(e).__name__}: {e}"
            log.error("Yayınlama isteği hatası: %s", e)
            time.sleep(3)
    _hata_notu_kaydet(son_hata)
    return None


def gorselleri_4_5_yap(gorsel_urlleri: List[str]) -> List[str]:
    """
    Instagram Akış (Feed Carousel & Tekil Post) için görselleri içerik tasarımını bozmadan
    kesin 4:5 (1080x1350) formatına getirir.

    9:16 (1080x1920) slaytlar veya orantısız dikey fotoğraflar dikeyde merkezi 1080x1350
    olarak kırpılır ve yeniden CDN'e yüklenir.
    Görsel zaten 4:5 oranındaysa (en-boy ~0.8) dokunulmaz.
    """
    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    yeni_urller = []

    for i, u in enumerate(gorsel_urlleri):
        try:
            im = None
            dosya_adi = None

            # 1. Doğrudan yerel dosya yolu verilmiş olabilir mi?
            p = Path(str(u))
            if p.exists() and p.is_file():
                with Image.open(p) as _img:
                    im = ImageOps.exif_transpose(_img).convert("RGB")
                dosya_adi = p.stem
            elif isinstance(u, str) and (u.startswith("http://") or u.startswith("https://")):
                # 2. Upload önbelleğinde yerel karşılığı var mı?
                yerel = upload_image.yerel_karsiligi(u)
                if yerel and yerel.exists() and yerel.is_file():
                    with Image.open(yerel) as _img:
                        im = ImageOps.exif_transpose(_img).convert("RGB")
                    dosya_adi = yerel.stem
                else:
                    # 3. CIKTI_KLASORU altında aynı isimli dosya var mı?
                    temiz_ad = u.split("?")[0].split("/")[-1]
                    yerel_dosya = CIKTI_KLASORU / temiz_ad
                    if yerel_dosya.exists():
                        with Image.open(yerel_dosya) as _img:
                            im = ImageOps.exif_transpose(_img).convert("RGB")
                        dosya_adi = yerel_dosya.stem
                    else:
                        # 4. Uzak URL'den indir
                        headers = {"User-Agent": "Mozilla/5.0"}
                        r = requests.get(u, headers=headers, timeout=25)
                        r.raise_for_status()
                        with Image.open(io.BytesIO(r.content)) as _img:
                            im = ImageOps.exif_transpose(_img).convert("RGB")
                        dosya_adi = Path(temiz_ad).stem if temiz_ad else f"feed_{int(time.time())}_{i}"

            if im is None:
                yeni_urller.append(u)
                continue

            w, h = im.size
            # Zaten 4:5 (en-boy oranı ~0.8) ise dokunma
            if abs((w / h) - (4 / 5)) < 0.03:
                yeni_urller.append(u)
                continue

            # 9:16 veya 4:5'ten daha uzun dikey görsel ise merkezi 4:5 kırp
            if h > w * 1.25:
                target_h = int(w * 1350 / 1080)
                crop_y = (h - target_h) // 2
                cropped = im.crop((0, crop_y, w, crop_y + target_h))

                if cropped.mode in ("RGBA", "P"):
                    cropped = cropped.convert("RGB")

                hedef_dosya = CIKTI_KLASORU / f"{dosya_adi}_4_5.jpg"
                cropped.save(hedef_dosya, "JPEG", quality=95, optimize=True)

                yuklenen_url = upload_image.gorsel_yukle(hedef_dosya)
                if yuklenen_url:
                    log.info("Instagram Feed için görsel 4:5 formatına kırpıldı ve yüklendi: %s -> %s", dosya_adi, yuklenen_url)
                    yeni_urller.append(yuklenen_url)
                    continue

            # Kırpma gerekmediyse veya yüklenemediyse orijinali koru
            yeni_urller.append(u)

        except Exception as e:
            log.warning("Görsel 4:5 dönüştürme hatası (%s): %s — orijinal URL kullanılıyor", u, e)
            yeni_urller.append(u)

    return yeni_urller


def _cdn_yedek_dene(mevcut_url: str) -> Optional[str]:
    """Meta 2207052 döndüğünde görseli alternatif bir CDN'e taşıyıp yeni URL'yi döner."""
    try:
        yeni = upload_image.url_yedek_cdnye_tasi(mevcut_url)
        if yeni and yeni != mevcut_url:
            log.warning("Instagram 2207052 sonrası görsel alternatif CDN'e taşındı: %s -> %s", mevcut_url, yeni)
            return yeni
    except Exception as e:
        log.warning("Alternatif CDN taşıma hatası (%s): %s", mevcut_url, e)
    return None


def tekil_gorsel_yayinla(gorsel_url: str, caption: str) -> Optional[str]:
    """Tek bir görseli Instagram'da paylaşır (4:5 format güvencesiyle)."""
    _hata_notu_temizle()
    hesap_id, token = _hesap_bilgileri()
    if not hesap_id or not token:
        log.warning("Instagram hesap bilgileri eksik (.env kontrol edin).")
        _hata_notu_kaydet("Instagram hesap ID veya erişim jetonu eksik")
        return None

    # 4:5 format güvencesi (boş liste koruması)
    donusen = gorselleri_4_5_yap([gorsel_url]) if gorsel_url else []
    if not donusen:
        _hata_notu_kaydet("Geçerli görsel URL'si bulunamadı")
        return None
    gorsel_url = donusen[0]

    # 1. Konteyner oluştur (Geçici alt kod, 2207052 CDN yedeği ve ağ hatası korumalı)
    url = f"{GRAPH_TABAN}/{hesap_id}/media"
    payload = {
        "image_url": gorsel_url,
        "caption": caption,
        "access_token": token,
    }

    creation_id = None
    son_hata = ""
    yedek_denendi = False
    for deneme in range(1, MEDYA_AZAMI_DENEME + 1):
        try:
            resp = requests.post(url, data=payload, timeout=30)
            if resp.status_code == 200:
                creation_id = resp.json().get("id")
                break

            son_hata = _cevap_hata_ozeti(resp)
            subcode = _alt_kod(resp)
            if subcode == 2207052 and not yedek_denendi:
                yedek_denendi = True
                yeni_url = _cdn_yedek_dene(payload["image_url"])
                if yeni_url:
                    payload["image_url"] = yeni_url
                    continue
            if subcode in GECICI_ALT_KODLAR:
                log.warning(
                    "Instagram medya indirme gecikmesi (subcode %s, %s sn bekleniyor, deneme %d/%d): %s",
                    subcode, MEDYA_BEKLEME_SANIYE, deneme, MEDYA_AZAMI_DENEME, payload["image_url"],
                )
                time.sleep(MEDYA_BEKLEME_SANIYE)
                continue

            if resp.status_code in GECICI_HATALAR:
                time.sleep(3 * deneme)
                continue

            log.error("Instagram tekil konteyner hatası [%d]: %s", resp.status_code, resp.text)
            break
        except Exception as e:
            son_hata = f"{type(e).__name__}: {e}"
            log.warning("Instagram tekil konteyner ağ istisnası (deneme %d/%d): %s", deneme, MEDYA_AZAMI_DENEME, e)
            time.sleep(3 * deneme)

    if not creation_id:
        if son_hata:
            _hata_notu_kaydet(son_hata)
        return None

    # 2. İşlenmesini bekle
    if not _konteyner_durumu_bekle(creation_id, token):
        return None

    # 3. Yayınla
    return _yayina_al(creation_id, hesap_id, token)


def carousel_yayinla(gorsel_urlleri: List[str], caption: str) -> Optional[str]:
    """Birden fazla slaytı kaydırmalı (Carousel) post olarak paylaşır (4:5 format güvencesiyle)."""
    _hata_notu_temizle()
    hesap_id, token = _hesap_bilgileri()
    if not hesap_id or not token:
        log.warning("Instagram hesap bilgileri eksik.")
        _hata_notu_kaydet("Instagram hesap ID veya erişim jetonu eksik")
        return None

    # 4:5 format güvencesi
    gorsel_urlleri = gorselleri_4_5_yap(gorsel_urlleri or [])
    if not gorsel_urlleri:
        _hata_notu_kaydet("Carousel için geçerli görsel URL'si bulunamadı")
        return None

    if len(gorsel_urlleri) < 2:
        return tekil_gorsel_yayinla(gorsel_urlleri[0], caption)

    # 1. Her görsel için alt öğe oluştur (is_carousel_item=true, geçici medya gecikmesi + 2207052 CDN yedeği korumalı)
    cocuk_idler = []
    son_hata = ""
    for g_url in gorsel_urlleri[:10]:  # Instagram Carousel azami 10
        payload = {
            "image_url": g_url,
            "is_carousel_item": "true",
            "access_token": token,
        }
        child_id = None
        yedek_denendi = False
        for deneme in range(1, MEDYA_AZAMI_DENEME + 1):
            try:
                resp = requests.post(f"{GRAPH_TABAN}/{hesap_id}/media", data=payload, timeout=25)
                if resp.status_code == 200:
                    child_id = resp.json().get("id")
                    break

                son_hata = _cevap_hata_ozeti(resp)
                subcode = _alt_kod(resp)
                if subcode == 2207052 and not yedek_denendi:
                    yedek_denendi = True
                    yeni_url = _cdn_yedek_dene(payload["image_url"])
                    if yeni_url:
                        payload["image_url"] = yeni_url
                        continue
                if subcode in GECICI_ALT_KODLAR:
                    log.warning(
                        "Instagram medya indirme gecikmesi (subcode %s, %s sn bekleniyor, deneme %d/%d): %s",
                        subcode, MEDYA_BEKLEME_SANIYE, deneme, MEDYA_AZAMI_DENEME, payload["image_url"],
                    )
                    time.sleep(MEDYA_BEKLEME_SANIYE)
                    continue

                if resp.status_code in GECICI_HATALAR:
                    time.sleep(3 * deneme)
                    continue

                log.error("Carousel alt öğe hatası (%s): %s", g_url, resp.text)
                break
            except Exception as e:
                son_hata = f"{type(e).__name__}: {e}"
                log.warning("Carousel alt öğe isteği hatası (%s, deneme %d/%d): %s", g_url, deneme, MEDYA_AZAMI_DENEME, e)
                time.sleep(3 * deneme)

        if child_id:
            cocuk_idler.append(child_id)
        else:
            log.error("Carousel alt öğesi üretilemedi: %s", g_url)

        time.sleep(1)

    if len(cocuk_idler) < 2:
        log.error("Carousel için yeterli alt öğe üretilemedi (%d/%d başarılı).", len(cocuk_idler), len(gorsel_urlleri))
        _hata_notu_kaydet(son_hata or f"Carousel alt öğe yetersiz ({len(cocuk_idler)}/{len(gorsel_urlleri)})")
        return None

    # 2. Ana Carousel konteyneri oluştur
    payload = {
        "media_type": "CAROUSEL",
        "children": ",".join(cocuk_idler),
        "caption": caption,
        "access_token": token,
    }

    creation_id = None
    ana_hata = ""
    for deneme in range(1, 4):
        try:
            resp = requests.post(f"{GRAPH_TABAN}/{hesap_id}/media", data=payload, timeout=30)
            if resp.status_code == 200:
                creation_id = resp.json().get("id")
                break
            ana_hata = _cevap_hata_ozeti(resp)
            log.warning("Carousel ana konteyner denemesi %d başarısız: %s", deneme, resp.text)
            time.sleep(3 * deneme)
        except Exception as e:
            ana_hata = f"{type(e).__name__}: {e}"
            log.warning("Carousel ana konteyner istek hatası (%d/3): %s", deneme, e)
            time.sleep(3 * deneme)

    if not creation_id:
        log.error("Carousel ana konteyneri oluşturulamadı.")
        _hata_notu_kaydet(ana_hata or "Carousel ana konteyneri oluşturulamadı")
        return None

    # 3. Bekle ve Yayınla
    if not _konteyner_durumu_bekle(creation_id, token):
        return None

    return _yayina_al(creation_id, hesap_id, token)


def _reels_konteyner_olustur(hesap_id: str, token: str, payload: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Reels medya konteynerini oluşturur; geçici Graph API gecikmelerinde yeniden dener."""
    url = f"{GRAPH_TABAN}/{hesap_id}/media"
    son_hata = ""
    for deneme in range(1, MEDYA_AZAMI_DENEME + 1):
        try:
            resp = requests.post(url, data=payload, timeout=35)
            if resp.status_code == 200:
                return resp.json(), ""

            son_hata = _cevap_hata_ozeti(resp)
            subcode = _alt_kod(resp)
            if subcode in GECICI_ALT_KODLAR:
                log.warning(
                    "Reels konteyner gecikmesi (subcode %s, %s sn bekleniyor)",
                    subcode, MEDYA_BEKLEME_SANIYE,
                )
                time.sleep(MEDYA_BEKLEME_SANIYE)
                continue

            if resp.status_code in GECICI_HATALAR:
                time.sleep(3 * deneme)
                continue

            log.error("Reels container oluşturma hatası: %s", resp.text)
            break
        except Exception as e:
            son_hata = f"{type(e).__name__}: {e}"
            log.warning("Reels konteyner istek hatası (deneme %d/%d): %s", deneme, MEDYA_AZAMI_DENEME, e)
            time.sleep(3 * deneme)
    return None, son_hata


def _reels_tamamla(creation_id: str, hesap_id: str, token: str) -> Optional[str]:
    """Oluşturulmuş Reels konteynerinin işlenmesini bekler ve yayına alır."""
    log.info("Reels videosu Meta sunucularında işleniyor (container: %s)...", creation_id)
    if not _konteyner_durumu_bekle(creation_id, token, max_bekleme=180):
        log.error("Reels konteyneri zamanında hazır olmadı: %s", creation_id)
        return None
    return _yayina_al(creation_id, hesap_id, token)


def reels_yayinla(
    video_url: str,
    caption: str,
    kapak_url: Optional[str] = None,
    share_to_feed: bool = True,
) -> Optional[str]:
    """
    Instagram Reels olarak video yayınlar, Instagram post id'sini döner.
    media_type="REELS", video_url ve caption ile video container oluşturulur.
    share_to_feed="true" ile ana akışta da görünür.
    """
    _hata_notu_temizle()
    hesap_id, token = _hesap_bilgileri()
    if not hesap_id or not token:
        log.warning("Instagram hesap bilgileri eksik.")
        _hata_notu_kaydet("Instagram hesap ID veya erişim jetonu eksik")
        return None

    payload = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption,
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": token,
    }
    if kapak_url:
        payload["cover_url"] = kapak_url

    veri, son_hata = _reels_konteyner_olustur(hesap_id, token, payload)
    creation_id = (veri or {}).get("id")
    if creation_id:
        yayin_id = _reels_tamamla(creation_id, hesap_id, token)
        if yayin_id or not kapak_url or "zaman aşımı" in son_hata_nedeni():
            return yayin_id
        log.warning("Reels kapak görseliyle işlenemedi (%s), kapaksız yeniden deneniyor...", son_hata_nedeni())
    elif not kapak_url:
        if son_hata:
            _hata_notu_kaydet(son_hata)
        return None
    else:
        log.warning("Reels konteyneri kapak URL ile kurulamadı (%s), kapaksız deneniyor...", son_hata)

    payload_kapaksiz = {k: v for k, v in payload.items() if k != "cover_url"}
    veri2, son_hata2 = _reels_konteyner_olustur(hesap_id, token, payload_kapaksiz)
    creation_id2 = (veri2 or {}).get("id")
    if not creation_id2:
        if son_hata2 or son_hata:
            _hata_notu_kaydet(son_hata2 or son_hata)
        return None
    return _reels_tamamla(creation_id2, hesap_id, token)


def _resumable_reels_dene(
    hesap_id: str,
    token: str,
    dosya_yolu: Path,
    dosya_boyutu: int,
    payload: Dict[str, Any],
) -> Optional[str]:
    """Resumable Reels konteyneri açar, MP4 byte'larını rupload'a yollar ve yayına alır."""
    veri, son_hata = _reels_konteyner_olustur(hesap_id, token, payload)
    creation_id = (veri or {}).get("id")
    if not creation_id:
        _hata_notu_kaydet(son_hata or "Resumable Reels konteyneri oluşturulamadı")
        return None

    upload_uri = str((veri or {}).get("uri") or f"https://rupload.facebook.com/ig-api-upload/v21.0/{creation_id}")
    basliklar = {
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(dosya_boyutu),
        "Content-Type": "application/octet-stream",
    }

    yuklendi = False
    yukleme_hatasi = ""
    for deneme in range(1, 3):
        try:
            with open(dosya_yolu, "rb") as vf:
                resp = requests.post(upload_uri, headers=basliklar, data=vf, timeout=180)
            if resp.status_code in (200, 201):
                try:
                    yanit = resp.json() if resp.content else {}
                except Exception:
                    yanit = {}
                if yanit.get("success", True):
                    yuklendi = True
                    break
                yukleme_hatasi = f"rupload reddi: {resp.text[:160]}"
            else:
                yukleme_hatasi = _cevap_hata_ozeti(resp)
            if resp.status_code in GECICI_HATALAR and deneme == 1:
                time.sleep(3)
                continue
            break
        except Exception as e:
            yukleme_hatasi = f"{type(e).__name__}: {e}"
            if deneme == 1:
                time.sleep(3)

    if not yuklendi:
        log.warning("Resumable Reels ikili yüklemesi başarısız (%s): %s", creation_id, yukleme_hatasi)
        _hata_notu_kaydet(yukleme_hatasi or "Resumable Reels yüklemesi başarısız")
        return None

    log.info("Resumable Reels dosyası Meta'ya yüklendi (%s, %.1f KB).", creation_id, dosya_boyutu / 1024)
    return _reels_tamamla(creation_id, hesap_id, token)


def reels_dosyadan_yayinla(
    video_yolu: Path | str,
    caption: str,
    kapak_url: Optional[str] = None,
    share_to_feed: bool = True,
) -> Optional[str]:
    """Yerel MP4 dosyasını Meta Resumable Upload (`rupload.facebook.com`) ile harici CDN olmadan Reels yayınlar."""
    _hata_notu_temizle()
    hesap_id, token = _hesap_bilgileri()
    if not hesap_id or not token:
        log.warning("Instagram hesap bilgileri eksik.")
        _hata_notu_kaydet("Instagram hesap ID veya erişim jetonu eksik")
        return None

    p = Path(video_yolu)
    if not p.exists() or p.stat().st_size == 0:
        _hata_notu_kaydet(f"Reels video dosyası bulunamadı: {p}")
        return None

    dosya_boyutu = p.stat().st_size
    payload: Dict[str, Any] = {
        "media_type": "REELS",
        "upload_type": "resumable",
        "caption": caption,
        "share_to_feed": "true" if share_to_feed else "false",
        "access_token": token,
    }
    if kapak_url:
        payload["cover_url"] = kapak_url

    yayin_id = _resumable_reels_dene(hesap_id, token, p, dosya_boyutu, payload)
    if not yayin_id and kapak_url and "zaman aşımı" not in son_hata_nedeni():
        log.warning("Resumable Reels kapak görseliyle başarısız (%s), kapaksız yeniden deneniyor...", son_hata_nedeni())
        payload_kapaksiz = {k: v for k, v in payload.items() if k != "cover_url"}
        yayin_id = _resumable_reels_dene(hesap_id, token, p, dosya_boyutu, payload_kapaksiz)
    return yayin_id


def story_yayinla(gorsel_url: str) -> Optional[str]:
    """
    Instagram Story olarak 9:16 dikey görsel yayınlar.
    Instagram Graph API media_type="STORIES" kullanır.
    """
    _hata_notu_temizle()
    hesap_id, token = _hesap_bilgileri()
    if not hesap_id or not token:
        log.warning("Instagram hesap bilgileri eksik.")
        _hata_notu_kaydet("Instagram hesap ID veya erişim jetonu eksik")
        return None

    url = f"{GRAPH_TABAN}/{hesap_id}/media"
    payload = {
        "image_url": gorsel_url,
        "media_type": "STORIES",
        "access_token": token,
    }

    creation_id = None
    son_hata = ""
    yedek_denendi = False
    for deneme in range(1, MEDYA_AZAMI_DENEME + 1):
        try:
            resp = requests.post(url, data=payload, timeout=30)
            if resp.status_code == 200:
                creation_id = resp.json().get("id")
                break

            son_hata = _cevap_hata_ozeti(resp)
            subcode = _alt_kod(resp)
            if subcode == 2207052 and not yedek_denendi:
                yedek_denendi = True
                yeni_url = _cdn_yedek_dene(payload["image_url"])
                if yeni_url:
                    payload["image_url"] = yeni_url
                    continue
            if subcode in GECICI_ALT_KODLAR:
                log.warning(
                    "Instagram Story indirme gecikmesi (subcode %s, %s sn bekleniyor): %s",
                    subcode, MEDYA_BEKLEME_SANIYE, payload["image_url"],
                )
                time.sleep(MEDYA_BEKLEME_SANIYE)
                continue

            if resp.status_code in GECICI_HATALAR:
                time.sleep(3 * deneme)
                continue

            log.error("Instagram story konteyner hatası [%d]: %s", resp.status_code, resp.text)
            break
        except Exception as e:
            son_hata = f"{type(e).__name__}: {e}"
            log.warning("Instagram story konteyner hatası (deneme %d/%d): %s", deneme, MEDYA_AZAMI_DENEME, e)
            time.sleep(3 * deneme)

    if not creation_id:
        if son_hata:
            _hata_notu_kaydet(son_hata)
        return None

    if not _konteyner_durumu_bekle(creation_id, token, max_bekleme=60):
        return None

    return _yayina_al(creation_id, hesap_id, token)


def medya_metrikleri_al(medya_id: str) -> Optional[Dict[str, Any]]:
    """
    Instagram Graph API üzerinden bir medyanın (post/carousel/reels)
    erişim, kaydetme, paylaşım, beğeni ve yorum verilerini çeker.

    Ölçülemeyen değer 0 DEĞİL None döner. Önceki sürüm insights hatasını DEBUG'da
    yutup 0 yazıyordu; jetonda instagram_manage_insights izni hiç olmadığı için
    ilk günden beri her postun erişimi "0" kaydedildi ve ölçüm kördü.
    Hata nedeni sonuc["insights_hata"]'da taşınır.
    """
    hesap_id, token = _hesap_bilgileri()
    if not token or not medya_id:
        return None

    sonuc: Dict[str, Any] = {
        "likes": None,
        "comments": None,
        "reach": None,
        "saved": None,
        "shares": None,
        "impressions": None,
        "views": None,
        "media_type": "",
        "insights_hata": None,
    }

    # 1. Temel post alanları (likes, comments, media_type)
    url_temel = f"{GRAPH_TABAN}/{medya_id}"
    params_temel = {
        "fields": "id,like_count,comments_count,media_type,timestamp",
        "access_token": token,
    }

    try:
        r_temel = requests.get(url_temel, params=params_temel, timeout=12)
        if r_temel.status_code == 200:
            veri = r_temel.json()
            sonuc["likes"] = veri.get("like_count", 0)
            sonuc["comments"] = veri.get("comments_count", 0)
            sonuc["media_type"] = veri.get("media_type", "")
        else:
            log.warning("Instagram temel post verisi alınamadı [%d]: %s", r_temel.status_code, r_temel.text[:200])
    except Exception as e:
        log.warning("Instagram temel post sorgu hatası (%s): %s", medya_id, e)

    # 2. Insights metrikleri. "shares" önceden hiç istenmiyordu (hep 0 kaldı).
    #    Bir medya türü bir metriği desteklemezse API tüm isteği reddeder;
    #    o durumda daha dar küme denenir.
    url_insights = f"{GRAPH_TABAN}/{medya_id}/insights"
    try:
        r_ins = None
        # `views`: Meta'nın kullanımdan kaldırdığı `impressions` yerine koyduğu metrik. Bu sürümde (ve medya
        # türünde) desteklenmeyebilir; o durumda API 100 döner ve bir önceki, dar küme denenir.
        for metrik in ("reach,saved,shares,total_interactions,views", "reach,saved,shares,total_interactions", "reach,saved"):
            r_ins = requests.get(url_insights, params={"metric": metrik, "access_token": token}, timeout=12)
            hata = (r_ins.json().get("error") or {}) if r_ins.status_code != 200 else {}
            if r_ins.status_code == 200 or hata.get("code") != 100:
                break
        if r_ins.status_code == 200:
            data = r_ins.json().get("data", [])
            for item in data:
                m_name = item.get("name")
                m_val = None
                values = item.get("values")
                total_val = item.get("total_value")
                if isinstance(values, list) and values and isinstance(values[0], dict) and values[0].get("value") is not None:
                    m_val = values[0].get("value")
                elif isinstance(total_val, dict) and total_val.get("value") is not None:
                    m_val = total_val.get("value")
                elif item.get("value") is not None:
                    m_val = item.get("value")

                if m_val is None:
                    continue
                if m_name == "reach":
                    sonuc["reach"] = m_val
                elif m_name == "saved":
                    sonuc["saved"] = m_val
                elif m_name == "shares":
                    sonuc["shares"] = m_val
                elif m_name == "impressions":
                    sonuc["impressions"] = m_val
                elif m_name == "views":
                    sonuc["views"] = m_val
        else:
            hata = (r_ins.json().get("error") or {}) if r_ins is not None else {}
            if hata.get("code") == 10:
                sonuc["insights_hata"] = "izin_yok"
                log.warning(
                    "Instagram insights İZNİ YOK (#10): jetonda instagram_manage_insights "
                    "olmadan erişim/kayıt/paylaşım ölçülemez. Medya %s", medya_id,
                )
            else:
                sonuc["insights_hata"] = f"http_{r_ins.status_code}"
                log.warning("Instagram insights alınamadı [%d]: %s", r_ins.status_code, r_ins.text[:200])
    except Exception as e:
        sonuc["insights_hata"] = type(e).__name__
        log.warning("Instagram insights sorgu hatası (%s): %s", medya_id, e)

    return sonuc


def yayin_kotasi() -> Dict[str, int]:
    """24 saatlik post kotası. Instagram sınırı 100."""
    hesap_id, token = _hesap_bilgileri()
    if not token or not hesap_id:
        return {"kullanilan": 0, "azami": 100}
    try:
        url = f"{GRAPH_TABAN}/{hesap_id}/content_publishing_limit"
        r = requests.get(url, params={"fields": "config,quota_usage", "access_token": token}, timeout=12)
        if r.status_code == 200:
            d = r.json()
            kayit = (d.get("data") or [{}])[0]
            return {
                "kullanilan": kayit.get("quota_usage", 0),
                "azami": (kayit.get("config") or {}).get("quota_total", 100),
            }
    except Exception as e:
        log.warning("Yayın kotası sorgulanamadı: %s", e)
    return {"kullanilan": 0, "azami": 100}


def _son_yayin_zamanini_coz(zaman_str: Any) -> Optional[datetime]:
    """Instagram Graph API timestamp değerini (`+0000` / `Z` / ISO) UTC datetime'a çevirir."""
    if not zaman_str or not isinstance(zaman_str, str):
        return None
    temiz = zaman_str.strip()
    if temiz.endswith("Z"):
        temiz = temiz[:-1] + "+00:00"
    elif len(temiz) >= 5 and temiz[-5] in ("+", "-") and temiz[-4:].isdigit():
        temiz = f"{temiz[:-2]}:{temiz[-2:]}"
    try:
        dt = datetime.fromisoformat(temiz)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _kisa_manset_cikar(satir: str, azami: int = 140) -> str:
    """Uzun caption paragrafından yalnızca ilk kısa manşet cümlesini alır."""
    ilk_cumle = re.split(r"(?<=[.!?])\s+", satir, maxsplit=1)[0].strip()
    if len(ilk_cumle) <= azami:
        return ilk_cumle
    kesik = ilk_cumle[:azami].rsplit(" ", 1)[0].strip()
    return kesik if len(kesik) >= 25 else ilk_cumle[:azami].strip()


def son_yayinlanan_basliklar(adet: Any = 25, max_yas_saat: Optional[int] = 48) -> List[str]:
    """
    Instagram'da GERÇEKTEN yayınlanmış postların manşetlerini/başlıklarını döndürür.
    Veritabanı desenkronizasyonlarına karşı canlı mükerrer post engelidir.
    """
    if isinstance(adet, dict):
        gun = int(((adet.get("secim") or {}).get("gecmis_konu_gun", 2)) or 2)
        max_yas_saat = gun * 24
        adet = 25
    else:
        adet = max(1, min(int(adet or 25), 50))

    hesap_id, token = _hesap_bilgileri()
    if not token or not hesap_id:
        return []
    try:
        url = f"{GRAPH_TABAN}/{hesap_id}/media"
        r = requests.get(url, params={"fields": "caption,timestamp", "limit": adet, "access_token": token}, timeout=15)
        if r.status_code != 200:
            log.warning("Instagram geçmişi okunamadı (HTTP %s): %s", r.status_code, r.text[:200])
            return []
        cevap = r.json()
    except Exception as e:
        log.warning("Instagram geçmişi okunamadı (%s); mükerrer denetimi yalnızca veritabanına bakacak", e)
        return []

    simdi = datetime.now(timezone.utc)
    basliklar: List[str] = []
    for post in cevap.get("data", []):
        if max_yas_saat is not None:
            dt = _son_yayin_zamanini_coz(post.get("timestamp"))
            if dt is not None and (simdi - dt).total_seconds() > max_yas_saat * 3600:
                continue
        post_basliklari: List[str] = []
        for satir in (post.get("caption") or "").splitlines():
            satir = satir.strip()
            if not satir:
                continue
            # "1. Manşet" / "10. Manşet" -> carousel turunun manşetleri
            eslesme = re.match(r"^\d{1,2}[\.\)]\s+(.{15,})$", satir)
            if eslesme:
                post_basliklari.append(eslesme.group(1).strip())
                continue
            if post_basliklari:
                continue
            sade = satir.lstrip("🔴🚨⚡️📌🏛️🏠📍 ").strip()
            if len(sade) > 25 and not sade.startswith("#") and sade.upper() != sade:
                post_basliklari.append(_kisa_manset_cikar(sade))
                break
        basliklar += post_basliklari
    return basliklar


def post_baglantisi(post_id: str) -> str:
    """Yayınlanan postun permalink'i — Telegram'da göstermek için."""
    hesap_id, token = _hesap_bilgileri()
    if not token or not post_id:
        return ""
    try:
        url = f"{GRAPH_TABAN}/{post_id}"
        r = requests.get(url, params={"fields": "permalink", "access_token": token}, timeout=10)
        if r.status_code == 200:
            return r.json().get("permalink", "")
    except Exception as e:
        log.warning("permalink alınamadı: %s", e)
    return ""


def story_sil(story_id: str) -> bool:
    """Yayınlanmış Instagram Story'sini siler."""
    hesap_id, token = _hesap_bilgileri()
    if not token or not story_id:
        return False
    try:
        url = f"{GRAPH_TABAN}/{story_id}"
        r = requests.delete(url, params={"access_token": token}, timeout=10)
        if r.status_code == 200 and r.json().get("success"):
            log.info("Instagram story silindi: %s", story_id)
            return True
    except Exception as e:
        log.warning("Instagram story silinemedi (%s): %s", story_id, e)
    return False



