#!/usr/bin/env python3
"""EDM onaylı yayın ve deneme kuyruklarını işler."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlsplit
from typing import Any, Dict, Optional

import requests
from PIL import Image

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)
OIDC_HEDEF_KITLE = "edm-postedm-site"
_OIDC_JETONU: Optional[str] = None
_OIDC_YENILEME = 0.0


def _kimlik_basliklari() -> Dict[str, str]:
    """Yerelde ortak anahtarı, GitHub Actions'ta kısa ömürlü OIDC jetonunu kullanır."""
    ortak_anahtar = os.environ.get("EDM_SITE_API_ANAHTARI", "").strip()
    if ortak_anahtar:
        return {"X-Postedm-Anahtari": ortak_anahtar}

    global _OIDC_JETONU, _OIDC_YENILEME
    if not _OIDC_JETONU or monotonic() >= _OIDC_YENILEME:
        oidc_adresi = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL", "").strip()
        oidc_istek_jetonu = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN", "").strip()
        if not oidc_adresi or not oidc_istek_jetonu:
            raise RuntimeError("EDM_SITE_API_ANAHTARI veya GitHub Actions OIDC kimliği tanımlı değil.")
        cevap = requests.get(
            oidc_adresi,
            headers={"Authorization": f"Bearer {oidc_istek_jetonu}"},
            params={"audience": OIDC_HEDEF_KITLE},
            timeout=30,
        )
        cevap.raise_for_status()
        _OIDC_JETONU = str(cevap.json().get("value") or "").strip()
        if not _OIDC_JETONU:
            raise RuntimeError("GitHub Actions OIDC yanıtında jeton yok.")
        _OIDC_YENILEME = monotonic() + 180
    return {"Authorization": f"Bearer {_OIDC_JETONU}"}


def _ayarlar() -> tuple[str, Dict[str, str]]:
    adres = os.environ.get(
        "EDM_SITE_KUYRUK_URL",
        "https://edmyapigayrimenkul.com/api/postedm/kuyruk",
    ).strip()
    return adres, _kimlik_basliklari()


BICIMLER = {
    "gonderi": ((1080, 1350), {"ig", "facebook", "threads"}),
    "carousel": ((1080, 1350), {"ig", "facebook", "threads"}),
    "hikaye": ((1080, 1920), {"ig_story", "facebook_story"}),
    "reels-video": ((720, 1280), {"ig_reels"}),
}
EN_COK_BAYT = 5 * 1024 * 1024
EN_COK_PAKET_BAYTI = 18 * 1024 * 1024


def siradaki_isi_al(mod: str = "deneme") -> Optional[Dict[str, Any]]:
    adres, basliklar = _ayarlar()
    cevap = requests.get(adres, params={"mod": mod}, headers=basliklar, timeout=30, allow_redirects=False)
    if cevap.status_code == 204:
        return None
    cevap.raise_for_status()
    try:
        veri = cevap.json()
    except ValueError as hata:
        raise RuntimeError("Kuyruk ucu JSON olmayan bir yanıt döndürdü.") from hata
    if cevap.status_code != 200 or not isinstance(veri, dict) or veri.get("surum") != 2 or veri.get("mod") != mod:
        raise RuntimeError("Kuyruk sözleşmesi veya yayın modu uyuşmuyor.")
    return veri


def sonucu_yaz(is_kaydi: dict, durum: str, sonuc: str = "", hata: str = "") -> None:
    adres, basliklar = _ayarlar()
    govde = {"kuyrukId": is_kaydi["kuyrukId"], "islemJetonu": is_kaydi["islemJetonu"],
             "durum": durum, "sonuc": sonuc, "hata": hata}
    for deneme in range(3):
        try:
            cevap = requests.post(adres, headers=basliklar, json=govde, timeout=25, allow_redirects=False)
        except requests.exceptions.RequestException:
            if deneme == 2:
                raise
            continue
        if cevap.status_code == 200:
            return
        if cevap.status_code < 500 or deneme == 2:
            raise RuntimeError(f"Site yayın sonucunu kabul etmedi (HTTP {cevap.status_code}).")


