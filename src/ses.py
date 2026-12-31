"""
ses.py — EDM Emlak Fon Müzikleri & Video Arkaplan Sesi Miksleme Modülü

YouTube Shorts ve Facebook Reels videolarına kurumsal, sakin gayrimenkul fon
müziği ve ElevenLabs seslendirmesi miksler.

Not (2026-09-26): assets/audio parçalarının kaynağı ve lisansı depoda kayıtlı
değil; "telifsiz" olduğu doğrulanamadı.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import random
import re
import hashlib
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import imageio_ffmpeg
import requests

from . import config, okunus

log = logging.getLogger(__name__)

SES_DIZINI = config.yol_al("assets/audio")

# Mevcut Telifsiz Emlak Fon Müzikleri Kataloğu
FON_MUZIKLERI = {
    "emlak_klasik": "1_emlak_haber_fonu.mp3",
    "varsayilan": "1_emlak_haber_fonu.mp3",
    "prestij_ambiyans": "2_prestij_gayrimenkul_ambiyans.mp3",
    "kurumsal_lofi": "3_sakin_kurumsal_lofi.mp3",
    "modern_akustik": "4_modern_bulten_akustik.mp3",
    "kriz": "epical_drums_05.mp3",
    "son_dakika_klasik": "breaking_news_1.mp3",
    "basari": "driving_ambition.mp3",
    "spor": "i_wont_surrender.mp3",
    "teknoloji": "uplifting_bass.mp3",
    "arastirma": "shark_thank.mp3",
    "piyasa": "breaking_news_5.mp3",
}

_VARSAYILAN_MUZIK_HARITASI: Dict[str, Dict[str, str]] = {
    "varsayilan": {"dosya": "haber_fon.mp3", "ad": "Haber Fon", "atif": ""},
    "son_dakika_klasik": {
        "dosya": "breaking_news_1.mp3",
        "ad": "Breaking News 1",
        "atif": "Müzik: Breaking News 1 - Sascha Ende (CC BY 4.0)",
    },
    "kriz": {"dosya": "epical_drums_05.mp3", "ad": "Epical Drums 05", "atif": ""},
    "basari": {"dosya": "driving_ambition.mp3", "ad": "Driving Ambition", "atif": ""},
    "spor": {"dosya": "i_wont_surrender.mp3", "ad": "I Won't Surrender", "atif": ""},
    "teknoloji": {"dosya": "uplifting_bass.mp3", "ad": "Uplifting Bass", "atif": ""},
    "arastirma": {"dosya": "shark_thank.mp3", "ad": "Shark Thank", "atif": ""},
    "piyasa": {
        "dosya": "breaking_news_5.mp3",
        "ad": "Breaking News 5",
        "atif": "Müzik: Breaking News 5 - Sascha Ende (CC BY 4.0)",
    },
}

_KRIZ_KELIMELERI = (
    r"kaza(?![nm])", "trafik kazası", "deprem", "afet", "yıkım", "çök", "yangın",
    "tahliye", "haciz", "mühür", "iptal", "ceza", "mağdur", "kaçak", "risk",
    "tehlike", "uyarı", "yasak", "tutukl", "gözaltı", "iflas", "saldırı", "patlama", "savaş",
)
_PIYASA_KELIMELERI = (
    "borsa", "bist", "altın", "gümüş", "dolar", "euro", "kripto", "bitcoin",
    "piyasa", "hisse", "viop", "endeks", "faiz", "tcmb", "merkez bankası",
    "enflasyon", "tüfe", "üfe", "kredi", "mortgage", "bddk", "ovp", "bütçe",
    "vergi", "harç", "rayiç", "değerleme", "mevduat", "ekonomi", "asgari ücret",
    "konut fiyat", "kira artış",
)
_ARASTIRMA_KELIMELERI = (
    "yargıtay", "danıştay", "kanun", "yönetmelik", "mevzuat", "tebliğ",
    "vaka", "sözlük", "nedir doğrusu", "emsal", "şufa", "önalım", "izale",
    "zilyetlik", "imar planı", "parsel", "tapu iptal", "dosya", "soruşturma",
    "dava", "kulis", "rapor", "skandal", "teftiş", "ihale",
)
_BASARI_KELIMELERI = (
    "rekor", "açılış", "temel at", "teslim", "hızlı tren", "demir yolu", "demiryolu",
    "metro", "marmaray", "köprü", "otoyol", "havalimanı", "liman", "lojistik",
    "sosyal konut", "toki", "yarısı bizden", "proje", "yatırım", "kaan", "kızılelma",
    "anka", "baykar", "tusaş", "aselsan", "roketsan", "hürjet", "gökbey", "togg",
    "teknofest", "uzay", "uydu", "keşif",
)
_TEKNO_KELIMELERI = (
    "otomobil", "araç", "elektrikli", "yapay zeka", "dijital", "yazılım", "çip",
    "robot", "lansman", "eids", "web tapu",
)


def _kalip_var_mi(metin: str, kaliplar: tuple[str, ...]) -> bool:
    if not metin:
        return False
    m = metin.replace("İ", "i").replace("I", "ı").lower()
    for k in kaliplar:
        desen = k if k.startswith("\\") or "(?" in k else re.escape(k)
        if re.search(rf"(?<![a-z0-9çğıöşü]){desen}", m):
            return True
    return False


def _muzik_anahtari_sec(veri: Optional[Dict[str, Any]] = None) -> str:
    """İçeriğin format/kategori/haber profiline göre Instabot 8'li müzik bankasından anahtar seçer."""
    if not isinstance(veri, dict) or not veri:
        return "varsayilan"
    tur = str(veri.get("format_turu") or veri.get("format") or veri.get("bicim") or veri.get("tur") or "").lower().strip()
    kategori = str(veri.get("kategori") or veri.get("kategori_kodu") or "").lower().strip()
    baslik = str(
        veri.get("manset") or veri.get("ig_baslik") or veri.get("orijinal_baslik")
        or veri.get("baslik_orj") or veri.get("terim") or veri.get("soru") or ""
    ).lower()
    spot = str(
        veri.get("spot") or veri.get("slayt_ozet") or veri.get("tanim_metni")
        or veri.get("tanim") or veri.get("orijinal_ozet") or veri.get("ozet_orj") or ""
    ).lower()
    metin = f"{baslik} {spot}"
    onem = int(veri.get("onem_puani") or 0)

    if tur == "ekonomi":
        return "piyasa"
    if _kalip_var_mi(metin, _KRIZ_KELIMELERI):
        return "kriz"
    if kategori == "bilim" or _kalip_var_mi(metin, _BASARI_KELIMELERI):
        return "basari"
    if kategori == "spor":
        return "spor"
    if tur in ("dosya", "kronoloji", "vaka", "sozluk", "nedir_dogrusu", "net_cevap", "b1"):
        return "arastirma"
    if kategori == "teknoloji" or _kalip_var_mi(metin, _TEKNO_KELIMELERI):
        return "teknoloji"
    if _kalip_var_mi(metin, _PIYASA_KELIMELERI) or any(x in kategori for x in ("ekonomi", "finans", "kredi", "yatirim")):
        return "piyasa"
    if _kalip_var_mi(metin, _ARASTIRMA_KELIMELERI):
        return "arastirma"
    if onem >= 9 or _kalip_var_mi(baslik, ("son dakika", "flaş", "az önce", "resmi gazete")):
        return "son_dakika_klasik"
    return "varsayilan"


