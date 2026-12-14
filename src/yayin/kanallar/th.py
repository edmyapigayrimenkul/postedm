"""Threads: her zaman 4:5; tek görsel ise tek gönderi, çok parçalı ise zincir (kök gönderi + yanıtlar)."""

from __future__ import annotations

import logging

from ... import generate_text, instagram, make_image, threads, upload_image
from ..baglam import YayinBaglami
from ..ilerleme import Ilerleme
from ..sonuc import BILGI, HATA, YAYINDA, KanalSonucu

log = logging.getLogger(__name__)

KANAL = "threads"


def _threads_gorselleri(b: YayinBaglami) -> list:
    """Threads için 4:5 görseller: detay'daki hazır adresler → reels için yeniden çizim → yerel dosyaları 4:5 kırp → CDN adresleri."""
    from pathlib import Path
    threads_urller = None
    if b.detay and isinstance(b.detay, dict) and b.detay.get("slayt_4x5_urlleri"):
        threads_urller = b.detay["slayt_4x5_urlleri"]

    if not threads_urller and (b.reels_modu or b.tur == "reels") and b.detay:
        try:
            from PIL import Image
            onayli_9_16_var = False
            if b.slayt_yollari and Path(b.slayt_yollari[0]).exists():
                with Image.open(b.slayt_yollari[0]) as im_kontrol:
                    onayli_9_16_var = im_kontrol.size == (1080, 1920)
            fmt = str(b.detay.get("format_turu") or b.detay.get("format") or b.detay.get("bicim") or "").lower()
            if fmt in ("dailybrief", "haber", "haber_dailybrief", "b5") and onayli_9_16_var:
                besleme_slaytlar = None  # Alttaki adım onaylı 9:16 haber karelerini merkezden 4:5 kırpar
            elif fmt in ("dailybrief", "haber", "haber_dailybrief", "b5"):
                from src import yeni_formatlar
                besleme_slaytlar = yeni_formatlar.slaytlari_uret(
                    b.detay, cikti_onek=f"threads_4x5_{b.ref_id}", format_turu="dailybrief", olcu="besleme"
                )
            elif fmt in ("nedir_dogrusu", "vaka", "net_cevap", "sozluk"):
                from src import yeni_formatlar
                besleme_slaytlar = yeni_formatlar.slaytlari_uret(
                    b.detay, cikti_onek=f"threads_4x5_{b.ref_id}", format_turu=fmt, olcu="besleme"
                )
            else:
                besleme_slaytlar = make_image.otorite_gonderi_slaytlari_uret(
                    b.detay, cikti_onek=f"threads_4x5_{b.ref_id}", olcu="besleme"
                )
            if besleme_slaytlar:
                threads_urller = upload_image.coklu_gorsel_yukle([str(p) for p in besleme_slaytlar])
                log.info("Threads için native 4:5 slaytlar üretildi ve yüklendi (%d adet)", len(threads_urller))
        except Exception as b_err:  # noqa: BLE001
            log.warning("Threads native 4:5 slayt üretim hatası: %s", b_err)

    if not threads_urller and b.slayt_yollari and any(Path(p).exists() for p in b.slayt_yollari):
        try:
            ham = instagram.gorselleri_4_5_yap(b.slayt_yollari) or []
            yuklenen = []
            for idx, u in enumerate(ham):
                if isinstance(u, str) and u.startswith("http"):
                    yuklenen.append(u)
                    continue
                yerel = str(u)
                public_aday = str(b.public_urller[idx]) if idx < len(b.public_urller) else ""
                eslesiyor = idx < len(b.slayt_yollari) and str(b.slayt_yollari[idx]) == yerel
                if eslesiyor and public_aday.startswith("http"):
                    yuklenen.append(public_aday)
                elif Path(yerel).exists():
                    cdn_url = upload_image.gorsel_yukle(yerel)
                    if isinstance(cdn_url, str) and cdn_url.startswith("http"):
                        yuklenen.append(cdn_url)
                    else:
                        yuklenen.append(yerel)
                else:
                    yuklenen.append(yerel)
            if yuklenen and all(isinstance(u, str) and u.startswith("http") for u in yuklenen):
                threads_urller = yuklenen
            elif yuklenen:
                log.warning("Threads 4:5 görseller HTTP URL'ye çözülemedi, public_urller kullanılacak")
        except Exception as c_err:  # noqa: BLE001
            log.warning("Threads yerel dosya 4:5 kırpma hatası: %s", c_err)

    if not threads_urller:
        threads_urller = b.public_urller
    return threads_urller


