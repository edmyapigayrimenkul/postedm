"""
src/ozel_icerik.py — Telegram Üzerinden Dış Kaynaklı Özel İçerik Üretimi
2 Modu Destekler:
  1. /link <URL>     — Web sitesi, haber veya Resmi Gazete linkinden tam otorite postu üretir.
  2. /ozel <METİN>   — Kullanıcının yazdığı serbest konu/sorudan EDM formatında post üretir.
"""

from __future__ import annotations

import html
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from . import config, db, db_senkron, fetch_article, generate_text, mevzuat, telegram_bot

log = logging.getLogger("ozel_icerik")


def _url_bilgisi_al(url: str) -> Tuple[str, str, Optional[str], str]:
    """URL'den başlık, tam gövde metni, og:image görseli ve kaynak domainini çeker."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        )
    }
    r = requests.get(url, headers=headers, timeout=15)
    r.raise_for_status()

    soup = BeautifulSoup(r.content, "html.parser")

    # 1. Başlık bul
    baslik = ""
    og_title = soup.find("meta", property="og:title")
    if og_title and og_title.get("content"):
        baslik = og_title["content"].strip()
    elif soup.title and soup.title.string:
        baslik = soup.title.string.strip()

    # 2. Makale metni çek
    govde = fetch_article.makale_metni_cek(url) or ""
    if not govde:
        paragraflar = [p.get_text(" ", strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 40]
        govde = " ".join(paragraflar)[:3500]

    # 3. Görsel çek
    gorsel = fetch_article.og_gorseli_cek(url)

    domain = urlparse(url).netloc.replace("www.", "").split(".")[0].capitalize()
    return baslik or "Özel Gayrimenkul Rehberi", govde, gorsel, domain or "EDM Yapı & Gayrimenkul"


def _yerel_durum_ayarla(yerel_id: Optional[int], metin: str) -> Optional[int]:
    """DURUM_MESAJ_ID yoksa tek geçici durum mesajı açar veya onu günceller."""
    if yerel_id:
        telegram_bot.mesaji_guncelle(yerel_id, metin)
        return yerel_id
    res = telegram_bot.mesaj_gonder(metin)
    if isinstance(res, dict) and res.get("message_id"):
        return int(res["message_id"])
    if isinstance(res, int) and not isinstance(res, bool) and res > 0:
        return res
    return None


def _yerel_durum_sil(yerel_id: Optional[int]) -> None:
    if yerel_id:
        try:
            telegram_bot.mesaji_sil(yerel_id)
        except Exception:
            pass


def linkten_icerik_uret(url: str) -> Optional[int]:
    """Verilen URL'den makaleyi çeker, EDM otorite formatına dönüştürür ve onay kartını gönderir."""
    log.info("Linkten içerik üretimi başladı: %s", url)
    import os
    durum_aktif = os.environ.get("DURUM_MESAJ_ID", "").strip().isdigit()
    yerel_id: Optional[int] = None
    if durum_aktif:
        telegram_bot.durum_adimi("Link İçeriği Hazırlanıyor", 2, 4, "Sayfa metni çekiliyor…")
    else:
        yerel_id = _yerel_durum_ayarla(None, f"🌐 <b>Link taranıyor:</b>\n<code>{url[:70]}...</code>\n<i>Metin çekiliyor ve analiz ediliyor...</i>")

    try:
        baslik, govde, gorsel_url, kaynak = _url_bilgisi_al(url)
    except Exception as e:
        log.error("URL kazıma hatası: %s", e)
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder(f"⚠️ Link içeriği okunamadı: {e}")
        return None

    if len(govde) < 100:
        govde = baslik

    simdi = datetime.now(timezone.utc).isoformat()
    konu_kodu = f"LINK_{int(time.time())}"

    konu_dict = {
        "kod": konu_kodu,
        "sutun": "S4",
        "kategori": "SEKTOREL_HABER_VE_ANALIZ",
        "baslik": baslik[:110],
        "aci": govde[:3000],
        "bicim": "B5",
        "onem_puani": 9,
        "kaynak": kaynak,
        "_dayanak": govde[:600],
        "_makale": govde[:8000],
    }

    if durum_aktif:
        telegram_bot.durum_adimi("Link İçeriği Hazırlanıyor", 3, 4, "EDM slayt metinleri yazılıyor…")
    else:
        yerel_id = _yerel_durum_ayarla(yerel_id, "🤖 <b>Gemini haber hazırlıyor...</b>\n<i>EDM haber görseli ve açıklama metni hazırlanıyor...</i>")
    veri = generate_text.konudan_uret(konu_dict, format_turu="dailybrief")
    if not veri:
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder("❌ Gemini içerik üretemedi.")
        return None
    veri.setdefault("format_turu", "dailybrief")
    veri.setdefault("bicim", "B5")
    if gorsel_url:
        veri["gorsel_url"] = gorsel_url
        veri["gorsel_yolu"] = gorsel_url
        veri["foto_yolu"] = gorsel_url
    veri["orijinal_url"] = url
    veri["kaynak"] = kaynak
    kategori_kodu = veri.get("kategori_kodu") or "SEKTOREL_HABER_VE_ANALIZ"

    # Veritabanına kaydet (Varsa güncelle, yoksa ekle)
    manset = generate_text.manset_birlestir(veri) or baslik
    with db._baglanti_al() as conn:
        var = conn.execute("SELECT id FROM haberler WHERE orijinal_url = ?", (url,)).fetchone()
        if var:
            haber_id = var["id"]
            conn.execute(
                """UPDATE haberler SET kaynak = ?, orijinal_baslik = ?, orijinal_ozet = ?, makale_metni = ?,
                                      eklenme_tarihi = ?, onem_puani = ?, kategori = ?,
                                      manset = ?, detay_metni = ?, ig_caption = ?,
                                      threads_metin = ?, durum = 'onay_bekliyor', gorsel_url = ?,
                                      slayt_yollari = NULL, slayt_urlleri = NULL
                   WHERE id = ?""",
                (
                    kaynak,
                    baslik,
                    govde[:400],
                    govde[:8000],
                    simdi,
                    9,
                    kategori_kodu,
                    manset,
                    json.dumps(veri, ensure_ascii=False),
                    veri.get("caption_instagram", ""),
                    veri.get("caption_threads", ""),
                    gorsel_url,
                    haber_id,
                ),
            )
        else:
            cur = conn.execute(
                """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni,
                                         eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                         ig_caption, threads_metin, durum, gorsel_url)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor', ?)""",
                (
                    kaynak,
                    baslik,
                    url,
                    govde[:400],
                    govde[:8000],
                    simdi,
                    9,
                    kategori_kodu,
                    manset,
                    json.dumps(veri, ensure_ascii=False),
                    veri.get("caption_instagram", ""),
                    veri.get("caption_threads", ""),
                    gorsel_url,
                ),
            )
            haber_id = cur.lastrowid
        conn.commit()

    db_senkron.hemen_kaydet(f"db: linkten haber #{haber_id} olusturuldu")
    _yerel_durum_sil(yerel_id)
    telegram_bot.haber_onayina_sun(haber_id)
    return haber_id


