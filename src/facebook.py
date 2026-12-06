"""
facebook.py — Meta Graph API ile Facebook Sayfası Paylaşım Modülü
Instabot / Daily Brief mimarisinden uyarlanmıştır.

EDM Yapı & Gayrimenkul Facebook sayfasına tekli, çoklu (albüm) post
veya Facebook Story yayınlar.

ÖNEMLİ SAHA TECRÜBELERİ (instabot bulguları):
1. Facebook ikincil kanaldır; patlarsa Instagram postu yayında kalmalıdır.
2. Geçici 500/502/504 ve 429 hatalarında backoff ile 3 deneme yapılmalıdır.
3. Açıklama metinlerindeki markdown (**) işaretleri Facebook feed'inde temizlenmelidir.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from . import config, filtre

log = logging.getLogger(__name__)

GRAPH_API_URL = "https://graph.facebook.com/v21.0"
GECICI_HATALAR = {429, 500, 502, 503, 504}


def _page_bilgileri() -> tuple[str, str]:
    token = config.env_al("INSTAGRAM_ACCESS_TOKEN")
    page_id = (config.env_al("FACEBOOK_PAGE_ID") or "145361567360773").strip()
    return token, page_id


def _istek(yontem: str, yol: str, **kwargs: Any) -> Optional[Dict[str, Any]]:
    """Facebook Graph API isteğini geçici hatalara karşı tekrarlı olarak yürütür."""
    token, _ = _page_bilgileri()
    if not token:
        log.warning("Facebook erişim tokeni bulunamadı.")
        return None

    url = f"{GRAPH_API_URL}{yol}"
    params = kwargs.get("params", {})
    data = kwargs.get("data", {})
    if yontem.upper() == "GET":
        params["access_token"] = token
        kwargs["params"] = params
    else:
        data["access_token"] = token
        kwargs["data"] = data

    timeout = kwargs.pop("timeout", 30)

    for deneme in range(1, 4):
        try:
            if yontem.upper() == "GET":
                res = requests.get(url, params=params, timeout=timeout)
            elif yontem.upper() == "DELETE":
                res = requests.delete(url, params=params, timeout=timeout)
            else:
                res = requests.post(url, data=data, timeout=timeout)

            if res.status_code == 200:
                return res.json()

            if res.status_code in GECICI_HATALAR:
                log.warning("Facebook geçici HTTP %d hatası (%s), %d sn bekleniyor (deneme %d/3)", res.status_code, yol, deneme * 2, deneme)
                time.sleep(deneme * 2)
                continue

            log.error("Facebook API hatası [%d] (%s): %s", res.status_code, yol, res.text[:200])
            break
        except requests.RequestException as e:
            log.warning("Facebook ağ hatası (%s, deneme %d/3): %s", yol, deneme, e)
            time.sleep(deneme * 2)

    return None


def paylas(caption: str, gorsel_urlleri: List[str]) -> Optional[str]:
    """Facebook sayfasında tekli veya çoklu görsel (albüm) paylaşır."""
    token, page_id = _page_bilgileri()
    if not token:
        log.warning("Facebook erişim tokeni bulunamadı.")
        return None

    if not gorsel_urlleri:
        log.warning("Paylaşılacak görsel URL'si yok.")
        return None

    temiz_caption = filtre.markdown_temizle(caption)

    try:
        # Tek görsel ise doğrudan photos endpointine gönder
        if len(gorsel_urlleri) == 1:
            res = _istek(
                "POST",
                f"/{page_id}/photos",
                data={"url": gorsel_urlleri[0], "caption": temiz_caption},
            )
            if res:
                post_id = res.get("id") or res.get("post_id")
                log.info("Facebook tekil gönderisi paylaşıldı: %s", post_id)
                return post_id
            return None

        # Çoklu görsel (Albüm): Görselleri taslak yükleyip feed'e bağla
        photo_ids = []
        for g_url in gorsel_urlleri:
            u_res = _istek(
                "POST",
                f"/{page_id}/photos",
                data={"url": g_url, "published": "false"},
            )
            if u_res and u_res.get("id"):
                photo_ids.append(u_res["id"])
            else:
                log.warning("Facebook görsel taslak yükleme başarısız: %s", g_url)

        if not photo_ids:
            log.error("Facebook'a hiçbir görsel taslağı yüklenemedi.")
            return None

        feed_data: Dict[str, Any] = {"message": temiz_caption}
        for idx, pid in enumerate(photo_ids):
            feed_data[f"attached_media[{idx}]"] = json.dumps({"media_fbid": pid})

        res = _istek("POST", f"/{page_id}/feed", data=feed_data)
        if res and res.get("id"):
            post_id = res["id"]
            log.info("Facebook albüm gönderisi paylaşıldı: %s", post_id)
            return post_id

        log.error("Facebook feed albüm paylaşımı başarısız.")
    except Exception as e:
        log.error("Facebook paylaşım istisnası: %s", e)

    return None


def story_yayinla(gorsel_url: str) -> Optional[str]:
    """
    Facebook sayfa story'si paylaşır.
    İki aşamalıdır: Önce published=false ile yüklenir, ardından /photo_stories'e bağlanır.
    """
    token, page_id = _page_bilgileri()
    if not token:
        return None

    try:
        # 1. Aşama: Görseli yükle
        d = _istek("POST", f"/{page_id}/photos", data={"url": gorsel_url, "published": "false"})
        if not d or not d.get("id"):
            log.warning("Facebook story görseli yüklenemedi")
            return None
        foto_id = d["id"]

        # 2. Aşama: Story olarak yayınla
        d_story = _istek("POST", f"/{page_id}/photo_stories", data={"photo_id": foto_id})
        if d_story and d_story.get("post_id"):
            log.info("Facebook Story paylaşıldı: %s", d_story["post_id"])
            return d_story["post_id"]
    except Exception as e:
        log.warning("Facebook Story yayınlama hatası: %s", e)

    return None


def _reels_resumable_yayinla(yol: Path, temiz_desc: str, token: str, page_id: str) -> Optional[str]:
    """Meta Graph API /{page_id}/video_reels üç aşamalı yüklemesi (Instabot standardı)."""
    try:
        init_res = requests.post(
            f"{GRAPH_API_URL}/{page_id}/video_reels",
            data={"upload_phase": "start", "access_token": token},
            timeout=30,
        )
        if init_res.status_code != 200:
            return None
        init_veri = init_res.json() if hasattr(init_res, "json") else {}
        video_id = init_veri.get("video_id")
        upload_url = init_veri.get("upload_url")
        if not video_id or not upload_url:
            return None

        headers = {
            "Authorization": f"OAuth {token}",
            "offset": "0",
            "file_size": str(yol.stat().st_size),
            "Content-Type": "application/octet-stream",
        }
        with open(yol, "rb") as f:
            up_res = requests.post(upload_url, headers=headers, data=f, timeout=180)
        if up_res.status_code not in (200, 201):
            log.warning("Facebook Reels rupload hatası [%d]: %s", up_res.status_code, up_res.text[:160])
            return None

        finish_res = requests.post(
            f"{GRAPH_API_URL}/{page_id}/video_reels",
            data={
                "upload_phase": "finish",
                "access_token": token,
                "video_id": video_id,
                "video_state": "PUBLISHED",
                "description": temiz_desc,
            },
            timeout=30,
        )
        if finish_res.status_code == 200:
            log.info("Facebook Reels yayını başarılı (video_reels): %s", video_id)
            return str(video_id)
        log.warning("Facebook Reels finish hatası [%d]: %s", finish_res.status_code, finish_res.text[:160])
    except requests.RequestException as e:
        log.warning("Facebook Reels ağ hatası, /videos yedeğine geçiliyor: %s", e)
    except Exception as e:  # noqa: BLE001
        log.warning("Facebook Reels beklenmeyen hata, /videos yedeğine geçiliyor: %s", e)
    return None


def video_yayinla(video_yolu: Path | str, description: str = "") -> Optional[str]:
    """
    Facebook sayfasında MP4 video (Reels) yayınlar.
    Önce Meta Graph API /{page_id}/video_reels (native Reels) dener, olmazsa /{page_id}/videos yedeğine düşer.
    """
    token, page_id = _page_bilgileri()
    if not token:
        log.warning("Facebook erişim tokeni bulunamadı.")
        return None

    p = Path(video_yolu)
    if "_sesli" in p.stem or p.name.endswith("_sesli.mp4"):
        yol = p
    else:
        from . import ses
        yol = ses.sesli_video_hazirla(video_yolu, ses_seviyesi=0.20)
    if not yol.exists():
        log.warning("Facebook'a yüklenecek video dosyası bulunamadı: %s", yol)
        return None

    temiz_desc = filtre.markdown_temizle(description)
    reels_id = _reels_resumable_yayinla(yol, temiz_desc, token, page_id)
    if reels_id:
        return reels_id

    url = f"{GRAPH_API_URL}/{page_id}/videos"

    for deneme in range(1, 4):
        try:
            with open(yol, "rb") as f:
                res = requests.post(
                    url,
                    data={"access_token": token, "description": temiz_desc},
                    files={"source": f},
                    timeout=120,
                )
            if res.status_code == 200:
                vid_id = res.json().get("id")
                log.info("Facebook video/reels yayını başarılı: %s", vid_id)
                return vid_id

            if res.status_code in GECICI_HATALAR:
                time.sleep(deneme * 5)
                continue

            log.error("Facebook video yükleme hatası [%d]: %s", res.status_code, res.text[:200])
            break
        except requests.RequestException as e:
            log.warning("Facebook video ağ hatası (deneme %d): %s", deneme, e)
            time.sleep(deneme * 5)

    return None


def post_baglantisi(post_id: str) -> str:
    """Facebook post bağlantısı — Telegram sonucunda göstermek için."""
    if not post_id:
        return ""
    return f"https://www.facebook.com/{post_id}"


def reels_baglantisi(video_id: str) -> str:
    """Facebook Reel doğrudan bağlantısı — Telegram sonucunda göstermek için."""
    if not video_id:
        return ""
    return f"https://www.facebook.com/reel/{video_id}"


def postu_sil(post_id: str) -> bool:
    """Yayınlanmış Facebook gönderisini veya videosunu siler (Instabot standardı)."""
    if not post_id:
        return False
    try:
        res = _istek("DELETE", f"/{post_id}")
        if res and (res.get("success") or res.get("id")):
            log.info("Facebook postu silindi: %s", post_id)
            return True
        log.warning("Facebook postu silinemedi: %s (yanıt: %s)", post_id, res)
        return False
    except Exception as e:
        log.warning("Facebook postu silinirken hata (%s): %s", post_id, e)
        return False