def fon_muzigi_sec(veri: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """İçeriğe uygun fon müziği parçasını ve CC BY 4.0 atıf metnini döner."""
    anahtar = _muzik_anahtari_sec(veri)
    yapilandirma = _ses_ayari("muzik_haritasi", {}) or {}
    kayit = (yapilandirma.get(anahtar) if isinstance(yapilandirma, dict) else None) or _VARSAYILAN_MUZIK_HARITASI.get(anahtar) or _VARSAYILAN_MUZIK_HARITASI["varsayilan"]
    dosya_adi = str(kayit.get("dosya") or "1_emlak_haber_fonu.mp3")
    yol = Path(dosya_adi) if Path(dosya_adi).is_absolute() else config.yol_al(dosya_adi)
    if not yol.exists():
        yol = SES_DIZINI / Path(dosya_adi).name
    if not yol.exists():
        yol = ses_sec() or (SES_DIZINI / "1_emlak_haber_fonu.mp3")
    ad = str(kayit.get("ad") or anahtar)
    atif = str(kayit.get("atif") or "").strip()
    return {"anahtar": anahtar, "yol": yol, "ad": ad, "atif": atif}


def ses_listesi() -> List[Path]:
    """Mevcut ses dosyalarının listesini döner."""
    if not SES_DIZINI.exists():
        return []
    dosyalar = (
        sorted(SES_DIZINI.glob("*.mp3"))
        + sorted(SES_DIZINI.glob("*.wav"))
        + sorted(SES_DIZINI.glob("*.m4a"))
    )
    # haber_fon.mp3 ile 1_emlak_haber_fonu aynıysa tekilleştir
    gorulen = set()
    essiz = []
    for d in dosyalar:
        if d.name not in gorulen and not (d.name == "haber_fon.mp3" and any(x.name == "1_emlak_haber_fonu.mp3" for x in dosyalar)):
            essiz.append(d)
            gorulen.add(d.name)
    return essiz


def ses_sec(tercih: Optional[str] = None) -> Optional[Path]:
    """
    Belirtilen veya varsayılan fon müziğini seçer.
    Kullanıcının beğendiği 1_emlak_haber_fonu.mp3 birincil önceliklidir.
    """
    if tercih:
        p = SES_DIZINI / tercih
        if p.exists():
            return p
        if tercih in FON_MUZIKLERI:
            p = SES_DIZINI / FON_MUZIKLERI[tercih]
            if p.exists():
                return p

    # 1. Öncelik: Kullanıcının özel beğendiği klasik emlak haber fonu
    klasik = SES_DIZINI / "1_emlak_haber_fonu.mp3"
    if klasik.exists():
        return klasik
    yedek_klasik = SES_DIZINI / "haber_fon.mp3"
    if yedek_klasik.exists():
        return yedek_klasik

    # 2. Diğer seçenekler arasından seçim yap
    mevcutlar = ses_listesi()
    if mevcutlar:
        return random.choice(mevcutlar)

DEFAULT_ELEVENLABS_VOICE_ID = "KAGDtM2gzDrjWlUp2KNe"  # Ana haber spikeri — eleven_v4 doğal Türkçe spiker tonu
DEFAULT_FISH_VOICE_ID = "a6d624c6b8de45d2b89eb0da9a691872"  # Mazlum Kiper sesi (tok, vakur Türkçe haber/anlatıcı)
DEFAULT_GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
DEFAULT_GEMINI_TTS_YEDEK_MODEL = "gemini-3.8-flash-lite-tts"
DEFAULT_GEMINI_TTS_SES = "Orus"
DEFAULT_GEMINI_TTS_STIL = (
    "serious, authoritative Turkish real estate and news anchor, crisp articulation, steady broadcast cadence"
)
DEFAULT_GEMINI_TTS_HIZ = 1.10

_VARSAYILAN_GEMINI_SES_HARITASI: Dict[str, Dict[str, str]] = {
    "kriz": {
        "ses": "Orus",
        "stil": "urgent, serious Turkish breaking news anchor, heightened tension, crisp articulation, punchy emphasis",
    },
    "haber": {
        "ses": "Orus",
        "stil": "serious, authoritative Turkish news anchor, heightened clarity, crisp articulation, punchy emphasis",
    },
    "ekonomi": {
        "ses": "Orus",
        "stil": "measured, sharp, analytical Turkish financial and real estate market anchor, clear steady broadcast pace",
    },
    "mevzuat": {
        "ses": "Orus",
        "stil": "measured, authoritative Turkish property law and real estate specialist, clear steady broadcast cadence",
    },
    "rehber": {
        "ses": "Kore",
        "stil": "confident, warm, crystal-clear Turkish female real estate advisor and presenter, steady pace",
    },
    "sozluk": {
        "ses": "Kore",
        "stil": "confident, warm, crystal-clear Turkish female educator explaining real estate concepts, clear diction",
    },
    "varsayilan": {
        "ses": DEFAULT_GEMINI_TTS_SES,
        "stil": DEFAULT_GEMINI_TTS_STIL,
    },
}

SON_KULLANILAN_MOTOR: str = "Gemini TTS"


def son_kullanilan_motor() -> str:
    """Son başarılı seslendirmede kullanılan TTS motorunu döner ('Gemini TTS', 'ElevenLabs' veya 'Fish Audio')."""
    return SON_KULLANILAN_MOTOR


def _ses_ayari(anahtar: str, varsayilan: Any = None) -> Any:
    return config.ayar_al(f"seslendirme.{anahtar}", varsayilan)


def _elevenlabs_aktif_mi(elevenlabs_aktif: Optional[bool] = None) -> bool:
    """Aktif TTS motoru ElevenLabs mı? Açık parametre verilmişse onu döner."""
    if elevenlabs_aktif is not None:
        return bool(elevenlabs_aktif)
    el_flag = _ses_ayari("elevenlabs_aktif", None)
    if el_flag is not None:
        return bool(el_flag)
    motor = str(_ses_ayari("motor", "") or "").strip().lower()
    if motor == "gemini":
        return False
    return True


def gemini_ses_sec(veri: Optional[Dict[str, Any]] = None) -> tuple[str, str]:
    """İçerik türü/kategorisine göre (gemini_ses_adi, speech_metadata_style) döner."""
    tur = ""
    kategori = ""
    baslik = ""
    ozet = ""
    onem = 0
    if isinstance(veri, dict) and veri:
        tur = str(veri.get("format_turu") or veri.get("format") or veri.get("bicim") or "").strip().lower()
        kategori = str(veri.get("kategori") or veri.get("kategori_kodu") or "").strip().lower()
        baslik = str(
            veri.get("manset") or veri.get("ig_baslik") or veri.get("orijinal_baslik")
            or veri.get("terim") or veri.get("soru") or ""
        )
        ozet = str(
            veri.get("spot") or veri.get("slayt_ozet") or veri.get("tanim_metni")
            or veri.get("tanim") or veri.get("orijinal_ozet") or ""
        )
        try:
            onem = int(veri.get("onem_puani") or 0)
        except (TypeError, ValueError):
            onem = 0

    metin = f"{baslik} {ozet}"
    anahtar = "varsayilan"
    if isinstance(veri, dict) and veri:
        if _kalip_var_mi(metin, _KRIZ_KELIMELERI) or onem >= 9:
            anahtar = "kriz"
        elif tur in ("sozluk", "sozluk_uret") or ("terim" in veri and ("tanim_metni" in veri or "tanim" in veri)):
            anahtar = "sozluk"
        elif tur in ("nedir_dogrusu", "dogrusu", "yaygin_yanlis", "net_cevap", "soru", "kim_hakli", "b1", "rehber"):
            anahtar = "rehber"
        elif _kalip_var_mi(metin, _PIYASA_KELIMELERI) or any(x in kategori for x in ("ekonomi", "finans", "kredi", "yatirim")):
            anahtar = "ekonomi"
        elif tur in ("vaka", "emsal_karar") or _kalip_var_mi(metin, _ARASTIRMA_KELIMELERI) or any(x in kategori for x in ("tapu", "imar", "hukuk", "s1", "s2", "s3")):
            anahtar = "mevzuat"
        elif _haber_mi(veri):
            anahtar = "haber"

    g_cfg = _ses_ayari("gemini_tts", {}) or {}
    if not isinstance(g_cfg, dict):
        g_cfg = {}
    harita = g_cfg.get("ses_haritasi") if isinstance(g_cfg.get("ses_haritasi"), dict) else {}
    secim = harita.get(anahtar) if isinstance(harita.get(anahtar), dict) else None
    if not secim:
        secim = _VARSAYILAN_GEMINI_SES_HARITASI.get(anahtar, _VARSAYILAN_GEMINI_SES_HARITASI["varsayilan"])
    vars_ses = str(g_cfg.get("varsayilan_ses") or DEFAULT_GEMINI_TTS_SES)
    vars_stil = str(g_cfg.get("varsayilan_stil") or DEFAULT_GEMINI_TTS_STIL)
    return str(secim.get("ses") or vars_ses), str(secim.get("stil") or vars_stil)


def _wav_mp3_yap(wav_yolu: Path, mp3_yolu: Path, hiz: float = 1.0) -> bool:
    """Gemini WAV çıktısını FFmpeg ile opsiyonel atempo hızlandırarak 128k MP3'e çevirir."""
    komut = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-i", str(wav_yolu)]
    if abs(hiz - 1.0) > 0.01:
        komut += ["-filter:a", f"atempo={hiz:.2f}"]
    komut += ["-c:a", "libmp3lame", "-b:a", "128k", str(mp3_yolu)]
    try:
        r = subprocess.run(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return r.returncode == 0 and mp3_yolu.exists() and mp3_yolu.stat().st_size > 500
    except Exception as e:
        log.warning("WAV->MP3 dönüşümü başarısız: %s", e)
        return False


def _gemini_tts_anahtarlari() -> List[str]:
    """Tanımlı Gemini API anahtarlarını sırayla döner (tekrarsız)."""
    anahtarlar: List[str] = []
    for ad in ("GEMINI_API_KEY", "GEMINI_API_KEY_YEDEK", "GEMINI_API_KEY_YEDEK2"):
        val = str(config.env_al(ad) or "").strip()
        if val and val not in anahtarlar:
            anahtarlar.append(val)
    return anahtarlar


def gemini_tts_seslendir(
    metin: str,
    cikti_yolu: Optional[Path] = None,
    veri: Optional[Dict[str, Any]] = None,
    baslik: Optional[str] = None,
    ozet: Optional[str] = None,
    ses_adi: Optional[str] = None,
    stil: Optional[str] = None,
    hiz: Optional[float] = None,
) -> Optional[Path]:
    """Metni Gemini 3.8 Flash TTS (`POST /v1beta/interactions`) ile seslendirir.

    `baslik` ve `ozet` ayrı verilirse 2 `content` bloğu ve `speech_metadata.style` +
    `<short pause>` ile vurucu açılış ve dengeli devam tonu uygulanır.
    `429` veya geçici hatada yedek modele (`gemini-3.8-flash-lite-tts`) düşer;
    `401/403` hatasında hemen durur.
    """
    anahtarlar = _gemini_tts_anahtarlari()
    if not anahtarlar:
        log.info("GEMINI_API_KEY yok, Gemini TTS atlanıyor.")
        return None

    g_cfg = _ses_ayari("gemini_tts", {}) or {}
    if not isinstance(g_cfg, dict):
        g_cfg = {}

    secilen_ses, secilen_stil = gemini_ses_sec(veri)
    aktif_ses = str(ses_adi or secilen_ses or DEFAULT_GEMINI_TTS_SES)
    aktif_stil = str(stil or secilen_stil or DEFAULT_GEMINI_TTS_STIL)
    ana_model = str(g_cfg.get("model") or DEFAULT_GEMINI_TTS_MODEL)
    yedek_model = str(g_cfg.get("yedek_model") or DEFAULT_GEMINI_TTS_YEDEK_MODEL)
    modeller = list(dict.fromkeys([m for m in (ana_model, yedek_model) if m]))
    aktif_hiz = float(hiz) if hiz is not None else float(g_cfg.get("hiz") or DEFAULT_GEMINI_TTS_HIZ)

    def _hazir(s: str, es_ekle: bool = False) -> str:
        temiz_s = (s or "").strip()
        if not temiz_s:
            return ""
        if es_ekle and ": " in temiz_s:
            temiz_s = temiz_s.replace(": ", "... <short pause> ", 1)
        return temiz_s

    icerik: List[Dict[str, Any]] = []
    if baslik and ozet and baslik.strip() and ozet.strip():
        icerik.append({
            "type": "text",
            "text": _hazir(baslik, es_ekle=True),
            "annotations": [{
                "type": "speech_metadata",
                "style": f"{aktif_stil}, heightened tension, punchy opening lead",
            }],
        })
        icerik.append({
            "type": "text",
            "text": f"<short pause> {_hazir(ozet)}",
            "annotations": [{
                "type": "speech_metadata",
                "style": "measured, authoritative Turkish news and real estate anchor, clear steady broadcast cadence",
            }],
        })
    else:
        icerik.append({
            "type": "text",
            "text": _hazir(metin, es_ekle=True),
            "annotations": [{"type": "speech_metadata", "style": aktif_stil}],
        })

    if not any(p["text"] for p in icerik):
        return None

    if cikti_yolu is None:
        cikti_yolu = config.yol_al(f"data/output/ses_gemini_{os.getpid()}_{int(time.time() * 1000)}.mp3")
    hedef = Path(cikti_yolu)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    wav_gecici = hedef.with_suffix(".wav")
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    api_key = anahtarlar[0]
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}

    try:
        for model_id in modeller:
            payload = {
                "model": model_id,
                "input": [{"type": "user_input", "content": icerik}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": aktif_ses}]},
            }
            for deneme in range(1, 3):
                try:
                    log.info("🎙️ Gemini TTS (model=%s, ses=%s, deneme %d/2): %s...", model_id, aktif_ses, deneme, icerik[0]["text"][:45])
                    r = requests.post(url, headers=headers, json=payload, timeout=60)
                    if r.status_code == 200:
                        b64 = None
                        for st in (r.json() or {}).get("steps", []):
                            if st.get("type") == "model_output":
                                for c in st.get("content", []):
                                    if c.get("type") == "audio" and c.get("data"):
                                        b64 = c["data"]
                        if b64:
                            wav_gecici.write_bytes(base64.b64decode(b64))
                            ok = _wav_mp3_yap(wav_gecici, hedef, hiz=aktif_hiz)
                            wav_gecici.unlink(missing_ok=True)
                            if ok:
                                log.info(
                                    "Gemini TTS başarılı: %s (model=%s, ses=%s, hiz=%.2f, %.1f sn, %d B)",
                                    hedef.name, model_id, aktif_ses, aktif_hiz, ses_suresi_ogren(hedef), hedef.stat().st_size,
                                )
                                return hedef
                    log.warning("Gemini TTS hatası (%s deneme %d/2) [%s]: %s", model_id, deneme, r.status_code, r.text[:160])
                    if r.status_code in (401, 403):
                        return None
                    if r.status_code == 429:
                        break  # kota: hemen yedek modele düş
                except Exception as e:
                    log.warning("Gemini TTS isteği başarısız (%s deneme %d/2): %s", model_id, deneme, e)
                if deneme < 2:
                    time.sleep(1.5)
    finally:
        wav_gecici.unlink(missing_ok=True)
    return None


def _hizlandir_atempo(ses_yolu: Path, hiz: float) -> None:
    """
    ElevenLabs v4/v3 modellerinde speed parametresi bazen API tarafında yok sayıldığından,
    üretilen MP3'ü FFmpeg atempo filtresiyle tonu (pitch) bozmadan hedef hıza getirir.
    """
    if not ses_yolu.exists() or abs(hiz - 1.0) <= 0.01:
        return
    gecici = ses_yolu.with_name(f"{ses_yolu.stem}_atempo{ses_yolu.suffix}")
    try:
        r = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-y",
                "-i", str(ses_yolu),
                "-filter:a", f"atempo={hiz:.2f}",
                "-c:a", "libmp3lame", "-q:a", "2",
                str(gecici),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if r.returncode == 0 and gecici.exists() and gecici.stat().st_size > 500:
            gecici.replace(ses_yolu)
        else:
            gecici.unlink(missing_ok=True)
    except Exception as e:
        log.debug("atempo hızlandırma uygulanamadı (%s): %s", ses_yolu.name, e)
        gecici.unlink(missing_ok=True)


def ses_etiketi_sec(veri: Optional[Dict[str, Any]] = None) -> str:
    """
    ElevenLabs v4/v3 için içeriğin türüne ve konusuna göre cümle başı
    performans etiketini (Audio Tag) seçer.
    Cümle ortasında etiket değiştirilmez (ton kırılmasını önlemek için).
    """
    if not veri or not isinstance(veri, dict):
        return "[serious, news anchor]"

    tur = str(veri.get("format_turu") or veri.get("format") or veri.get("bicim") or "").lower()
    manset = str(veri.get("manset") or veri.get("terim") or veri.get("soru") or "").lower()
    metin = f"{manset} {str(veri.get('spot') or veri.get('tanim') or '')}".lower()

    # Kriz, dava, ceza, yıkım, tahliye, haciz veya riskli durumlarda vakur/ciddi spiker tonu
    kriz_kelimeleri = (
        "ceza", "haciz", "tahliye", "yıkım", "dava", "iptal", "dolandır",
        "mağdur", "kaçak", "mühür", "risk", "tehlike", "ihtar", "uyarı",
    )
    if any(k in metin for k in kriz_kelimeleri):
        return "[serious, news anchor]"

    # Sözlük, nedir doğrusu, rehber içeriklerinde güven veren, profesyonel anlatıcı
    if tur in ("sozluk", "nedir_dogrusu", "dogrusu", "net_cevap", "soru", "rehber"):
        return "[confident, professional]"

    return "[serious, news anchor]"


def fish_audio_seslendir(
    metin: str,
    cikti_yolu: Optional[Path] = None,
    hiz: Optional[float] = None,
) -> Optional[Path]:
    """Metni Fish Audio S2.1 ile seslendirir (ElevenLabs yedeği / fallback)."""
    fish_key = config.env_al("FISH_AUDIO_API_KEY")
    if not fish_key:
        return None

    fish_voice_id = (
        _ses_ayari("fish_voice_id")
        or config.env_al("FISH_AUDIO_VOICE_ID")
        or DEFAULT_FISH_VOICE_ID
    )

    if cikti_yolu is None:
        cikti_yolu = config.yol_al(f"data/output/ses_fish_{os.getpid()}_{int(time.time() * 1000)}.mp3")
    cikti_yolu = Path(cikti_yolu)
    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)

    ayarlar = dict(_ses_ayari("ayarlar", {}) or {})
    hiz_deger = hiz if hiz is not None else float(ayarlar.get("speed", 1.15) or 1.15)

    headers = {
        "Authorization": f"Bearer {fish_key}",
        "Content-Type": "application/json",
        "model": "s2.1-pro-free",
    }
    payload = {
        "text": metin,
        "reference_id": fish_voice_id,
        "format": "mp3",
        "prosody": {"speed": hiz_deger},
    }

    for deneme in range(1, 3):
        try:
            log.info("Fish Audio TTS çağrılıyor (deneme %d/2, ses_id: %s)...", deneme, fish_voice_id)
            r = requests.post("https://api.fish.audio/v1/tts", headers=headers, json=payload, timeout=45)
            if r.status_code == 200 and len(r.content) > 500:
                cikti_yolu.write_bytes(r.content)
                log.info("Fish Audio seslendirme başarılı: %s (boyut: %d bayt)", cikti_yolu.name, len(r.content))
                return cikti_yolu
            log.warning("Fish Audio TTS hatası (deneme %d/2) [%s]: %s", deneme, r.status_code, r.text[:120])
        except Exception as e:
            log.warning("Fish Audio TTS isteği başarısız (deneme %d/2): %s", deneme, e)
        if deneme < 2:
            time.sleep(2)

    return None


def ses_suresi_ogren(ses_yolu: Path | str) -> float:
    """FFmpeg ile ses dosyasının süresini (saniye cinsinden) okur."""
    p = Path(ses_yolu)
    if not p.exists() or p.stat().st_size == 0:
        return 0.0
    try:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        res = subprocess.run(
            [ffmpeg_exe, "-i", str(p)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.?\d*)", res.stderr)
        if m:
            saat, dakika, saniye = m.groups()
            return int(saat) * 3600 + int(dakika) * 60 + float(saniye)
    except Exception as e:
        log.warning("Ses süresi okunamadı (%s): %s", p, e)
    return 0.0


def metin_seslendir(
    metin: str,
    ses_id: Optional[str] = None,
    cikti_yolu: Optional[Path] = None,
    hiz: Optional[float] = None,
    ton_etiketi: Optional[str] = None,
    veri: Optional[Dict[str, Any]] = None,
    baslik: Optional[str] = None,
    ozet: Optional[str] = None,
    elevenlabs_aktif: Optional[bool] = None,
) -> Optional[Path]:
    """Metni aktif TTS motoru ile seslendirir (ses ve ayarlar config.yaml › seslendirme).

    Varsayılan (`motor: "gemini"` / `elevenlabs_aktif: false`): Gemini 3.8 Flash TTS
    (→ Flash-Lite TTS → Fish Audio son yedeği).
    `elevenlabs_aktif: true` ise ElevenLabs → Fish Audio yolu çalışır.

    Metin önce okunus.okunusa_cevir'den geçer: "Hz." hazreti, "1/5000" beş binde
    bir, "KDV" ka de ve okunur; okunus.ses_icin_kesme_kaynat ile özel isim kesme
    işaretleri birleştirilir ("Aksoy'un" -> "Aksoyun").
    """
    global SON_KULLANILAN_MOTOR
    ham_metin = (metin or "").strip()
    if not ham_metin:
        return None

    # Başta hazır [...] etiketi varsa okunuş dönüşümünden önce ayır
    bas_etiket = ton_etiketi
    m_etiket = re.match(r"^(\[[^\]]+\])\s*(.*)$", ham_metin, flags=re.DOTALL)
    if m_etiket:
        bas_etiket = bas_etiket or m_etiket.group(1).strip()
        ham_metin = m_etiket.group(2).strip()

    def _okunus_hazirla(s: str) -> str:
        t = okunus.tek_harfleri_belirginlestir(okunus.okunusa_cevir(s))
        return okunus.ses_icin_kesme_kaynat(t)

    # Okunuş, sonra tek harfin tırnağı ve özel isim kesme kaynaştırması
    temiz_metin = _okunus_hazirla(ham_metin)
    if not temiz_metin:
        return None

    if cikti_yolu is None:
        cikti_yolu = config.yol_al(f"data/output/ses_{os.getpid()}_{int(time.time() * 1000)}.mp3")
    cikti_yolu = Path(cikti_yolu)
    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)

    # --- 1) Gemini 3.8 Flash TTS (varsayılan motor; ElevenLabs pasif) ---
    if not _elevenlabs_aktif_mi(elevenlabs_aktif):
        t_baslik = _okunus_hazirla(baslik) if baslik else None
        t_ozet = _okunus_hazirla(ozet) if ozet else None
        g_yol = gemini_tts_seslendir(
            temiz_metin,
            cikti_yolu=cikti_yolu,
            veri=veri,
            baslik=t_baslik,
            ozet=t_ozet,
            ses_adi=ses_id,
            hiz=hiz,
        )
        if g_yol:
            SON_KULLANILAN_MOTOR = "Gemini TTS"
            return g_yol
        fish_yol = fish_audio_seslendir(temiz_metin, cikti_yolu=cikti_yolu, hiz=hiz)
        if fish_yol:
            SON_KULLANILAN_MOTOR = "Fish Audio"
            return fish_yol
        return None

    api_key = config.env_al("ELEVENLABS_API_KEY")
    if api_key:
        sesler = [s for s in dict.fromkeys([
            ses_id,
            _ses_ayari("ses_id"),
            _ses_ayari("yedek_ses_id"),
            DEFAULT_ELEVENLABS_VOICE_ID,
        ]) if s]
        ayarlar = dict(_ses_ayari("ayarlar", {}) or {})
        if hiz is not None:
            ayarlar["speed"] = hiz

        model_id = str(_ses_ayari("model", "eleven_multilingual_v2") or "eleven_multilingual_v2")
        v4_etiketli_mi = model_id.startswith(("eleven_v4", "eleven_v3"))
        aktif_etiket = (bas_etiket or "[serious, news anchor]").strip()
        el_metin = f"{aktif_etiket} {temiz_metin}" if (v4_etiketli_mi and aktif_etiket) else temiz_metin

        hiz_deger = hiz if hiz is not None else float(ayarlar.get("speed", 1.15) or 1.15)

        headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
        for el_voice_id in sesler:
            payload = {
                "text": el_metin,
                "model_id": model_id,
                "voice_settings": ayarlar,
                "language_code": "tr",
            }
            url = f"https://api.elevenlabs.io/v1/text-to-speech/{el_voice_id}"
            kota_bitti = False
            for deneme in range(1, 4):
                try:
                    log.info("🎙️ ElevenLabs TTS (deneme %d/3) [ses: %s]: %s...", deneme, el_voice_id, temiz_metin[:45])
                    resp = requests.post(url, headers=headers, json=payload, timeout=45)
                    if resp.status_code == 200 and len(resp.content) > 500:
                        cikti_yolu.write_bytes(resp.content)
                        if v4_etiketli_mi and abs(hiz_deger - 1.0) > 0.01:
                            _hizlandir_atempo(cikti_yolu, hiz_deger)
                        log.info("ElevenLabs sesi üretildi: %s (%.1f sn, boyut: %d bayt)", cikti_yolu.name, ses_suresi_ogren(cikti_yolu), len(resp.content))
                        SON_KULLANILAN_MOTOR = "ElevenLabs"
                        return cikti_yolu
                    log.warning("ElevenLabs API hatası (deneme %d/3) [%s]: %s", deneme, resp.status_code, resp.text[:120])
                    if resp.status_code in (401, 402) or (resp.status_code == 400 and "invalid_api_key" in resp.text):
                        log.warning("ElevenLabs kimlik/kota hatası (%s): Fish Audio fallback deneniyor.", resp.status_code)
                        kota_bitti = True
                        break  # yetki/kota: başka ElevenLabs sesi denemek yerine Fish Audio'ya geç
                    if resp.status_code in (400, 404) and "voice" in resp.text.lower():
                        break  # ses kütüphaneden kalkmış: yedek sese geç
                except Exception as e:
                    log.warning("ElevenLabs ağ/istek istisnası (deneme %d/3): %s", deneme, e)
                if deneme < 3:
                    time.sleep(1.5 * deneme)
            if kota_bitti:
                break
    else:
        log.info("ELEVENLABS_API_KEY yok veya bulunamadı, Fish Audio fallback deneniyor.")

    # 2. Aşama: Fish Audio Fallback Motoru (etiketsiz saf Türkçe metin gönderilir)
    fish_yol = fish_audio_seslendir(temiz_metin, cikti_yolu=cikti_yolu, hiz=hiz)
    if fish_yol:
        SON_KULLANILAN_MOTOR = "Fish Audio"
        return fish_yol

    return None


# ---------------------------------------------------------------------------
# Anlatımlı video (kullanıcı kararı 2026-09-26)
# ---------------------------------------------------------------------------
# Yalnızca KAPAK okunur; madde ve bölüm başlıkları hiçbir modda okunmaz. Son
# slaytta kısa bir kapanış çağrısı. Üç versiyon (yalnız kapak / slayt başına
# tek cümle / bütün metin) dinlenip "yalnız kapak" seçildi.
ANLATIM_ONCESI_SN = 0.4    # slayt açıldıktan sonra sesin başlaması
ANLATIM_SONRASI_SN = 0.8   # ses bittikten sonra geçişe kadar nefes
CAGRI_ARASI_SN = 0.6
_HABER_TURLERI = ("dailybrief", "haber", "haber_dailybrief")


def _ilk(*adaylar: Any) -> str:
    return next((str(a).strip() for a in adaylar if isinstance(a, str) and a.strip()), "")


def _haber_mi(veri: Dict[str, Any]) -> bool:
    return str(veri.get("format_turu") or "").lower() in _HABER_TURLERI or veri.get("bicim") in ("haber", "B5")


def _kapak_seslendirme_listesi(veri: Optional[Dict[str, Any]]) -> List[str]:
    """Kapakta okunacak tekrarsız cümle listesi (ortak çekirdek)."""
    if not isinstance(veri, dict):
        return []
    tur = str(veri.get("format_turu") or veri.get("format") or "").lower()
    manset = _ilk(veri.get("manset"), " ".join(
        x for x in (veri.get("manset_parca_1"), veri.get("manset_vurgu"), veri.get("manset_parca_2"))
        if isinstance(x, str) and x.strip()))

    if tur in ("sozluk", "sozluk_uret") or ("terim" in veri and ("tanim_metni" in veri or "tanim" in veri)):
        parcalar = [_ilk(veri.get("terim"), veri.get("manset_vurgu")),
                    _ilk(veri.get("tanim_metni"), veri.get("tanim"), veri.get("spot"))]
    elif tur in ("nedir_dogrusu", "dogrusu", "yaygin_yanlis") or ("yanlis_metin" in veri and "dogru_metin" in veri):
        parcalar = [_ilk(veri.get("dogru_metin"), veri.get("spot"))]
    elif tur in ("net_cevap", "soru", "kim_hakli") or ("soru" in veri and "net_cevap" in veri):
        soru = _ilk(veri.get("soru"))
        parcalar = [soru + ("" if not soru or soru.endswith("?") else "?"),
                    _ilk(veri.get("net_cevap"), " ".join(x for x in (veri.get("manset_vurgu"), veri.get("manset_parca_2"))
                                                         if isinstance(x, str) and x.strip())),
                    _ilk(veri.get("aciklama"), veri.get("spot"))]
    elif tur in ("vaka", "emsal_karar") or ("yargitay_hukmu" in veri and "cikarilacak_ders" in veri):
        parcalar = [manset, _ilk(veri.get("olay_detay"), veri.get("spot"))]
    else:
        from . import filtre
        km = filtre.kapak_maddeler_coz(veri.get("kapak_maddeler"))
        if km is None and veri.get("detay_metni"):
            dm = veri.get("detay_metni")
            try:
                dm_d = json.loads(dm) if isinstance(dm, str) else (dm if isinstance(dm, dict) else {})
                if isinstance(dm_d, dict):
                    km = filtre.kapak_maddeler_coz(dm_d.get("kapak_maddeler"))
            except Exception:
                km = None
        ikinci = filtre.markdown_temizle(km["sonuc"]) if (km and km.get("sonuc")) else _ilk(veri.get("spot"))
        parcalar = [manset, ikinci]

    cumleler: List[str] = []
    for p in parcalar:
        if not p:
            continue
        if p[-1] not in ".?!…":
            p += "."
        if any(p.lower().rstrip(".") in c.lower() for c in cumleler):
            continue  # manşet spotun içinde aynen geçiyorsa iki kez okunmaz
        cumleler.append(p)
    return cumleler


def kapak_seslendirme_metni(veri: Optional[Dict[str, Any]]) -> Optional[str]:
    """Kapakta YAZAN metin: çoğu biçimde manşet + spot.

    Başlık/etiket okunmaz. Nedir Doğrusu'nda yalnızca doğrusu okunur: yanlış
    inanış etiketsiz okununca doğru bilgi gibi duyulur (sıfır tolerans).
    """
    return " ".join(_kapak_seslendirme_listesi(veri)) or None


def kapak_seslendirme_parcalari(veri: Optional[Dict[str, Any]]) -> tuple[Optional[str], Optional[str]]:
    """Gemini çok turlu `speech_metadata` için (açılış, devam) ikilisi; tek parçaysa (None, None)."""
    cumleler = _kapak_seslendirme_listesi(veri)
    if len(cumleler) < 2:
        return None, None
    return cumleler[0], " ".join(cumleler[1:])


def kapanis_cagrisi(veri: Optional[Dict[str, Any]]) -> Optional[str]:
    """Son slaytta okunan çağrı (config.yaml › seslendirme.kapanis_cagrisi)."""
    tur = "haber" if isinstance(veri, dict) and _haber_mi(veri) else "rehber"
    return _ilk(_ses_ayari(f"kapanis_cagrisi.{tur}")) or None


def _onbellekli_seslendir(metin: str) -> Optional[Path]:
    """Kapanış çağrısı her videoda aynı: motor + ses + ayar + metin aynıysa yeniden üretilmez."""
    aktif_el = _elevenlabs_aktif_mi()
    motor_anahtar = ("elevenlabs", _ses_ayari("ses_id"), _ses_ayari("ayarlar")) if aktif_el else ("gemini", _ses_ayari("gemini_tts", {}))
    anahtar = hashlib.md5(repr((motor_anahtar, metin)).encode()).hexdigest()[:16]
    yol = config.yol_al(f"data/output/ses_onbellek/{anahtar}.mp3")
    if yol.exists() and yol.stat().st_size > 500:
        return yol
    return metin_seslendir(metin, cikti_yolu=yol)


def _anlatim_izi(parcalar: List[tuple], toplam_sure: float, cikti: Path) -> Optional[Path]:
    """(ses, başlangıç sn) parçalarını tek, video boyunda bir ize yerleştirir."""
    girdiler: List[str] = []
    zincir: List[str] = []
    for i, (yol, bas) in enumerate(parcalar):
        girdiler += ["-i", str(yol)]
        zincir.append(f"[{i}:a]adelay=delays={int(bas * 1000)}:all=1[a{i}]")
    etiketler = "".join(f"[a{i}]" for i in range(len(parcalar)))
    zincir.append(f"{etiketler}amix=inputs={len(parcalar)}:normalize=0,apad=whole_dur={toplam_sure:.2f}[out]")
    try:
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", *girdiler, "-filter_complex", ";".join(zincir),
                        "-map", "[out]", "-t", f"{toplam_sure:.2f}", "-ar", "44100", "-ac", "2", str(cikti)],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return cikti
    except Exception as e:
        log.warning("Anlatım izi kurulamadı, video müzikle çıkacak: %s", e)
        return None