def _mp4_dogrula(icerik: bytearray) -> None:
    import imageio_ffmpeg

    with TemporaryDirectory(prefix="edm-reels-") as klasor:
        yol = Path(klasor) / "reels.mp4"
        yol.write_bytes(icerik)
        kontrol = subprocess.run(
            [imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-nostdin", "-i", str(yol),
             "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"],
            capture_output=True, text=True, timeout=25,
        )
    video = re.search(r"Stream #0:[^:]+: Video: h264[^\n]*\b720x1280\b",kontrol.stderr)
    sure = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)",kontrol.stderr)
    saniye = int(sure[1])*3600+int(sure[2])*60+float(sure[3]) if sure else 0
    if kontrol.returncode or not video or not (2.95 <= saniye <= 60.10):
        raise ValueError("Onaylı MP4 oynatılamadı veya Reels ölçülerine uymuyor.")


def gorseli_dogrula(is_kaydi: dict, mod: str) -> int:
    adres, basliklar = _ayarlar()
    gorsel = urlsplit(is_kaydi["gorselAdresi"])
    kuyruk = urlsplit(adres)
    if (gorsel.scheme, gorsel.netloc, gorsel.path) != (kuyruk.scheme, kuyruk.netloc, kuyruk.path):
        raise ValueError("Görsel adresi EDM kuyruğuna ait değil.")
    bicim = is_kaydi["bicim"]
    tur = "video/mp4" if bicim == "reels-video" else "image/jpeg"
    sinir = EN_COK_PAKET_BAYTI if bicim == "reels-video" else EN_COK_BAYT
    if is_kaydi.get("tur",tur)!=tur:
        raise ValueError("Dosya türü seçilen yayın biçimine uymuyor.")
    with requests.get(gorsel.geturl(), headers=basliklar if mod == "deneme" else {}, stream=True,
                      timeout=(10, 25), allow_redirects=False) as cevap:
        if cevap.status_code != 200 or cevap.headers.get("Content-Type", "").split(";")[0] != tur:
            raise ValueError("Onaylı dosya yayın deposundan okunamadı.")
        icerik = bytearray()
        for parca in cevap.iter_content(64 * 1024):
            if len(icerik) + len(parca) > sinir:
                raise ValueError("Onaylı dosya boyut sınırını aşıyor.")
            icerik.extend(parca)
    if hashlib.sha256(icerik).hexdigest() != is_kaydi["gorselOzeti"]:
        raise ValueError("Depodaki görsel onaylanan görselle uyuşmuyor.")
    if bicim=="reels-video":
        _mp4_dogrula(icerik)
    else:
        with Image.open(io.BytesIO(icerik)) as gorsel_dosyasi:
            if gorsel_dosyasi.format != "JPEG" or gorsel_dosyasi.size != BICIMLER[bicim][0]:
                raise ValueError("JPEG boyutları seçili biçime uymuyor.")
            gorsel_dosyasi.load()
    return len(icerik)


