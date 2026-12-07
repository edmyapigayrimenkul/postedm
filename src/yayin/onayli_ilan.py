"""EDM panelinde onaylanan görseli ve metni değiştirmeden gönderir."""

from __future__ import annotations

import json
from typing import Callable

import requests

from .. import config, facebook, instagram, threads


class KanalHazirlikHatasi(RuntimeError):
    """Yayımlayan istek henüz yapılmadı."""

    def __init__(self, mesaj: str, kod: str = "medya") -> None:
        super().__init__(mesaj)
        self.kod = kod


def _yaz(adres: str, token: str, payload: dict) -> dict:
    # Yayınlayan POST bir kere yapılır. Ağ yanıtı kayıpsa dış hesap kontrol edilir.
    cevap = requests.post(
        adres, data={**payload, "access_token": token}, timeout=(10, 35), allow_redirects=False
    )
    if cevap.status_code != 200:
        raise RuntimeError(f"Platform HTTP {cevap.status_code} döndürdü.")
    return cevap.json()


def _kimlik(cevap: dict) -> str:
    kimlik = cevap.get("id")
    if not kimlik:
        raise RuntimeError("Platform medya kimliği döndürmedi.")
    return str(kimlik)


def gonder(kanal: str, gorsel: str | list[str], metin: str) -> str:
    yayin_istendi = False

    def yayimla(adres: str, token: str, payload: dict) -> dict:
        nonlocal yayin_istendi
        yayin_istendi = True
        return _yaz(adres, token, payload)

    try:
        return _hazirla_ve_gonder(kanal, gorsel, metin, yayimla)
    except Exception as hata:
        if yayin_istendi or isinstance(hata, KanalHazirlikHatasi):
            raise
        raise KanalHazirlikHatasi(str(hata)) from hata


def _hazirla_ve_gonder(
    kanal: str, gorsel: str | list[str], metin: str,
    yayimla: Callable[[str, str, dict], dict],
) -> str:
    adresler = [gorsel] if isinstance(gorsel, str) else gorsel
    if not adresler:
        raise ValueError("Yayın için en az bir dosya gerekiyor.")
    ilk = adresler[0]
    album = len(adresler) > 1
    if kanal in {"ig", "ig_story", "ig_reels"}:
        hesap, token = instagram._hesap_bilgileri()
        if not (hesap and token):
            raise KanalHazirlikHatasi("Instagram hesap ayarı eksik.", "hesap")
        taban = f"{instagram.GRAPH_TABAN}/{hesap}"
        payload = {"image_url": ilk}
        if kanal == "ig_story":
            payload["media_type"] = "STORIES"
        elif kanal == "ig_reels":
            payload = {"video_url": ilk, "media_type": "REELS", "caption": metin, "share_to_feed": "true"}
        elif album:
            cocuklar = [
                _kimlik(_yaz(f"{taban}/media", token, {"image_url": adres, "is_carousel_item": "true"}))
                for adres in adresler
            ]
            payload = {"media_type": "CAROUSEL", "children": ",".join(cocuklar), "caption": metin}
        else:
            payload["caption"] = metin
        taslak = _yaz(f"{taban}/media", token, payload).get("id")
        if not taslak or not instagram._konteyner_durumu_bekle(taslak, token, max_bekleme=180 if kanal=="ig_reels" else 60):
            raise RuntimeError("Instagram medyayı yayına hazırlayamadı.")
        sonuc = yayimla(f"{taban}/media_publish", token, {"creation_id": taslak}).get("id")
    elif kanal == "threads":
        hesap, token = threads._hesap_bilgileri()
        if not (hesap and token):
            raise KanalHazirlikHatasi("Threads hesap ayarı eksik.", "hesap")
        taban = f"{threads.THREADS_TABAN}/{hesap}"
        payload = {"media_type": "IMAGE", "image_url": ilk, "text": metin}
        if album:
            cocuklar = []
            for adres in adresler:
                cocuk = threads._konteyner_olustur(f"{taban}/threads",{
                    "media_type":"IMAGE","image_url":adres,"is_carousel_item":"true","access_token":token,
                })
                if not cocuk:
                    raise RuntimeError("Threads albümdeki bir görseli hazırlayamadı.")
                cocuklar.append(cocuk)
            payload = {"media_type": "CAROUSEL", "children": ",".join(cocuklar), "text": metin}
        taslak = threads._konteyner_olustur(f"{taban}/threads",{**payload,"access_token":token})
        if not taslak or not threads._konteyner_bekle(taslak, token):
            raise RuntimeError("Threads görseli yayına hazırlayamadı.")
        sonuc = yayimla(f"{taban}/threads_publish", token, {"creation_id": taslak}).get("id")
    elif kanal in {"facebook", "facebook_story"}:
        eski_token, sayfa = facebook._page_bilgileri()
        token = config.env_al("FACEBOOK_ACCESS_TOKEN") or eski_token
        if not (sayfa and token):
            raise KanalHazirlikHatasi("Facebook sayfa ayarı eksik.", "hesap")
        taban = f"{facebook.GRAPH_API_URL}/{sayfa}"
        if kanal == "facebook" and album:
            ekler = {
                f"attached_media[{i}]": json.dumps({"media_fbid":_kimlik(_yaz(f"{taban}/photos",token,{"url":adres,"published":"false"}))})
                for i,adres in enumerate(adresler)
            }
            sonuc = yayimla(f"{taban}/feed",token,{"message":metin,**ekler}).get("id")
        elif kanal == "facebook":
            foto = yayimla(f"{taban}/photos", token, {"url": ilk, "caption": metin})
            sonuc = foto.get("post_id") or foto.get("id")
        else:
            taslak = _yaz(f"{taban}/photos", token, {"url": ilk, "published": "false"}).get("id")
            if not taslak:
                raise RuntimeError("Facebook hikâye görselini hazırlayamadı.")
            sonuc = yayimla(f"{taban}/photo_stories", token, {"photo_id": taslak}).get("post_id")
    else:
        raise ValueError("Onaylı paketin kanal seçimi geçersiz.")
    if not sonuc:
        raise RuntimeError("Platform yayın kimliği döndürmedi.")
    return str(sonuc)