def anlatimli_video_uret(
    slayt_yollari: List[Path | str],
    veri: Optional[Dict[str, Any]] = None,
    cikti_yolu: Optional[Path] = None,
    muzik: bool = True,
    sonuc: Optional[Dict[str, Any]] = None,
) -> Optional[Path]:
    """Onaylanan slaytlardan seslendirmeli 9:16 video ("🎙️ Sesli Yayınla").

    Kapak, okunan metin bitene kadar ekranda kalır; diğer slaytlar okuma süresi
    kadar (video.slayt_surelerini_hesapla). Son slaytta kapanış çağrısı.
    Video en fazla 3 kilit slayttan oluşur (Kapak, Detay/Vurgu, Kapanış).
    `muzik=False`: fon müziksiz — yalnızca ses. Anahtar yoksa ya da ElevenLabs
    düşerse video seslendirmesiz çıkar; `sonuc["anlatim"]` bunu yayın raporuna taşır.
    """
    from . import video

    if not slayt_yollari:
        return None

    # Videoda asla 7 slayt boca edilmez; en fazla 3 kilit slayt kullanılır
    if len(slayt_yollari) > 3:
        slayt_yollari = [slayt_yollari[0], slayt_yollari[1], slayt_yollari[-1]]

    kapak_sesi = cagri_sesi = None
    try:
        metin = kapak_seslendirme_metni(veri)
        baslik_p, ozet_p = kapak_seslendirme_parcalari(veri)
        etiket = ses_etiketi_sec(veri)
        kapak_sesi = (
            metin_seslendir(metin, ton_etiketi=etiket, veri=veri, baslik=baslik_p, ozet=ozet_p)
            if metin else None
        )
        cagri = kapanis_cagrisi(veri) if kapak_sesi else None
        cagri_sesi = _onbellekli_seslendir(cagri) if cagri else None
    except Exception as e:
        log.warning("Seslendirme üretilemedi, video müzikle çıkacak: %s", e)

    kapak_suresi = ses_suresi_ogren(kapak_sesi) if kapak_sesi else 0.0
    cagri_suresi = ses_suresi_ogren(cagri_sesi) if cagri_sesi else 0.0
    sureler = video.slayt_surelerini_hesapla(len(slayt_yollari), haber=veri, kapak_konusma_suresi=kapak_suresi)

    parcalar: List[tuple] = []
    if kapak_sesi:
        parcalar.append((kapak_sesi, ANLATIM_ONCESI_SN))
    if cagri_sesi:
        # Çağrı son slaytın SONUNA yaslanır: izleyici önce okur, sonra duyar. Tek
        # slaytta (sözlük) kapak sesinin ardından gelir. Slayt yetmiyorsa uzatılır.
        son_bas = sum(sureler[:-1])
        asgari_bas = son_bas + (ANLATIM_ONCESI_SN + kapak_suresi + CAGRI_ARASI_SN if len(sureler) == 1 else CAGRI_ARASI_SN)
        gerekli = asgari_bas - son_bas + cagri_suresi + ANLATIM_SONRASI_SN + video.GECIS_SN
        sureler[-1] = round(max(sureler[-1], gerekli), 2)
        video_sonu = sum(sureler) - video.GECIS_SN  # son slaytın geçiş payı kullanılmıyor
        parcalar.append((cagri_sesi, max(asgari_bas, video_sonu - cagri_suresi - ANLATIM_SONRASI_SN)))

    if sonuc is not None:
        sonuc["anlatim"] = bool(kapak_sesi)
        sonuc["tts_motoru"] = son_kullanilan_motor() if kapak_sesi else None

    sessiz_gecici = config.yol_al(f"data/output/gecici_anlatim_{os.getpid()}_{int(time.time() * 1000)}.mp4")
    sessiz = video.slaytlardan_reels_uret(slayt_yollari, cikti_yolu=sessiz_gecici, slayt_sureleri=sureler, haber=veri)
    if not sessiz or not Path(sessiz).exists():
        return sessiz

    anlatim = _anlatim_izi(parcalar, sum(sureler), Path(sessiz).with_name(f"{Path(sessiz).stem}_anlatim.wav")) if parcalar else None
    if sonuc is not None:
        sonuc["anlatim"] = bool(anlatim)
        sonuc["tts_motoru"] = son_kullanilan_motor() if anlatim else None

    son_hedef = cikti_yolu or config.yol_al(f"data/output/video_{os.getpid()}_sesli.mp4")
    muzik_secim = fon_muzigi_sec(veri) if muzik else {"anahtar": "yok", "yol": None, "ad": "", "atif": ""}
    secilen_ses = muzik_secim["yol"] if muzik else None
    anlatim_muzik_vol = float(_ses_ayari("fon_muzik_seviyesi", 0.55))
    karisik = sesli_video_hazirla(
        sessiz,
        ses_dosyasi=secilen_ses,
        konusma_sesi=anlatim,
        ses_seviyesi=anlatim_muzik_vol if anlatim else 0.20,
        muzik=muzik,
        hedef_yol=son_hedef,
    )
    if sonuc is not None and muzik:
        sonuc["fon_muzik_anahtar"] = muzik_secim["anahtar"]
        sonuc["fon_muzik_ad"] = muzik_secim["ad"]
        sonuc["fon_muzik_atif"] = muzik_secim["atif"]
    if karisik and Path(karisik) != Path(sessiz) and Path(karisik).exists():
        # Ara dosyalar: geçici sessiz video ve anlatım izi artık gerekmiyor
        for ara in (Path(sessiz), anlatim):
            if ara and Path(ara).exists():
                try:
                    Path(ara).unlink(missing_ok=True)
                except Exception:
                    pass
    return karisik