def _metin(b: YayinBaglami) -> str:
    th_metin = (
        (b.detay.get("caption_threads") if isinstance(b.detay, dict) and b.detay.get("caption_threads") else "")
        or (b.haber.get("threads_metin") if b.haber and b.haber_mi() else "")
        or b.caption
    )
    soru = (
        b.detay.get("etkilesim_sorusu")
        if isinstance(b.detay, dict) and str(b.detay.get("format_turu") or "").lower() not in ("sozluk", "sozluk_uret")
        else None
    )
    ek_kw = {"etkilesim_sorusu": soru} if soru else {}
    return generate_text.caption_zenginlestir(
        th_metin,
        kategori_kodu=b.haber.get("kategori") if b.haber else None,
        platform="threads",
        manset=b.baslik,
        **ek_kw,
    )


def _hatayi_isle(s: KanalSonucu, ek_hata: str = "") -> None:
    """Süresi dolmuş Threads jetonunda diğer kanalları bozmadan atlar; diğer durumlarda HATA yazar."""
    neden = (threads.son_hata_nedeni(temizle=True) if hasattr(threads, "son_hata_nedeni") else "") or ek_hata
    jeton_bitti = (
        (hasattr(threads, "jeton_suresi_doldu_mu") and threads.jeton_suresi_doldu_mu(neden))
        or "Session has expired" in neden
        or "Error validating access token" in neden
    )
    if jeton_bitti:
        log.warning("Threads erişim jetonunun süresi dolmuş; diğer kanalları bozmadan atlanıyor: %s", neden)
        s.ekle("🧵 <b>Threads:</b> ⏭️ Atlandı (Jeton yenilenmeli)", BILGI)
        s.etiket = "⏭️ Jeton Yenilenmeli"
        return
    metin = f"🧵 <b>Threads:</b> Hata ({ek_hata}) ✗" if ek_hata else "🧵 <b>Threads:</b> Hata oluştu ✗"
    s.ekle(metin, HATA)


def yayinla(b: YayinBaglami, ilerleme: Ilerleme) -> KanalSonucu:
    ilerleme.bildir(KANAL, "⏳ Yükleniyor...")
    s = KanalSonucu(KANAL, etiket="❌ Hata")
    try:
        if hasattr(threads, "_hata_notu_temizle"):
            threads._hata_notu_temizle()
        threads_urller = _threads_gorselleri(b)

        th_tek = (len(threads_urller) <= 1) if threads_urller else b.tek_sayfa
        if th_tek:
            t_id = threads.paylas(_metin(b), [threads_urller[0]] if threads_urller else None)
            s.kimlik = t_id
            if t_id:
                s.ekle("🧵 <b>Threads (Tekil Görsel):</b> 4:5 paylaşıldı ✓", YAYINDA)
            else:
                _hatayi_isle(s)
        else:
            sayfalar = threads.metinleri_slaytlara_dagit(
                b.haber if b.haber_mi() else {"manset": b.baslik, "spot": b.caption}, threads_urller)
            if len(sayfalar) > 1:
                zincir = threads.zincir_paylas_sonuc(sayfalar)
                t_id = zincir["kok_id"]
                s.kimlik = t_id
                if t_id and not zincir["eksik"]:
                    s.ekle(f"🧵 <b>Threads:</b> {zincir['yayinlanan']} parçalı 4:5 zincir paylaşıldı ✓", YAYINDA)
                elif t_id:
                    # Planlanan sayı değil, gerçekten yayınlanan sayı raporlanır
                    eksik = ", ".join(str(n) for n in zincir["eksik"])
                    s.ekle(
                        f"🧵 <b>Threads:</b> zincir EKSİK — {zincir['yayinlanan']}/{zincir['toplam']} parça "
                        f"yayında, {eksik}. parça yayınlanamadı ✗", HATA
                    )
                else:
                    _hatayi_isle(s)
            else:
                t_id = threads.paylas(_metin(b), threads_urller)
                s.kimlik = t_id
                if t_id:
                    s.ekle("🧵 <b>Threads:</b> 4:5 paylaşıldı ✓", YAYINDA)
                else:
                    _hatayi_isle(s)
    except Exception as yayin_hatasi:  # noqa: BLE001
        log.warning("Threads yayını hatası: %s", yayin_hatasi)
        _hatayi_isle(s, ek_hata=str(yayin_hatasi))
    if s.kimlik:
        s.etiket = "✅ Yayında"
    ilerleme.bildir(KANAL, s.etiket, increment=True)
    return s