def konudan_ozel_icerik_uret(konu_metni: str) -> Optional[int]:
    """Kullanıcının girdiği serbest konudan / sorudan EDM otorite içeriği üretir."""
    log.info("Özel konudan içerik üretimi başladı: %s", konu_metni[:50])
    import os
    yerel_id: Optional[int] = None
    if os.environ.get("DURUM_MESAJ_ID", "").strip().isdigit():
        telegram_bot.durum_adimi("Özel İçerik Hazırlanıyor", 2, 4, "Yapay zekâ slaytları yazıyor…")
    else:
        yerel_id = _yerel_durum_ayarla(None, f"✍️ <b>Özel konu işleniyor:</b>\n<i>\"{html.escape(konu_metni[:120])}\"</i>\n\nİçerik ve slaytlar hazırlanıyor...")

    simdi = datetime.now(timezone.utc).isoformat()
    konu_kodu = f"OZEL_{int(time.time())}"
    orijinal_url = f"edm://ozel/{konu_kodu}"

    # Başlık ve açıyı ayır
    baslik = konu_metni.split("\n")[0][:80]

    konu_dict = {
        "kod": konu_kodu,
        "sutun": "S1",
        "kategori": "TAPU_VE_HUKUK",
        "baslik": baslik,
        "aci": konu_metni[:2500],
        "bicim": "B1",
        "onem_puani": 9,
        "kaynak": "EDM Gayrimenkul Uzmanı",
        # Metinde kanun atfı varsa güncel madde metni brief'e girer, denetim onunla yapılır
        "mevzuat": mevzuat.atif_satiri(konu_metni),
    }

    veri = generate_text.konudan_uret(konu_dict)
    if not veri:
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder("❌ Gemini içerik üretemedi.")
        return None

    manset = generate_text.manset_birlestir(veri) or baslik
    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor')""",
            (
                "EDM Özel Talep",
                baslik,
                orijinal_url,
                konu_metni[:400],
                simdi,
                9,
                "TAPU_VE_HUKUK",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
            ),
        )
        haber_id = cur.lastrowid
        conn.commit()

    db_senkron.hemen_kaydet(f"db: ozel haber #{haber_id} olusturuldu")
    _yerel_durum_sil(yerel_id)
    telegram_bot.haber_onayina_sun(haber_id)
    return haber_id