def sesli_video_hazirla(
    video_yolu: Path | str,
    ses_dosyasi: Optional[Path | str] = None,
    konusma_sesi: Optional[Path | str] = None,
    ses_seviyesi: Optional[float] = None,
    hedef_yol: Optional[Path | str] = None,
    muzik: bool = True,
    veri: Optional[Dict[str, Any]] = None,
) -> Path:
    """
    Videoya ElevenLabs seslendirmesi ve/veya Instabot arka plan fon müziği miksler.

    - konusma_sesi + müzik varsa: Konuşma sesi loudnorm (-14 LUFS), fon müziği fon_muzik_seviyesi (0.55)
      ile normalize=0 + alimiter üzerinden Instabot ile bire bir aynı şekilde mikslenir.
    - konusma_sesi yoksa: Yalnızca fon müziği (%20) kesintisiz mikslenir.
    """
    yol = Path(video_yolu)
    if not yol.exists() or yol.stat().st_size == 0:
        return yol
    if yol.stem.endswith("_sesli") or "_sesli" in yol.name:
        # Onayda seslendirilmiş video: Facebook/YouTube yüklemesi yeniden
        # karıştırırsa anlatım silinip yerine yalnız müzik konuyordu.
        return yol
    lufs = _ses_ayari("hedef_lufs", -14)
    ses_duzeyi = f"loudnorm=I={lufs}:TP=-1.5:LRA=11"

    if hedef_yol is None:
        cikti_yolu = yol.with_name(f"{yol.stem}_sesli.mp4")
    else:
        cikti_yolu = Path(hedef_yol)

    if ses_dosyasi:
        secilen_muzik = Path(ses_dosyasi)
    elif muzik and veri is not None:
        secilen_muzik = fon_muzigi_sec(veri)["yol"]
    elif muzik:
        secilen_muzik = ses_sec()
    else:
        secilen_muzik = None
    secilen_konusma = Path(konusma_sesi) if konusma_sesi and Path(konusma_sesi).exists() else None
    if not muzik and not secilen_konusma:
        # "Fon müziksiz" seçildi ve ses yok: yedek ambiyans akoru da eklenmez
        return yol

    try:
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

        if secilen_konusma and secilen_muzik and secilen_muzik.exists():
            # 1. ÇİFT KANAL (Instabot standardı): Konuşma loudnorm + Fon müziği (0.55) + amix normalize=0
            muzik_vol = float(ses_seviyesi) if ses_seviyesi is not None else float(_ses_ayari("fon_muzik_seviyesi", 0.55))
            komut = [
                ffmpeg_exe, "-y",
                "-i", str(yol),
                "-i", str(secilen_konusma),
                "-stream_loop", "-1", "-i", str(secilen_muzik),
                "-filter_complex",
                (
                    f"[1:a]{ses_duzeyi}[v];[2:a]volume={muzik_vol:.2f}[m];"
                    f"[v][m]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95[aout]"
                ),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart",
                str(cikti_yolu),
            ]
            log.info("Çift kanal ses miksleniyor: Voiceover (%s) + Müzik (%s, %%%d)", secilen_konusma.name, secilen_muzik.name, int(muzik_vol * 100))
        elif secilen_konusma:
            # 2. Yalnızca Konuşma Sesi
            komut = [
                ffmpeg_exe, "-y",
                "-i", str(yol),
                "-i", str(secilen_konusma),
                "-map", "0:v", "-map", "1:a", "-af", ses_duzeyi,
                "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart",
                str(cikti_yolu),
            ]
            log.info("Yalnızca konuşma sesi ekleniyor: %s", secilen_konusma.name)
        elif secilen_muzik and secilen_muzik.exists():
            # 3. Yalnızca Fon Müziği (Instabot standardı: tüm video boyunca kesintisiz %20 fon)
            muzik_seviye = float(ses_seviyesi) if ses_seviyesi is not None else 0.20
            komut = [
                ffmpeg_exe, "-y",
                "-i", str(yol),
                "-stream_loop", "-1", "-i", str(secilen_muzik),
                "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
                "-filter:a", f"volume={muzik_seviye:.2f}",
                "-shortest", "-movflags", "+faststart",
                str(cikti_yolu),
            ]
            log.info("Fon müziği miksleniyor: %s (Ses: %s, Seviye: %%%d)", yol.name, secilen_muzik.name, int(muzik_seviye * 100))
        else:
            # 4. Yedek: C-Maj7 kurumsal ambiyans akoru
            komut = [
                ffmpeg_exe, "-y",
                "-i", str(yol),
                "-f", "lavfi", "-i",
                "aevalsrc=0.015*sin(2*PI*130.81*t)+0.012*sin(2*PI*164.81*t)+0.012*sin(2*PI*196.00*t)+0.010*sin(2*PI*261.63*t):s=44100",
                "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                "-filter:a", "volume=0.22,afade=t=in:st=0:d=1,afade=t=out:st=12:d=2",
                "-shortest", "-movflags", "+faststart",
                str(cikti_yolu),
            ]
            log.info("Özel fon müziği bulunamadı, C-Maj7 sıcak ambiyans fonu üretiliyor.")

        subprocess.run(komut, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if cikti_yolu.exists() and cikti_yolu.stat().st_size > 0:
            log.info("Sesli video başarıyla üretildi: %s (%.2f MB)", cikti_yolu.name, cikti_yolu.stat().st_size / (1024 * 1024))
            return cikti_yolu
    except Exception as e:
        log.warning("Ses miksi başarısız, orijinal video ile devam: %s", e)

    return yol