def isi_isle(is_kaydi: dict, mod: str) -> bool:
    try:
        kanallar = is_kaydi["platformlar"]
        metin = is_kaydi["metin"]
        bicim = is_kaydi["bicim"]
        if (not isinstance(kanallar, list) or not kanallar or len(kanallar) != len(set(kanallar))
                or not set(kanallar) <= BICIMLER[bicim][1] or not isinstance(metin, str)
                or (bicim == "hikaye" and metin) or (bicim != "hikaye" and not metin.strip())
                or len(metin) > (500 if "threads" in kanallar else 2200)):
            raise ValueError("Onaylı paketin biçimi, metni veya kanal seçimi geçersiz.")
        dosyalar = is_kaydi.get("dosyalar", [is_kaydi])
        if not isinstance(dosyalar,list) or not (2 <= len(dosyalar) <= 10 if bicim=="carousel" else len(dosyalar)==1):
            raise ValueError("Onaylı dosya sayısı seçilen biçime uymuyor.")
        toplam = 0
        for dosya in dosyalar:
            toplam += gorseli_dogrula({**dosya, "bicim":bicim}, mod)
            if toplam>EN_COK_PAKET_BAYTI:
                raise ValueError("Onaylı yayın paketi 18 MB sınırını aşıyor.")
        adresler = [dosya["gorselAdresi"] for dosya in dosyalar]
    except ValueError as hata:
        sonucu_yaz(is_kaydi, "hata", hata=str(hata))
        return False
    except Exception:
        sonucu_yaz(is_kaydi, "hata", hata="Onaylı yayın paketi okunamadı.")
        return False
    if mod == "deneme":
        sonucu_yaz(is_kaydi, "kuru", sonuc=json.dumps({"bicim": bicim, "hedefler": kanallar,
            "gorselOzeti": is_kaydi["gorselOzeti"], "dosyaSayisi":len(adresler),
            "karakter": len(metin), "disPlatformCagrisi": False}))
        return True

    from src.yayin.onayli_ilan import KanalHazirlikHatasi, gonder

    sonuclar = []
    for kanal in kanallar:
        try:
            kimlik = gonder(kanal, adresler if bicim=="carousel" else adresler[0], metin)
            sonuclar.append({"kanal": kanal, "kimlik": kimlik})
        except KanalHazirlikHatasi as hata:
            sonuclar.append({"kanal": kanal, "hata": hata.kod, "yenidenDenenebilir": True})
            log.warning("Yayın hazırlığı tamamlanamadı (iş %s, kanal %s, neden %s).", is_kaydi["kuyrukId"], kanal, hata.kod)
        except Exception as hata:
            # Ağ istisnası bir kimlik doğrulama verisi veya istek adresi içerebilir.
            sonuclar.append({"kanal": kanal, "hata": type(hata).__name__})
            log.warning("Yayın sonucu belirsiz (iş %s, kanal %s, hata %s).", is_kaydi["kuyrukId"], kanal, type(hata).__name__)
    hepsi = all("kimlik" in kanal for kanal in sonuclar)
    sonucu_yaz(is_kaydi, "yayinlandi" if hepsi else "hata", json.dumps(sonuclar, ensure_ascii=False),
               "" if hepsi else "Başarısız veya sonucu belirsiz kanallar var.")
    return hepsi


def main(kuru_calisma: bool = False) -> int:
    mod = "deneme" if kuru_calisma else "onayli"
    adres, basliklar = _ayarlar()
    # HEAD eski Astro sürümünde GET'e düşebilir ve eski kuyruktan iş alabilir.
    hazirlik = requests.options(adres, headers=basliklar, timeout=25, allow_redirects=False)
    if hazirlik.status_code != 204 or hazirlik.headers.get("X-EDM-Yayin-Sozlesmesi") != "2":
        raise RuntimeError(f"EDM yayın kuyruğu doğrulanamadı (HTTP {hazirlik.status_code}).")
    baslangic = monotonic()
    hatali = False
    for _ in range(12):
        if monotonic() - baslangic > 12 * 60:
            break
        is_kaydi = siradaki_isi_al(mod)
        if is_kaydi is None:
            break
        hatali = not isi_isle(is_kaydi, mod) or hatali
    return int(hatali)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="EDM yayın kuyruğunu işler.")
    grup = parser.add_mutually_exclusive_group(required=True)
    grup.add_argument("--kuru-calisma", action="store_true", help="Yalnız deneme kuyruğunu doğrular.")
    grup.add_argument("--onayli-yayin", action="store_true", help="Yalnız panelde açıkça onaylanmış paketleri gönderir.")
    args = parser.parse_args()
    try:
        raise SystemExit(main(kuru_calisma=args.kuru_calisma))
    except Exception as hata:
        log.error("Site kuyruğu işlenemedi (%s).", type(hata).__name__)
        if isinstance(hata, RuntimeError):
            log.error("%s", hata)
        raise SystemExit(1)