def arastir_icerik_uret(konu: str) -> Optional[int]:
    """
    Kullanıcının ilettiği konuyu (örn: /arastir 2026 tapu harcı muafiyeti şartları)
    Gemini ile derinlemesine araştırıp mevzuat maddeleri, kriterler ve uzman tavsiyesi
    içeren otorite karuseli üretir.
    """
    log.info("Konu araştırma süreci başlatıldı: %s", konu[:50])
    import os
    yerel_id: Optional[int] = None
    if os.environ.get("DURUM_MESAJ_ID", "").strip().isdigit():
        telegram_bot.durum_adimi("Derin Araştırma", 2, 4, "Mevzuat hükümleri ve uzman analizi hazırlanıyor…")
    else:
        yerel_id = _yerel_durum_ayarla(
            None,
            f"🔍 <b>Derin Gayrimenkul Araştırması Başlatıldı:</b>\n"
            f"<i>\"{html.escape(konu[:120])}\"</i>\n\n"
            f"⏳ İlgili mevzuat hükümleri taranıyor, uzman analizi ve slaytlar hazırlanıyor..."
        )

    arastirma_promptu = (
        f"Sen Türkiye'nin en saygın gayrimenkul hukuku ve tapu danışmanlığı şirketi EDM Yapı'nın "
        f"kıdemli hukuk ve değerleme uzmanısın. Kullanıcı şu konuda derin araştırma ve bilgilendirme istedi:\n"
        f"\"{konu}\"\n\n"
        f"Bu konuyu Tapu Kanunu, Medeni Kanun, Kat Mülkiyeti Kanunu veya ilgili güncel mevzuat hükümleriyle "
        f"somut, net ve vatandaşın hemen anlayabileceği pratik tavsiyelerle analiz et. "
        f"Temel sorun, kanuni hüküm ve yapılması gereken adımları özetle. "
        f"Dayandığın her hükmü '<kanun numarası> sayılı Kanun md. <madde>' biçiminde yaz "
        f"(ör. '4721 sayılı Kanun md. 733'); emin olmadığın madde numarasını YAZMA. "
        f"Bu atıflar kanunun güncel metniyle karşılaştırılacak."
    )
    sistem = "Sen EDM Yapı & Gayrimenkul Baş Danışmanısın. Cevabın net, otoriter ve hukuken sağlam olmalıdır."

    arastirma_ozeti = ""
    try:
        yanit = generate_text._gemini_cagri(arastirma_promptu, sistem_talimati=sistem, sicaklik=0.5)
        if yanit:
            arastirma_ozeti = yanit.strip()
    except Exception as e:
        log.warning("Araştırma analizi çağrısı başarısız: %s", e)

    if not arastirma_ozeti:
        arastirma_ozeti = konu

    simdi = datetime.now(timezone.utc).isoformat()
    konu_kodu = f"ARASTIR_{int(time.time())}"
    orijinal_url = f"edm://arastir/{konu_kodu}"
    baslik = konu.split("\n")[0][:80]

    konu_dict = {
        "kod": konu_kodu,
        "sutun": "S1",
        "kategori": "TAPU_VE_HUKUK",
        "baslik": baslik,
        "aci": f"{konu}\n\nDetaylı Analiz & Hukuki Çerçeve:\n{arastirma_ozeti}"[:3000],
        "bicim": "B5",
        "onem_puani": 10,
        "kaynak": "EDM Araştırma Masası",
        # Araştırma modelin hafızasından yazılıyor; atıfları güncel metne bağlanmazsa
        # eski hukuk denetimsiz geçer (önalım "2 yıl", kentsel dönüşüm "üçte iki").
        "mevzuat": mevzuat.atif_satiri(arastirma_ozeti),
        "_dayanak": arastirma_ozeti[:600],
        "_makale": arastirma_ozeti[:8000],
    }

    veri = generate_text.konudan_uret(konu_dict, format_turu="dailybrief")
    if not veri:
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder("❌ Araştırma sonucundan içerik üretilemedi.")
        return None
    veri.setdefault("format_turu", "dailybrief")
    veri.setdefault("bicim", "B5")
    veri["kaynak"] = "EDM Araştırma Masası"

    manset = generate_text.manset_birlestir(veri) or baslik
    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor')""",
            (
                "EDM Araştırma Masası",
                baslik,
                orijinal_url,
                arastirma_ozeti[:400],
                arastirma_ozeti[:8000],
                simdi,
                10,
                veri.get("kategori_kodu") or "TAPU_VE_HUKUK",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
            ),
        )
        haber_id = cur.lastrowid
        conn.commit()

    db_senkron.hemen_kaydet(f"db: arastirma haberi #{haber_id} olusturuldu")
    _yerel_durum_sil(yerel_id)
    telegram_bot.haber_onayina_sun(haber_id)
    return haber_id


