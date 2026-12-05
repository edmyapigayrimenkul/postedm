"""EDM panelinde onaylanan görseli ve metni değiştirmeden gönderir."""

from __future__ import annotations

import requests

from .. import config, facebook, instagram, threads


def _yaz(adres: str, token: str, payload: dict) -> dict:
    # Yayınlayan POST bir kere yapılır. Ağ yanıtı kayıpsa dış hesap kontrol edilir.
    cevap = requests.post(
        adres, data={**payload, "access_token": token}, timeout=(10, 35), allow_redirects=False
    )
    if cevap.status_code != 200:
        raise RuntimeError(f"Platform HTTP {cevap.status_code} döndürdü.")
    return cevap.json()


def gonder(kanal: str, gorsel: str, metin: str) -> str:
    if kanal in {"ig", "ig_story"}:
        hesap, token = instagram._hesap_bilgileri()
        if not (hesap and token):
            raise RuntimeError("Instagram hesap ayarı eksik.")
        taban = f"{instagram.GRAPH_TABAN}/{hesap}"
        payload = {"image_url": gorsel}
        if kanal == "ig_story":
            payload["media_type"] = "STORIES"
        else:
            payload["caption"] = metin
        taslak = _yaz(f"{taban}/media", token, payload).get("id")
        if not taslak or not instagram._konteyner_durumu_bekle(taslak, token):
            raise RuntimeError("Instagram görseli yayına hazırlayamadı.")
        sonuc = _yaz(f"{taban}/media_publish", token, {"creation_id": taslak}).get("id")
    elif kanal == "threads":
        hesap, token = threads._hesap_bilgileri()
        if not (hesap and token):
            raise RuntimeError("Threads hesap ayarı eksik.")
        taban = f"{threads.THREADS_TABAN}/{hesap}"
        taslak = threads._konteyner_olustur(
            f"{taban}/threads", {"media_type": "IMAGE", "image_url": gorsel, "text": metin, "access_token": token}
        )
        if not taslak or not threads._konteyner_bekle(taslak, token):
            raise RuntimeError("Threads görseli yayına hazırlayamadı.")
        sonuc = _yaz(f"{taban}/threads_publish", token, {"creation_id": taslak}).get("id")
    elif kanal in {"facebook", "facebook_story"}:
        eski_token, sayfa = facebook._page_bilgileri()
        token = config.env_al("FACEBOOK_ACCESS_TOKEN") or eski_token
        if not (sayfa and token):
            raise RuntimeError("Facebook sayfa ayarı eksik.")
        taban = f"{facebook.GRAPH_API_URL}/{sayfa}"
        if kanal == "facebook":
            foto = _yaz(f"{taban}/photos", token, {"url": gorsel, "caption": metin})
            sonuc = foto.get("post_id") or foto.get("id")
        else:
            taslak = _yaz(f"{taban}/photos", token, {"url": gorsel, "published": "false"}).get("id")
            if not taslak:
                raise RuntimeError("Facebook hikâye görselini hazırlayamadı.")
            sonuc = _yaz(f"{taban}/photo_stories", token, {"photo_id": taslak}).get("post_id")
    else:
        raise ValueError("Onaylı paketin kanal seçimi geçersiz.")
    if not sonuc:
        raise RuntimeError("Platform yayın kimliği döndürmedi.")
    return str(sonuc)