def dosya_icerik_uret(konu: str) -> Optional[int]:
    """
    Kullanıcının talep ettiği konuyu (örn: /dosya İmar Barışı ve Yapı Kayıt Belgesi)
    adım adım süreç, kritik dönüm noktaları ve risk tablosu içeren prestij dosya haberine dönüştürür.
    """
    log.info("Dosya haberi üretimi başlatıldı: %s", konu[:50])
    import os
    yerel_id: Optional[int] = None
    if os.environ.get("DURUM_MESAJ_ID", "").strip().isdigit():
        telegram_bot.durum_adimi("Dosya Analizi", 2, 4, "Süreç adımları ve risk tablosu derleniyor…")
    else:
        yerel_id = _yerel_durum_ayarla(
            None,
            f"📂 <b>Özel Dosya / Süreç Analizi Başlatıldı:</b>\n"
            f"<i>\"{html.escape(konu[:120])}\"</i>\n\n"
            f"⏳ Kronolojik aşamalar, riskler ve çözüm adımları derleniyor..."
        )

    dosya_promptu = (
        f"Sen EDM Yapı & Gayrimenkul Baş Danışmanısın. Aşağıdaki konu hakkında adım adım süreç analizi yap:\n"
        f"\"{konu}\"\n\n"
        f"Bu süreci: 1. Başlangıç & Kritik Sorun, 2. Yasal / İdari Süreç Aşamaları, 3. Vatandaşın Korunması & Çözüm Yolu "
        f"başlıklarıyla net ve kapsamlı biçimde açıkla. "
        f"Dayandığın her hükmü '<kanun numarası> sayılı Kanun md. <madde>' biçiminde yaz; "
        f"emin olmadığın madde numarasını YAZMA."
    )
    sistem = "Sen EDM Yapı & Gayrimenkul Baş Danışmanısın. Detaylı, net ve rehber niteliğinde yaz."

    analiz = ""
    try:
        yanit = generate_text._gemini_cagri(dosya_promptu, sistem_talimati=sistem, sicaklik=0.5)
        if yanit:
            analiz = yanit.strip()
    except Exception as e:
        log.warning("Dosya analizi çağrısı başarısız: %s", e)

    if not analiz:
        analiz = konu

    simdi = datetime.now(timezone.utc).isoformat()
    konu_kodu = f"DOSYA_{int(time.time())}"
    orijinal_url = f"edm://dosya/{konu_kodu}"
    baslik = f"DOSYA: {konu.split(chr(10))[0][:70]}"

    konu_dict = {
        "kod": konu_kodu,
        "sutun": "S3",
        "kategori": "IMAR_VE_MEVZUAT",
        "baslik": baslik,
        "aci": f"{konu}\n\nSüreç ve Dosya Detayları:\n{analiz}"[:3000],
        "bicim": "B5",
        "onem_puani": 10,
        "kaynak": "EDM Dosya Masası",
        "mevzuat": mevzuat.atif_satiri(analiz),
        "_dayanak": analiz[:600],
        "_makale": analiz[:8000],
    }

    veri = generate_text.konudan_uret(konu_dict, format_turu="dailybrief")
    if not veri:
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder("❌ Dosya analizi içeriği üretilemedi.")
        return None
    veri.setdefault("format_turu", "dailybrief")
    veri.setdefault("bicim", "B5")
    veri["kaynak"] = "EDM Dosya Masası"

    manset = generate_text.manset_birlestir(veri) or baslik
    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet, makale_metni,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor')""",
            (
                "EDM Dosya Masası",
                baslik,
                orijinal_url,
                analiz[:400],
                analiz[:8000],
                simdi,
                10,
                veri.get("kategori_kodu") or "IMAR_VE_MEVZUAT",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
            ),
        )
        haber_id = cur.lastrowid
        conn.commit()

    db_senkron.hemen_kaydet(f"db: dosya haberi #{haber_id} olusturuldu")
    _yerel_durum_sil(yerel_id)
    telegram_bot.haber_onayina_sun(haber_id)
    return haber_id


def _telegram_foto_indir(file_id: str) -> Optional[str]:
    """Telegram `file_id` üzerinden fotoğrafı yerele indirir ve dosya yolunu döner."""
    token, _ = telegram_bot._bot_bilgileri()
    if not token or not file_id or config.test_modu():
        return None
    try:
        r = requests.get(f"https://api.telegram.org/bot{token}/getFile", params={"file_id": file_id}, timeout=15)
        r.raise_for_status()
        file_path = ((r.json() or {}).get("result") or {}).get("file_path")
        if not file_path:
            return None
        img_resp = requests.get(f"https://api.telegram.org/file/bot{token}/{file_path}", timeout=20)
        img_resp.raise_for_status()
        c_dir = config.yol_al("data/output/ozel_foto")
        c_dir.mkdir(parents=True, exist_ok=True)
        out = c_dir / f"tg_foto_{int(time.time())}.jpg"
        out.write_bytes(img_resp.content)
        return str(out)
    except Exception as e:
        log.warning("Telegram fotoğrafı indirilemedi (%s): %s", file_id[:20], e)
        return None


def fotodan_ozel_icerik_uret(file_id: str, metin: str) -> Optional[int]:
    """Telegram'a atılan fotoğraf + açıklama metninden DailyBrief / EDM gönderisi üretir."""
    log.info("Fotoğraflı özel içerik üretimi başladı: %s", metin[:50])
    import os
    yerel_id: Optional[int] = None
    if os.environ.get("DURUM_MESAJ_ID", "").strip().isdigit():
        telegram_bot.durum_adimi("Fotoğraflı İçerik", 2, 4, "Fotoğraf ve açıklama işleniyor…")
    else:
        yerel_id = _yerel_durum_ayarla(None, f"📸 <b>Fotoğraflı İçerik Hazırlanıyor:</b>\n<i>\"{html.escape(metin[:120])}\"</i>")
    gorsel_yol = _telegram_foto_indir(file_id)
    baslik = metin.split("\n")[0][:90] or "EDM Gündem Paylaşımı"
    konu_kodu = f"FOTO_{int(time.time())}"
    konu_dict = {
        "kod": konu_kodu,
        "sutun": "S1",
        "kategori": "TAPU_VE_HUKUK",
        "baslik": baslik,
        "aci": metin[:2500],
        "bicim": "B5",
        "onem_puani": 9,
        "kaynak": "EDM Özel Fotoğraf Masası",
        "mevzuat": mevzuat.atif_satiri(metin),
        "_dayanak": metin[:600],
    }
    veri = generate_text.konudan_uret(konu_dict, format_turu="dailybrief")
    if not veri:
        telegram_bot.durum_mesajini_temizle()
        _yerel_durum_sil(yerel_id)
        telegram_bot.mesaj_gonder("❌ Fotoğraflı içerik için metin üretilemedi.")
        return None
    veri.setdefault("format_turu", "dailybrief")
    veri.setdefault("bicim", "B5")
    if gorsel_yol:
        veri["gorsel_url"] = gorsel_yol
        veri["gorsel_yolu"] = gorsel_yol
        veri["foto_yolu"] = gorsel_yol
    manset = generate_text.manset_birlestir(veri) or baslik
    simdi = datetime.now(timezone.utc).isoformat()
    with db._baglanti_al() as conn:
        cur = conn.execute(
            """INSERT INTO haberler (kaynak, orijinal_baslik, orijinal_url, orijinal_ozet,
                                     eklenme_tarihi, onem_puani, kategori, manset, detay_metni,
                                     ig_caption, threads_metin, durum, gorsel_url, odak_kilitli)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'onay_bekliyor', ?, 1)""",
            (
                "EDM Özel Fotoğraf Masası",
                baslik,
                f"edm://foto/{konu_kodu}",
                metin[:400],
                simdi,
                9,
                veri.get("kategori_kodu") or "TAPU_VE_HUKUK",
                manset,
                json.dumps(veri, ensure_ascii=False),
                veri.get("caption_instagram", ""),
                veri.get("caption_threads", ""),
                gorsel_yol,
            ),
        )
        haber_id = int(cur.lastrowid)
        conn.commit()
    db_senkron.hemen_kaydet(f"db: fotografli haber #{haber_id} olusturuldu")
    _yerel_durum_sil(yerel_id)
    telegram_bot.haber_onayina_sun(haber_id)
    return haber_id
