"""
src/yeni_formatlar.py — EDM 4 Temel Format Görsel Motoru
1. EDM EMLAK SÖZLÜĞÜ (Kireç Bej Zemin, Dev Fraunces Kelime, Kitap Filigranı, Tırnaklı Hukuki Tanım)
2. NEDİR DOĞRUSU? (Mürekkep üst: yanlış inanış, Kağıt alt: doğrusu) + adım slaytları + kapanış
3. ÖRNEK OLAY (Siyah Editoryal Zemin, Fraunces Manşet, Kanuna Göre Sonuç, Alta Dayalı Ders Kartı) + adım slaytları + kapanış
4. NET CEVAP (Kağıt zemin; cevap sayfanın en büyük yazısı) + adım slaytları + kapanış

Sözlük tek kare kalır; diğer üçü 2026-09-24'ten beri çok slaytlıdır — tek kareler
her kanalda en düşük erişimdeydi. Zorunlu alan yoksa üretim durur (EksikIcerik);
koddaki genel cümleyle doldurulmaz.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config, make_image

log = logging.getLogger(__name__)

GENISLIK = 1080
YUKSEKLIK = 1350

# Renk Paleti
RENK_MUREKKEP = (18, 19, 22)
RENK_BEYAZ = (255, 255, 255)
RENK_LOGO_KIRMIZI = (196, 3, 15)
RENK_KIREC_BEJ = (235, 235, 231)
RENK_KIREC_KUTU = (226, 226, 221)
RENK_KIREC_BORDER = (212, 212, 206)
RENK_KURSUN = (138, 139, 143)
RENK_CIZGI_ACIK = (220, 220, 216)
RENK_CIZGI_KOYU = (45, 48, 56)
# Alt bilgi kartı: eskiden amber (#EBAF37) — marka dışıydı. Çubuk kırmızı, etiket kireç.
RENK_KART_CUBUK = (240, 0, 13)
RENK_KART_ETIKET = (228, 228, 225)

FONT_FRAUNCES = config.yol_al("assets/fonts/Fraunces.ttf")
FONT_SANS_BOLD = make_image.FONT_SANS_BOLD      # IBM Plex Sans (make_image'daki gerekçe)
FONT_SANS_MEDIUM = make_image.FONT_SANS_MEDIUM
FONT_MONO = config.yol_al("assets/fonts/IBMPlexMono.ttf")
FONT_MONO_BOLD = config.yol_al("assets/fonts/IBMPlexMono-Bold.ttf")


# Hata sınıfları temel çizim modülünde tanımlı: B1/haber çizicileri de aynı
# sınıfı fırlatır ve telegram_bot'taki tek yakalama hepsini kapsar.
EksikIcerik = make_image.EksikIcerik
TasmaHatasi = make_image.TasmaHatasi


_OLCUM = ImageDraw.Draw(Image.new("RGB", (10, 10)))


_GENISLIK_ONBELLEK: Dict[Tuple[str, int, str], int] = {}


def _satir_genisligi(metin: str, font: ImageFont.FreeTypeFont) -> int:
    """Metnin piksel genişliği. Önbellekli: dengeli kırma aynı parçaları onlarca kez ölçer (font nesnesi her çağrıda
    yeniden yüklendiği için anahtar yol + punto + metindir)."""
    anahtar = (str(getattr(font, "path", "")), int(getattr(font, "size", 0)), metin)
    genislik = _GENISLIK_ONBELLEK.get(anahtar)
    if genislik is None:
        if len(_GENISLIK_ONBELLEK) > 200_000:
            _GENISLIK_ONBELLEK.clear()
        genislik = _OLCUM.textbbox((0, 0), metin, font=font)[2]
        _GENISLIK_ONBELLEK[anahtar] = genislik
    return genislik


# Sözlük kartında kısa içerik yazıyı BÜYÜTÜR (2026-10-09, kullanıcı: "kısa kelimeleri büyütebilirsin"): kısa tanımlı
# kartlarda tanım ile kutu arasında büyük boşluk kalıyordu. (tanım punto, madde punto) basamakları büyükten küçüğe;
# ilk SIĞAN seçilir. Hiçbiri sığmazsa (yoğun kart) eski çözüm (tanım ≤44, madde ≤30) çalışır: yoğun kartlar DEĞİŞMEZ.
# Basamaklar tanım/madde oranını ~1,5'te tutar (44/30 ile aynı hiyerarşi).
SOZLUK_BUYUME_BASAMAKLARI: Tuple[Tuple[int, int], ...] = ((60, 40), (56, 38), (52, 35), (48, 33), (46, 31))

_SARMA_ONBELLEK: Dict[Tuple[str, str, int, int, int], List[str]] = {}


def _girintili_sar(
    metin: str,
    font: ImageFont.FreeTypeFont,
    genislik: int,
    girinti: int = 0,
    kelime_bol: bool = False,
) -> List[str]:
    """Ortak satır kırıcı. İlk satır girintiyle sığmazsa
    bütün satırlar girinti kadar dar kırılır — girinti hiçbir zaman taşma yaratmaz.

    Sonuç önbelleğe alınır: yerleşim çözücü aynı metni onlarca punto/alan
    birleşiminde dener (uzun tanımda önbelleksiz 11 sn sürüyordu)."""
    anahtar = (metin or "", str(getattr(font, "path", "")), int(getattr(font, "size", 0)), genislik, girinti, kelime_bol)
    if anahtar in _SARMA_ONBELLEK:
        return list(_SARMA_ONBELLEK[anahtar])
    satirlar = make_image._metin_sar(metin or "", font, genislik, _OLCUM, kelime_bol=kelime_bol)
    if girinti and satirlar and _satir_genisligi(satirlar[0], font) + girinti > genislik:
        satirlar = make_image._metin_sar(metin or "", font, genislik - girinti, _OLCUM, kelime_bol=kelime_bol)
    if len(_SARMA_ONBELLEK) > 4000:
        _SARMA_ONBELLEK.clear()
    _SARMA_ONBELLEK[anahtar] = satirlar
    return list(satirlar)


def _birimlere_ayir(metin: str) -> List[str]:
    """Kelimeleri, `make_image._metin_sar`ın yapışkanlık kurallarına uyarak BÖLÜNMEZ birimlere toplar: rakam + büyüklük
    (bin, milyon) + para simgesi birlikte; unvan/ön ek (md., no., 14.) sonraki kelimeyle birlikte kalır."""
    kelimeler = make_image._temizle_tipografi(metin)[:make_image.AZAMI_SARILACAK].split()
    birimler: List[List[str]] = []
    for i, k in enumerate(kelimeler):
        onceki = birimler[-1] if birimler else None
        yapis_onceye = False
        if onceki:
            son_kelime = onceki[-1]
            if make_image._is_para_birimi(k):
                # rakam ya da "rakam büyüklük" zinciri para simgesinden kopmaz
                yapis_onceye = make_image._is_sayi(son_kelime) or (
                    son_kelime.lower().strip("*") in make_image.BUYUKLUK_KELIMELERI
                    and len(onceki) >= 2 and make_image._is_sayi(onceki[-2])
                )
            elif k.lower().strip("*") in make_image.BUYUKLUK_KELIMELERI:
                yapis_onceye = make_image._is_sayi(son_kelime)
            if not yapis_onceye and make_image._is_unvan_veya_on_ek(son_kelime):
                yapis_onceye = True            # önceki birim unvan/ön ek ile bitiyor: bu kelime onunla kalır
        if yapis_onceye:
            onceki.append(k)
        else:
            birimler.append([k])
    return [" ".join(b) for b in birimler]


# Son satırda tek birim kalırsa (dul satır) maliyete eklenir; eşit dağılımın doğal maliyetinden her zaman büyük.
_DUL_SATIR_CEZASI = 10 ** 9


def _en_esit_kir(birimler: List[str], font: ImageFont.FreeTypeFont, genislik: int, girinti: int, n: int) -> Optional[List[str]]:
    """Birimleri TAM `n` satıra, satır boşluklarının kareleri toplamı en küçük olacak biçimde dağıtır (dinamik
    programlama). Son satır daha az cezalıdır (kısa bitmesi doğal) ama tek birimle bitemez; mümkün değilse en iyisi
    seçilir. İlk satırın payı `girinti` kadar dardır (başındaki tırnak işareti). Sığmayan birim varsa None."""
    m = len(birimler)
    if m < n:
        return None
    genlik: Dict[Tuple[int, int], int] = {}

    def gen(i: int, j: int) -> int:
        anahtar = (i, j)
        if anahtar not in genlik:
            genlik[anahtar] = _satir_genisligi(" ".join(birimler[i:j]), font)
        return genlik[anahtar]

    def limit(k: int) -> int:
        return genislik - girinti if (k == 0 and girinti) else genislik

    SONSUZ = float("inf")
    en_iyi = [[SONSUZ] * (m + 1) for _ in range(n + 1)]
    secim = [[-1] * (m + 1) for _ in range(n + 1)]
    en_iyi[n][m] = 0
    for k in range(n - 1, -1, -1):
        son_satir = k == n - 1
        for i in range(m - 1, -1, -1):
            for j in range(i + 1, m + 1):
                g = gen(i, j)
                if g > limit(k):
                    break                        # birim eklemek yalnız genişletir
                if son_satir and j != m:
                    continue                     # son satır kalan her şeyi taşır
                if not son_satir and j == m:
                    continue                     # satır kaldı ama birim bitti: tam n satır istenir
                bos = limit(k) - g
                maliyet = bos * bos * (0.3 if son_satir else 1.0)
                if son_satir and j - i == 1 and n >= 2:
                    maliyet += _DUL_SATIR_CEZASI
                toplam = maliyet + en_iyi[k + 1][j]
                if toplam < en_iyi[k][i]:
                    en_iyi[k][i] = toplam
                    secim[k][i] = j
    if en_iyi[0][0] == SONSUZ:
        return None
    satirlar: List[str] = []
    i = 0
    for k in range(n):
        j = secim[k][i]
        satirlar.append(" ".join(birimler[i:j]))
        i = j
    return satirlar


def _dengeli_sar(
    metin: str,
    font: ImageFont.FreeTypeFont,
    genislik: int,
    girinti: int = 0,
    kelime_bol: bool = False,
) -> List[str]:
    """Satırları, satır sayısını ARTIRMADAN olabildiğince eşit uzunlukta kırar ve son satıra tek kelime bırakmaz.

    NİYE (2026-10-09 incelemesi): açgözlü kırma satırı sonuna kadar doldurur ve son satıra tek bir kelime kalır
    ("…depozito / denir."); 34 sözlük tanımının 10'unda vardı. İlk çözüm "satır sayısını koruyan en dar genişlik"ti
    ama uzun bir son kelimede (ör. "beyannamedir.") işe yaramadı ve GitHub'ın Linux ortamında (HarfBuzz yerleşimi,
    kerning farkı) aynı kart yine dul satır verdi. Şimdi satır sayısı açgözlü kırmanınkiyle aynı tutulur (yükseklik
    ve boyut seçimi değişmez) ve satırlar `_en_esit_kir` ile en eşit biçimde dağıtılır; hiçbir satır alandan taşmaz."""
    tam = _girintili_sar(metin, font, genislik, girinti, kelime_bol=kelime_bol)
    n = len(tam)
    if n < 2:
        return tam
    dengeli = _en_esit_kir(_birimlere_ayir(metin), font, genislik, girinti, n)
    return dengeli if dengeli is not None else tam


def _sigdir(
    metin: str,
    font_yolu: Path,
    puntolar: Any,
    genislik: int,
    azami_yukseklik: int,
    satir_carpani: float = 1.36,
    girinti_carpani: float = 0.0,
    azami_satir: Optional[int] = None,
    kelime_bol: bool = False,
    dengeli: bool = False,
) -> Optional[Tuple[ImageFont.FreeTypeFont, List[str], int, int]]:
    """Metni verilen alana sığan en büyük puntoyla kırar.
    `dengeli`: boyut seçildikten sonra satırlar aynı satır sayısıyla eşitlenir (bkz. `_dengeli_sar`).
    Döner: (font, satırlar, satır yüksekliği, girinti) ya da sığmıyorsa None."""
    for punto in puntolar:
        font = make_image._font_yukle(font_yolu, punto)
        girinti = int(punto * girinti_carpani)
        satirlar = _girintili_sar(metin, font, genislik, girinti, kelime_bol=kelime_bol)
        satir_h = int(punto * satir_carpani)
        if len(satirlar) * satir_h <= azami_yukseklik and (azami_satir is None or len(satirlar) <= azami_satir):
            if not satirlar:
                return font, satirlar, satir_h, 0
            if dengeli:
                satirlar = _dengeli_sar(metin, font, genislik, girinti, kelime_bol=kelime_bol)
            ilk_max = genislik - girinti if girinti else genislik
            if _satir_genisligi(satirlar[0], font) <= ilk_max and all(_satir_genisligi(s, font) <= genislik for s in satirlar[1:]):
                ilk_sigdi = not girinti or _satir_genisligi(satirlar[0], font) + girinti <= genislik
                return font, satirlar, satir_h, (girinti if ilk_sigdi else 0)
    return None


def _madde_girintisi(punto: int) -> int:
    """Kutudaki "—" işaretinden sonra metnin başladığı uzaklık (px). 30 puntoya kadar eskisi gibi 30; daha büyük
    puntoda çizgi de genişler ve sabit 30 px metne yapışırdı (2026-10-09 yazı büyütmede görüldü)."""
    return 30 if punto <= 30 else punto + 4


def _etiket_puntosu(madde_puntosu: int) -> int:
    """Kutu başlığı ("BİLİNMESİ GEREKENLER:") madde yazısı büyüdükçe orantılı büyür; 30 puntoya kadar eski 20."""
    return 20 if madde_puntosu <= 30 else 22 if madde_puntosu < 36 else 24


def _madde_listesi(ham: Any) -> List[str]:
    """Sözlük "önem" maddeleri: liste ya da tek metin. Metin olduğu gibi kalır —
    eskiden "Başlık: açıklama" maddesinin başlığı atılıyordu, bu da içerik kaybıydı."""
    if ham is None:
        return []
    ogeler = ham if isinstance(ham, (list, tuple)) else [ham]
    sonuc = []
    for m in ogeler:
        if m is None:
            continue
        if isinstance(m, dict):
            metin = ": ".join(str(m.get(k)).strip() for k in ("baslik", "aciklama") if m.get(k))
        else:
            metin = str(m)
        metin = metin.strip()
        if metin:
            sonuc.append(metin)
    return sonuc

KATEGORI_HARITASI = {
    "S1": "TAPU & HUKUK",
    "S2": "KİRACI & EV SAHİBİ",
    "S3": "ARSA & İMAR",
    "S4": "RAKAM & BÖLGE",          # ICERIK-SISTEMI.md §3
    "S5": "FİNANS & KREDİ",         # konu_bankasi.yaml: bankacılık, finans
    "TAPU_VE_HUKUK": "TAPU & HUKUK",
    # Prompt'ların istediği kodlar (generate_text şemaları). 2026-10-07'ye kadar
    # dördü haritada yoktu ve rozete "_" atılarak Türkçe karaktersiz basılıyordu:
    # "SEKTOREL HABER VE ANALIZ", "EV SAHIBI VE KIRACI" (kayıtlı içeriğin yarısı).
    "EV_SAHIBI_VE_KIRACI": "KİRACI & EV SAHİBİ",
    "YATIRIM_VE_PIYASA": "YATIRIM & PİYASA",
    "ARSA_IMAR_VE_TINY_HOUSE": "ARSA & İMAR",
    "SEKTOREL_HABER_VE_ANALIZ": "SEKTÖR GÜNDEMİ",
    "KIRACI_VE_EV_SAHIBI": "KİRACI & EV SAHİBİ",
    "ARSA_VE_IMAR": "ARSA & İMAR",
    "FINANS_VE_BANKACILIK": "FİNANS & BANKACILIK",
    "FINANS_VE_KREDI": "FİNANS & KREDİ",
    "PIYASA_VE_YATIRIM": "PİYASA & YATIRIM",
    "HUKUK": "TAPU & HUKUK",
    "KİRA": "KİRA & ENFLASYON",
    "KIRA": "KİRA & ENFLASYON",
    "ARSA": "ARSA & İMAR",
    "TAPU": "TAPU & HUKUK",
    "IMAR": "ARSA & İMAR",
    "İMAR": "ARSA & İMAR",
    "IMAR_VE_PARSEL": "İMAR & PARSELASYON",
    "KENTSEL_DONUSUM": "KENTSEL DÖNÜŞÜM",
    "MIRAS_VE_INTIKAL": "MİRAS & İNTİKAL",
    "TARLA_VE_TINYHOUSE": "TARLA & TİNY HOUSE",
    "KIRA_VE_TAHLIYE": "KİRA & TAHLİYE",
    "KAMULASTIRMA": "KAMULAŞTIRMA",
    "RUHSAT_VE_PROJE": "RUHSAT & PROJE",
    "YATIRIM_VE_DEGERLEME": "YATIRIM & DEĞERLEME",
    "VERGI_VE_HARC": "VERGİ & HARÇ",
    "TARIM_VE_ARAZI": "TARIM & ARAZİ",
    "SEKTOR_GUNDEMI": "SEKTÖR GÜNDEMİ",
}


def rozet_okunur_mu(metin: Any) -> bool:
    """Model rozet metnini bazen kelime ortasında harf büyüklüğü bozuk yazıyor
    (#259: "NE YAPMalisiniz"). Büyütmek düzeltmez — "ı" yerine "i" yazılmış,
    sonuç "YAPMALİSİNİZ" olur. Böyle metin rozete basılmaz, yedeğe düşülür."""
    m = str(metin or "").strip()
    return bool(m) and not re.search(r"[A-ZÇĞİÖŞÜ]{2,}[a-zçğıöşü]", m)


_FORMAT_ONEK_RE = re.compile(
    r"^\s*(?:NED[İI]R\s+DO[ĞG]RUSU\??|NET\s+CEVAP(?:\s+REHBER[İI])?|"
    r"EMLAK\s+S[ÖO]ZL[ÜU][ĞG][ÜU]|[ÖO]RNEK\s+OLAY|EDM\s+ANAL[İI]Z|HUKUK\s+REHBER[İI])\s*//\s*",
    re.IGNORECASE,
)


def kategori_temizle(kat: Optional[str]) -> str:
    if not kat:
        return "GAYRİMENKUL & HUKUK"
    k = str(kat).strip()
    while True:
        yeni_k = _FORMAT_ONEK_RE.sub("", k).strip()
        if yeni_k == k:
            break
        k = yeni_k
    if not k:
        return "GAYRİMENKUL & HUKUK"
    k_up = k.upper()
    k_tr = make_image.tr_buyuk(k)
    if k_up in KATEGORI_HARITASI:
        return KATEGORI_HARITASI[k_up]
    if k_tr in KATEGORI_HARITASI:
        return KATEGORI_HARITASI[k_tr]
    for code in ("S1", "S2", "S3", "S4", "S5"):
        if k_up == code or k_up.startswith(f"{code}-") or k_up.startswith(f"{code}_") or k_up.startswith(f"{code} "):
            return KATEGORI_HARITASI[code]
    # Boşluksuz kod ("KREDI-01", "Trakya-TicariKira-01", "YENI_KOD") rozete iç
    # kimlik olarak sızıyordu (#341 kapağında "S5-004"). Tanınmayan kod basılmaz.
    if " " not in k and ("_" in k or re.search(r"\d", k)):
        log.warning("Tanınmayan kategori kodu rozete basılmadı: %s", k)
        return "GAYRİMENKUL REHBERİ"
    temiz = k.replace("_", " ").strip()
    return temiz if temiz else "GAYRİMENKUL & HUKUK"


def _vaka_etiketi_temizle(vaka_kodu: Optional[str], yedek: Optional[str] = None) -> str:
    """'01 / ÖRNEK OLAY' veya 'ÖRNEK OLAY // 01' gibi girdilerde mükerrer 'ÖRNEK OLAY' tekrarını önler."""
    ham = _FORMAT_ONEK_RE.sub("", str(vaka_kodu or "")).strip()
    # "01 / ÖRNEK OLAY" -> "DOSYA 01" ya da varsa anlamlı yedek kategori
    temiz = re.sub(r"\s*[/\-|]+\s*[ÖO]RNEK\s+OLAY\s*$", "", ham, flags=re.IGNORECASE).strip()
    temiz = re.sub(r"^\s*[ÖO]RNEK\s+OLAY\s*[/\-|]+\s*", "", temiz, flags=re.IGNORECASE).strip()
    if re.fullmatch(r"[ÖO]RNEK\s+OLAY", temiz, flags=re.IGNORECASE):
        temiz = ""
    if re.fullmatch(r"\d{1,3}", temiz):
        yedek_temiz = kategori_temizle(yedek) if yedek else ""
        if yedek_temiz and yedek_temiz not in ("GAYRİMENKUL & HUKUK", "GAYRİMENKUL REHBERİ"):
            return f"{temiz} / {make_image.tr_buyuk(yedek_temiz)}"
        return f"DOSYA {temiz}"
    if not temiz:
        return make_image.tr_buyuk(kategori_temizle(yedek))
    return make_image.tr_buyuk(kategori_temizle(temiz) if ("_" in temiz or re.fullmatch(r"[A-Za-z0-9_-]+", temiz)) else temiz)


# =============================================================================
# 1. FORMAT: EDM GAYRİMENKUL SÖZLÜĞÜ
# =============================================================================
def ciz_buyuk_sozluk_filigran_vector(
    draw_target: ImageDraw.ImageDraw,
    cx: int = 320,
    cy: int = 310,
    w: int = 520,
    h: int = 350,
    alpha: int = 23,
) -> None:
    """Çok daha büyük (w=520, h=350), kelimelerin ve kategorinin arkasına zarifçe taşan mimari açık kitap filigranı."""
    renk = (18, 19, 22, alpha)
    hw = w // 2
    hh = h // 2
    sol_pts = [(cx - 8, cy - hh + 24), (cx - hw, cy - hh + 4), (cx - hw, cy + hh - 20), (cx - 8, cy + hh + 4)]
    sag_pts = [(cx + 8, cy - hh + 24), (cx + hw, cy - hh + 4), (cx + hw, cy + hh - 20), (cx + 8, cy + hh + 4)]
    draw_target.polygon(sol_pts, outline=renk, width=5)
    draw_target.polygon(sag_pts, outline=renk, width=5)
    draw_target.line([(cx, cy - hh + 20), (cx, cy + hh + 10)], fill=renk, width=6)

    for dy in np.linspace(-hh + 65, hh - 65, 5):
        int_dy = int(dy)
        draw_target.line([(cx - hw + 38, cy + int_dy - 4), (cx - 36, cy + int_dy + 2)], fill=renk, width=3)
        draw_target.line([(cx + 36, cy + int_dy + 2), (cx + hw - 38, cy + int_dy - 4)], fill=renk, width=3)

    ribbon_pts = [(cx - 7, cy + hh + 4), (cx + 7, cy + hh + 4), (cx + 6, cy + hh + 44), (cx, cy + hh + 34), (cx - 6, cy + hh + 44)]
    draw_target.polygon(ribbon_pts, fill=(196, 3, 15, int(alpha * 1.8)))


def sozluk_kutu_etiketi(kategori_kodu: Any) -> str:
    """Kutunun başlığı okuyan kitleye göre: kiracı/ev sahibi konusunda "YATIRIMCI İÇİN ÖNEMİ" yazması
    kartı yanlış kitleye hitap ediyordu (tahliye taahhütnamesi, 2026-10-07 incelemesi)."""
    kod = str(kategori_kodu or "").upper()
    if any(a in kod for a in ("KIRA", "KIRACI", "EV_SAHIBI", "TAHLIYE")):
        return "KİRACI VE EV SAHİBİ İÇİN:"
    if any(a in kod for a in ("YATIRIM", "FINANS", "KREDI", "BANKA", "PIYASA")):
        return "YATIRIMCI İÇİN ÖNEMİ:"
    return "BİLİNMESİ GEREKENLER:"


def uret_sozluk(
    cikti_yolu: Path,
    terim: str,
    kategori: str,
    tanim_metni: str,
    puf_maddeleri: Any,
    sayfa_no: str = "SÖZLÜK // 01",
    kutu_etiketi: Optional[str] = None,
) -> Path:
    """Emlak Sözlüğü kartı: terim (kahraman), tanım, alta dayalı "önemi" kutusu.

    Ayrım çizgisi arkadaki açık kitap filigranının sayfa alt hizasında SABİTTİR (y=510, Zilyetlikle Tescil hizası).
    Tek satırlık terimler enine sığdıkça büyür (160 pt tavan).
    İki satırlık terimler ~112-144 pt aralığında kalır (minimum punto tabanı).
    """
    canvas = Image.new("RGB", (GENISLIK, YUKSEKLIK), RENK_KIREC_BEJ)
    canvas = make_image._filigran_uygula(canvas, acik_zemin=True)

    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]
    alt_y = yer["alt_bar"]
    ust_sinir = ku + 80

    # Story vs Besleme dikey ofset uyumu (beslemede ku=62, story'de ku=300)
    ku_ofset = ku - 62
    sabit_cizgi_y = 510 + ku_ofset
    filigran_cy = 330 + ku_ofset

    # 1. Kutu ölçüleri (Bilinmesi Gerekenler / Önemi kutusu)
    maddeler = _madde_listesi(puf_maddeleri)

    def kutu_olc(punto: int):
        font = make_image._font_yukle(FONT_SANS_MEDIUM, punto)
        satir_h = int(punto * 1.36)
        bloklar = [_dengeli_sar(m, font, kullanilabilir_w - 56 - _madde_girintisi(punto)) for m in maddeler]
        yukseklik = (52 + sum(len(b) for b in bloklar) * satir_h + (len(bloklar) - 1) * 12 + 24) if maddeler else 0
        return font, bloklar, satir_h, yukseklik

    # 2. Terim Boyutlandırma ve Satır Düzeni
    # Kullanıcı kuralı (2026-10-08):
    # - Kelime tek satırsa ve enine sığıyorsa font büyüsün (160 -> 116 pt)
    # - Tek satıra sığmıyorsa 2 satırda büyük punto (144 -> 112 pt)
    # - Minimum font boyutu Zilyetlikle Tescil seviyesi (≥112 pt)
    # - Sabotaj / aşırı uzun metin fallback'i (asla patlamaz)
    terim_sonuc = _sigdir(terim, FONT_FRAUNCES, range(160, 115, -2), kullanilabilir_w, 10_000, 1.15, azami_satir=1)
    if not terim_sonuc:
        terim_sonuc = _sigdir(terim, FONT_FRAUNCES, range(144, 111, -2), kullanilabilir_w, 10_000, 1.15, azami_satir=2)
    if not terim_sonuc:
        # Fallback 1: 3 satır veya 110..89 pt aralığı
        terim_sonuc = _sigdir(terim, FONT_FRAUNCES, range(110, 89, -2), kullanilabilir_w, 10_000, 1.15, azami_satir=3)
    if not terim_sonuc:
        # Fallback 2: Son çare sabotaj koruması (kelime bölerek çöküşü önle)
        terim_sonuc = _sigdir(terim, FONT_FRAUNCES, range(88, 47, -4), kullanilabilir_w, 10_000, 1.15, azami_satir=3, kelime_bol=True)
    if not terim_sonuc:
        raise TasmaHatasi(f"Terim hiçbir şekilde sığmadı: {terim}")

    f_terim, terim_satirlar, terim_h, _ = terim_sonuc

    # 3. Tanım ve Kutu Çözümü
    label_y = sabit_cizgi_y + 34
    tanim_ust = label_y + 36

    cozum = None
    for tanim_p, puf_p in SOZLUK_BUYUME_BASAMAKLARI:
        f_puf, puf_bloklar, puf_h, h_kutu = kutu_olc(puf_p)
        kutu_y = alt_y - 26 - h_kutu
        tanim_alt = (kutu_y - 28) if h_kutu else (alt_y - 40)
        tanim_sonuc = _sigdir(tanim_metni, FONT_SANS_MEDIUM, [tanim_p], kullanilabilir_w,
                              tanim_alt - tanim_ust, 1.38, girinti_carpani=1.6, dengeli=True)
        if tanim_sonuc:
            cozum = (f_puf, puf_bloklar, puf_h, h_kutu, kutu_y, tanim_sonuc, tanim_alt)
            break

    for puf_p in (30, 28, 26, 24) if cozum is None else ():
        f_puf, puf_bloklar, puf_h, h_kutu = kutu_olc(puf_p)
        kutu_y = alt_y - 26 - h_kutu
        tanim_alt = (kutu_y - 28) if h_kutu else (alt_y - 40)
        h_tanim_avail = tanim_alt - tanim_ust

        for tanim_p in (44, 40, 36, 34, 32, 30, 28):
            tanim_sonuc = _sigdir(tanim_metni, FONT_SANS_MEDIUM, [tanim_p], kullanilabilir_w,
                                  h_tanim_avail, 1.38, girinti_carpani=1.6, dengeli=True)
            if tanim_sonuc:
                cozum = (f_puf, puf_bloklar, puf_h, h_kutu, kutu_y, tanim_sonuc, tanim_alt)
                break
        if cozum:
            break

    if cozum is None:
        # Son şans tanım: daha küçük punto ve gerekirse kelime bölme (sabotaj koruması)
        f_puf, puf_bloklar, puf_h, h_kutu = kutu_olc(24)
        kutu_y = alt_y - 26 - h_kutu
        tanim_alt = (kutu_y - 28) if h_kutu else (alt_y - 40)
        h_tanim_avail = tanim_alt - tanim_ust
        tanim_sonuc = _sigdir(tanim_metni, FONT_SANS_MEDIUM, range(26, 17, -2), kullanilabilir_w,
                              h_tanim_avail, 1.38, girinti_carpani=1.6, kelime_bol=True, dengeli=True)
        if tanim_sonuc:
            cozum = (f_puf, puf_bloklar, puf_h, h_kutu, kutu_y, tanim_sonuc, tanim_alt)

    if cozum is None:
        raise TasmaHatasi(
            f"Sözlük kartına sığmadı: terim {len(terim)}, tanım {len(tanim_metni or '')} karakter, "
            f"{len(maddeler)} madde ({sum(len(m) for m in maddeler)} karakter)"
        )

    f_puf, puf_bloklar, puf_h, h_kutu, kutu_y, tanim_sonuc, tanim_alt = cozum
    f_tanim, tanim_satirlar, tanim_h, girinti = tanim_sonuc
    f_tanim_punto = f_tanim.size

    # Header
    kat_temiz = kategori_temizle(kategori)
    draw_init = ImageDraw.Draw(canvas)
    logo_x = GENISLIK - kenar - 285
    make_image._rozet_ciz(draw_init, kenar, ku, make_image._rozet_kirp(f"EMLAK SÖZLÜĞÜ // {make_image.tr_buyuk(kat_temiz)}", 44),
                          bg_color=RENK_MUREKKEP, fg_color=RENK_BEYAZ, font_boyut=20, max_w=logo_x - kenar - 30)
    make_image._logo_yerlestir(canvas, beyaz=False, y=ku - 5, lw=285, golge=False, kirmizi_zemin=False)

    # Filigran Katmanı (Kitap filigranı + Paragraf başı '“' filigranı)
    overlay = Image.new("RGBA", (GENISLIK, YUKSEKLIK), (255, 255, 255, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    ciz_buyuk_sozluk_filigran_vector(overlay_draw, cx=320, cy=filigran_cy, w=520, h=350, alpha=23)
    if girinti:
        f_quote = make_image._font_yukle(FONT_FRAUNCES, int(f_tanim_punto * 1.8))
        overlay_draw.text((kenar + 2, tanim_ust - 8), "“", font=f_quote, fill=(18, 19, 22, 60))

    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # Footer
    draw.line([(kenar, alt_y), (GENISLIK - kenar, alt_y)], fill=RENK_KIREC_BORDER, width=1)
    draw.text((kenar, alt_y + 26), "EDM YAPI & GAYRİMENKUL // EMLAK SÖZLÜĞÜ", font=make_image._font_yukle(FONT_MONO, 19), fill=RENK_KURSUN)
    sf = make_image._font_yukle(FONT_MONO_BOLD, 19)
    sw = draw.textbbox((0, 0), sayfa_no, font=sf)[2]
    draw.text((GENISLIK - kenar - sw, alt_y + 26), sayfa_no, font=sf, fill=RENK_MUREKKEP)

    # Terim Dikey Yerleşimi: [ust_sinir, sabit_cizgi_y - 16] kutusu içinde dikey ortalama
    terim_kutu_h = (sabit_cizgi_y - 16) - ust_sinir
    terim_toplam_h = len(terim_satirlar) * terim_h
    ty = ust_sinir + max(0, (terim_kutu_h - terim_toplam_h) // 2)

    for s in terim_satirlar:
        draw.text((kenar, ty), s, font=f_terim, fill=RENK_MUREKKEP)
        ty += terim_h

    # SABİT AYRIM ÇİZGİSİ: Kitap filigranı sayfa alt hizasında (y=510) sabit!
    draw.line([(kenar, sabit_cizgi_y), (GENISLIK - kenar, sabit_cizgi_y)], fill=RENK_KIREC_BORDER, width=2)

    # Tanım Başlığı
    draw.text((kenar, label_y), "TANIM & ANLAMI", font=make_image._font_yukle(FONT_MONO_BOLD, 20), fill=RENK_KURSUN)

    # Tanım Metni
    curr_tanim_y = tanim_ust
    for i, s in enumerate(tanim_satirlar):
        draw.text((kenar + (girinti if i == 0 else 0), curr_tanim_y), s, font=f_tanim, fill=RENK_MUREKKEP)
        curr_tanim_y += tanim_h

    # Alta dayalı "önemi" kutusu — BÜTÜN maddeler, her biri ayrı satır
    if h_kutu:
        draw.rounded_rectangle([(kenar, kutu_y), (GENISLIK - kenar, kutu_y + h_kutu)], radius=12, fill=RENK_MUREKKEP, outline=(50, 53, 62), width=1)
        draw.rounded_rectangle([(kenar, kutu_y), (kenar + 6, kutu_y + h_kutu)], radius=2, fill=RENK_KART_CUBUK)
        etiket_font = make_image._font_yukle(FONT_MONO_BOLD, _etiket_puntosu(f_puf.size))
        draw.text((kenar + 28, kutu_y + 18), kutu_etiketi or "BİLİNMESİ GEREKENLER:", font=etiket_font, fill=RENK_KART_ETIKET)
        py = kutu_y + 52
        madde_girinti = _madde_girintisi(f_puf.size)
        for blok in puf_bloklar:
            draw.text((kenar + 28, py), "—", font=f_puf, fill=RENK_KART_ETIKET)
            for s in blok:
                draw.text((kenar + 28 + madde_girinti, py), s, font=f_puf, fill=RENK_BEYAZ)
                py += puf_h
            py += 12

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


def ciz_diyagram_imar_capi(w: int = 920, h: int = 330) -> Image.Image:
    """Otantik mimari imar çapı ve kadastro parselasyon şeması çizer."""
    img = Image.new("RGB", (w, h), (246, 247, 244))
    draw = ImageDraw.Draw(img)

    # Grid
    grid_col = (232, 234, 228)
    for x in range(0, w, 35):
        draw.line([(x, 0), (x, h)], fill=grid_col, width=1)
    for y in range(0, h, 35):
        draw.line([(0, y), (w, y)], fill=grid_col, width=1)

    draw.rectangle([(0, 0), (w - 1, h - 1)], outline=(198, 202, 192), width=2)

    # Header bar
    draw.rectangle([(0, 0), (w - 1, 34)], fill=(32, 35, 42))
    f_header = make_image._font_yukle(FONT_MONO_BOLD, 14)
    f_header_sub = make_image._font_yukle(FONT_MONO, 13)
    draw.text((16, 9), "T.C. BELEDİYESİ // İMAR VE ŞEHİRCİLİK MÜDÜRLÜĞÜ", font=f_header, fill=(240, 240, 240))
    draw.text((w - 235, 9), "İMAR DURUM BELGESİ (ÇAP)", font=f_header_sub, fill=(255, 120, 120))

    # Kuzey Oku
    nx, ny = w - 50, 54
    draw.polygon([(nx, ny), (nx - 9, ny + 28), (nx, ny + 21)], fill=(32, 35, 42))
    draw.polygon([(nx, ny), (nx + 9, ny + 28), (nx, ny + 21)], fill=(180, 185, 180))
    draw.text((nx - 4, ny + 30), "K", font=make_image._font_yukle(FONT_SANS_BOLD, 12), fill=(32, 35, 42))

    # Ada / Parsel Künyesi
    draw.text((20, 46), "ADA: 402  /  PARSEL: 12  /  ALAN: 1.000 m²  /  FONKSİYON: AYRIK NİZAM KONUT", 
              font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(70, 75, 85))

    yol_x = 75
    draw.line([(yol_x, 70), (yol_x, h - 20)], fill=(120, 125, 135), width=3)
    draw.text((yol_x - 55, h // 2 - 12), "10m YOL", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(100, 105, 115))

    p_x1, p_y1 = yol_x + 30, 80
    p_x2, p_y2 = w - 90, h - 22
    draw.rectangle([(p_x1, p_y1), (p_x2, p_y2)], outline=(218, 41, 28), width=3)
    draw.text((p_x1 + 8, p_y1 + 8), "PARSEL SINIRI (1.000 m²)", font=make_image._font_yukle(FONT_MONO_BOLD, 12), fill=(218, 41, 28))

    bina_x1 = p_x1 + 95
    bina_y1 = p_y1 + 44
    bina_x2 = p_x2 - 50
    bina_y2 = p_y2 - 38

    draw.line([(p_x1, bina_y1 + 28), (bina_x1, bina_y1 + 28)], fill=(130, 135, 145), width=1)
    draw.text((p_x1 + 8, bina_y1 + 10), "ÖN: 5.0m", font=make_image._font_yukle(FONT_MONO, 12), fill=(80, 85, 95))

    draw.line([(bina_x1 + 35, p_y1), (bina_x1 + 35, bina_y1)], fill=(130, 135, 145), width=1)
    draw.text((bina_x1 + 40, p_y1 + 16), "YAN: 3.0m", font=make_image._font_yukle(FONT_MONO, 12), fill=(80, 85, 95))

    draw.rectangle([(bina_x1, bina_y1), (bina_x2, bina_y2)], fill=(225, 230, 225), outline=(32, 35, 42), width=2)
    draw.text((bina_x1 + 24, bina_y1 + 12), "BİNA TABAN OTURUM ALANI", font=make_image._font_yukle(FONT_SANS_BOLD, 15), fill=(20, 24, 30))
    draw.text((bina_x1 + 24, bina_y1 + 36), "TAKS: 0.20 -> Zemin Oturumu: 200 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(20, 24, 30))
    draw.text((bina_x1 + 24, bina_y1 + 58), "KAKS (EMSAL): 0.40 -> Toplam İnşaat: 400 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(20, 24, 30))
    draw.text((bina_x1 + 24, bina_y1 + 80), "HMAX (GABARİ): 6.50 m (2 KAT KONUT)", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(20, 24, 30))

    f_b_num = make_image._font_yukle(FONT_SANS_BOLD, 13)
    # Badge 1: TAKS
    draw.ellipse([(bina_x1 - 11, bina_y1 + 34), (bina_x1 + 11, bina_y1 + 56)], fill=(218, 41, 28))
    draw.text((bina_x1 - 4, bina_y1 + 37), "1", font=f_b_num, fill=(255, 255, 255))
    # Badge 2: KAKS
    draw.ellipse([(bina_x1 - 11, bina_y1 + 56), (bina_x1 + 11, bina_y1 + 78)], fill=(218, 41, 28))
    draw.text((bina_x1 - 4, bina_y1 + 59), "2", font=f_b_num, fill=(255, 255, 255))
    # Badge 3: Çekme
    draw.ellipse([(p_x1 + 48, bina_y1 + 16), (p_x1 + 70, bina_y1 + 38)], fill=(218, 41, 28))
    draw.text((p_x1 + 55, bina_y1 + 19), "3", font=f_b_num, fill=(255, 255, 255))
    # Badge 4: Gabari
    draw.ellipse([(bina_x1 - 11, bina_y1 + 78), (bina_x1 + 11, bina_y1 + 100)], fill=(218, 41, 28))
    draw.text((bina_x1 - 4, bina_y1 + 81), "4", font=f_b_num, fill=(255, 255, 255))

    return img


def ciz_diyagram_tapu_serh(w: int = 920, h: int = 330) -> Image.Image:
    """Resmi TKGM Tapu Kaydı Şerhler ve Takyidat Tablosu çizer."""
    img = Image.new("RGB", (w, h), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (w - 1, h - 1)], outline=(198, 202, 192), width=2)

    # Başlık Şeridi
    draw.rectangle([(0, 0), (w - 1, 35)], fill=(32, 35, 42))
    f_h1 = make_image._font_yukle(FONT_MONO_BOLD, 14)
    f_h2 = make_image._font_yukle(FONT_MONO, 13)
    draw.text((16, 10), "T.C. TKGM // TAPU VE KADASTRO GENEL MÜDÜRLÜĞÜ", font=f_h1, fill=(240, 240, 240))
    draw.text((w - 245, 10), "TAPU KAYDI (TAKYİDAT)", font=f_h2, fill=(255, 120, 120))

    # Bilgi Bandı
    draw.rectangle([(0, 35), (w - 1, 68)], fill=(246, 247, 244))
    draw.line([(0, 68), (w - 1, 68)], fill=(210, 214, 206), width=1)
    f_info = make_image._font_yukle(FONT_MONO_BOLD, 13)
    draw.text((16, 44), "TAŞINMAZ: İSTANBUL / SİLİVRİ // ADA: 512 / PARSEL: 8 // NİTELİK: ARSA", font=f_info, fill=(60, 65, 75))

    # Tablo Başlıkları
    ty = 69
    th = 30
    draw.rectangle([(0, ty), (w - 1, ty + th)], fill=(235, 238, 232))
    draw.line([(0, ty + th), (w - 1, ty + th)], fill=(190, 195, 185), width=2)
    f_th = make_image._font_yukle(FONT_MONO_BOLD, 13)

    c1_x, c2_x, c3_x = 16, 260, 670
    draw.text((c1_x, ty + 7), "ŞERH / REHİN TÜRÜ", font=f_th, fill=(30, 35, 40))
    draw.text((c2_x, ty + 7), "ALACAKLI / MAHKEME / AÇIKLAMA", font=f_th, fill=(30, 35, 40))
    draw.text((c3_x, ty + 7), "YEVMİYE / TARİH", font=f_th, fill=(30, 35, 40))

    # Satırlar
    f_satir_b = make_image._font_yukle(FONT_SANS_BOLD, 14)
    f_satir_m = make_image._font_yukle(FONT_SANS_MEDIUM, 13)
    f_satir_mono = make_image._font_yukle(FONT_MONO, 12)

    satirlar = [
        ("1", "İHTİYATİ HACİZ", "4. İcra Dairesi Esas: 2024/1102 (Alacak: 850.000 TL)", "Y: 18402  14.03.2024", True),
        ("2", "AİLE KONUTU ŞERHİ", "TMK Madde 194 (Eş Muvafakati Olmadan Satılamaz)", "Y: 09140  22.01.2023", False),
        ("3", "ÖNALIM SÖZLEŞMESİ", "Noter Onaylı Vefa/Şufa Hakkı Şerhi (10 Yıl Süreli)", "Y: 04501  09.08.2022", False),
    ]

    curr_ry = ty + th
    row_h = 54
    for no, tur, aciklama, yevmiye, riskli in satirlar:
        if riskli:
            draw.rectangle([(1, curr_ry), (w - 2, curr_ry + row_h)], fill=(255, 240, 240))
            draw.rectangle([(1, curr_ry), (6, curr_ry + row_h)], fill=(218, 41, 28))
        else:
            if int(no) % 2 == 1:
                draw.rectangle([(1, curr_ry), (w - 2, curr_ry + row_h)], fill=(250, 251, 248))

        draw.line([(0, curr_ry + row_h), (w - 1, curr_ry + row_h)], fill=(220, 224, 216), width=1)

        draw.ellipse([(c1_x, curr_ry + 15), (c1_x + 22, curr_ry + 37)], fill=(218, 41, 28) if riskli else (50, 55, 65))
        draw.text((c1_x + 7, curr_ry + 18), no, font=make_image._font_yukle(FONT_SANS_BOLD, 12), fill=(255, 255, 255))
        draw.text((c1_x + 30, curr_ry + 17), tur, font=f_satir_b, fill=(218, 41, 28) if riskli else (20, 24, 30))
        draw.text((c2_x, curr_ry + 18), aciklama, font=f_satir_m, fill=(50, 55, 65))
        draw.text((c3_x, curr_ry + 19), yevmiye, font=f_satir_mono, fill=(90, 95, 105))
        curr_ry += row_h

    # Alt kırmızı uyarı bandı
    draw.rectangle([(0, h - 38), (w - 1, h - 1)], fill=(254, 242, 242))
    draw.line([(0, h - 38), (w - 1, h - 38)], fill=(254, 202, 202), width=1)
    f_warn = make_image._font_yukle(FONT_MONO_BOLD, 12)
    draw.text((16, h - 26), "UYARI: Şerhler tapu senedine basılmaz! Devir günü WebTapu'dan takyidat alınmalıdır.", font=f_warn, fill=(185, 28, 28))

    return img


def ciz_diyagram_taks_kaks(w: int = 920, h: int = 330) -> Image.Image:
    """TAKS (Taban Alanı) ve KAKS (Emsal) teknik karşılaştırma diyagramı."""
    img = Image.new("RGB", (w, h), (246, 247, 244))
    draw = ImageDraw.Draw(img)

    grid_col = (234, 236, 230)
    for x in range(0, w, 35):
        draw.line([(x, 0), (x, h)], fill=grid_col, width=1)
    for y in range(0, h, 35):
        draw.line([(0, y), (w, y)], fill=grid_col, width=1)

    draw.rectangle([(0, 0), (w - 1, h - 1)], outline=(198, 202, 192), width=2)

    # Header bar
    draw.rectangle([(0, 0), (w - 1, 34)], fill=(32, 35, 42))
    f_h1 = make_image._font_yukle(FONT_MONO_BOLD, 14)
    f_h2 = make_image._font_yukle(FONT_MONO, 13)
    draw.text((16, 9), "MİMARİ TEKNİK HESAPLAMA // İMAR VE PARSELASYON", font=f_h1, fill=(240, 240, 240))
    draw.text((w - 240, 9), "TAKS & KAKS ŞEMASI", font=f_h2, fill=(255, 120, 120))

    mid_x = w // 2
    draw.line([(mid_x, 34), (mid_x, h - 36)], fill=(210, 214, 206), width=2)

    # SOL: TAKS
    draw.ellipse([(20, 48), (44, 72)], fill=(218, 41, 28))
    draw.text((27, 51), "1", font=make_image._font_yukle(FONT_SANS_BOLD, 13), fill=(255, 255, 255))
    draw.text((54, 50), "TAKS (TABAN ALANI KATSAYISI)", font=make_image._font_yukle(FONT_SANS_BOLD, 15), fill=(20, 24, 30))

    ax1, ay1, ax2, ay2 = 30, 84, mid_x - 30, h - 48
    draw.rectangle([(ax1, ay1), (ax2, ay2)], outline=(140, 145, 155), width=2, fill=(255, 255, 255))
    draw.text((ax1 + 10, ay1 + 10), "ARSA ALANI: 1.000 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 12), fill=(100, 105, 115))

    bx1, by1, bx2, by2 = ax1 + 60, ay1 + 35, ax2 - 60, ay2 - 35
    draw.rectangle([(bx1, by1), (bx2, by2)], fill=(218, 224, 218), outline=(218, 41, 28), width=2)
    draw.text((bx1 + 14, by1 + 16), "TABAN OTURUMU (ZEMİN)", font=make_image._font_yukle(FONT_SANS_BOLD, 14), fill=(20, 24, 30))
    draw.text((bx1 + 14, by1 + 38), "TAKS: 0.30 -> 300 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 14), fill=(218, 41, 28))
    draw.text((bx1 + 14, by1 + 60), "Arsanın en fazla %30'u", font=make_image._font_yukle(FONT_SANS_MEDIUM, 12), fill=(70, 75, 85))

    # SAĞ: KAKS
    draw.ellipse([(mid_x + 20, 48), (mid_x + 44, 72)], fill=(218, 41, 28))
    draw.text((mid_x + 27, 51), "2", font=make_image._font_yukle(FONT_SANS_BOLD, 13), fill=(255, 255, 255))
    draw.text((mid_x + 54, 50), "KAKS (EMSAL / TOPLAM İNŞAAT)", font=make_image._font_yukle(FONT_SANS_BOLD, 15), fill=(20, 24, 30))

    kx1, ky1, kx2, ky2 = mid_x + 60, 84, w - 60, h - 48
    kat_h = (ky2 - ky1) // 4
    katlar = ["4. KAT (300 m²)", "3. KAT (300 m²)", "2. KAT (300 m²)", "ZEMİN KAT (300 m²)"]
    colors = [(235, 240, 235), (225, 232, 225), (218, 226, 218), (210, 220, 210)]

    for idx, (kat_adi, col) in enumerate(zip(katlar, colors)):
        y_ust = ky1 + (idx * kat_h)
        y_alt = y_ust + kat_h - 2
        draw.rectangle([(kx1, y_ust), (kx2, y_alt)], fill=col, outline=(32, 35, 42), width=1)
        draw.text((kx1 + 16, y_ust + 6), kat_adi, font=make_image._font_yukle(FONT_MONO_BOLD, 12), fill=(30, 35, 45))

    draw.rectangle([(0, h - 34), (w - 1, h - 1)], fill=(238, 240, 234))
    f_btm = make_image._font_yukle(FONT_MONO_BOLD, 12)
    draw.text((20, h - 23), "FORMÜL: TABAN ALANI = ARSA x TAKS", font=f_btm, fill=(50, 55, 65))
    draw.text((mid_x + 20, h - 23), "TOPLAM İNŞAAT = ARSA x KAKS = 1.000 x 1.20 = 1.200 m²", font=f_btm, fill=(218, 41, 28))

    return img


def ciz_diyagram_ifraz_tevhid(w: int = 920, h: int = 330) -> Image.Image:
    """İfraz (Ayırma) ve Tevhid (Birleştirme) kadastro plan şeması çizer."""
    img = Image.new("RGB", (w, h), (246, 247, 244))
    draw = ImageDraw.Draw(img)

    grid_col = (234, 236, 230)
    for x in range(0, w, 35):
        draw.line([(x, 0), (x, h)], fill=grid_col, width=1)
    for y in range(0, h, 35):
        draw.line([(0, y), (w, y)], fill=grid_col, width=1)

    draw.rectangle([(0, 0), (w - 1, h - 1)], outline=(198, 202, 192), width=2)

    # Header bar
    draw.rectangle([(0, 0), (w - 1, 34)], fill=(32, 35, 42))
    f_h1 = make_image._font_yukle(FONT_MONO_BOLD, 14)
    f_h2 = make_image._font_yukle(FONT_MONO, 13)
    draw.text((16, 9), "KADASTRO VE İMAR UYGULAMASI // PARSELASYON", font=f_h1, fill=(240, 240, 240))
    draw.text((w - 240, 9), "İFRAZ (AYIRMA) ŞEMASI", font=f_h2, fill=(255, 120, 120))

    mid_x = w // 2

    # SOL PANEL: KÖK PARSEL
    draw.ellipse([(20, 48), (44, 72)], fill=(50, 55, 65))
    draw.text((27, 51), "1", font=make_image._font_yukle(FONT_SANS_BOLD, 13), fill=(255, 255, 255))
    draw.text((54, 50), "İFRAZ ÖNCESİ (KÖK PARSEL)", font=make_image._font_yukle(FONT_SANS_BOLD, 15), fill=(20, 24, 30))

    kx1, ky1, kx2, ky2 = 30, 84, mid_x - 30, h - 48
    draw.rectangle([(kx1, ky1), (kx2, ky2)], fill=(238, 240, 235), outline=(100, 105, 115), width=2)
    draw.text((kx1 + 20, ky1 + 20), "ADA: 210 // PARSEL: 1", font=make_image._font_yukle(FONT_MONO_BOLD, 14), fill=(30, 35, 45))
    draw.text((kx1 + 20, ky1 + 46), "TOPLAM ALAN: 6.000 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 15), fill=(218, 41, 28))
    draw.text((kx1 + 20, ky1 + 72), "Tek tapu, hisseli veya müstakil kullanım.", font=make_image._font_yukle(FONT_SANS_MEDIUM, 13), fill=(70, 75, 85))

    draw.line([(mid_x, 34), (mid_x, h - 36)], fill=(210, 214, 206), width=2)

    # SAĞ PANEL: İFRAZ SONRASI
    draw.ellipse([(mid_x + 20, 48), (mid_x + 44, 72)], fill=(218, 41, 28))
    draw.text((mid_x + 27, 51), "2", font=make_image._font_yukle(FONT_SANS_BOLD, 13), fill=(255, 255, 255))
    draw.text((mid_x + 54, 50), "İFRAZ SONRASI (YENİ PARSELLER)", font=make_image._font_yukle(FONT_SANS_BOLD, 15), fill=(20, 24, 30))

    sx1, sy1, sx2, sy2 = mid_x + 30, 84, w - 30, h - 48
    pw = (sx2 - sx1 - 40) // 2

    # Parsel A
    pa_x1, pa_y1, pa_x2, pa_y2 = sx1, sy1, sx1 + pw, sy2
    draw.rectangle([(pa_x1, pa_y1), (pa_x2, pa_y2)], fill=(225, 235, 225), outline=(218, 41, 28), width=2)
    draw.text((pa_x1 + 10, pa_y1 + 14), "PARSEL: 2", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(20, 24, 30))
    draw.text((pa_x1 + 10, pa_y1 + 36), "2.750 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 14), fill=(218, 41, 28))
    draw.text((pa_x1 + 10, pa_y1 + 58), "Müstakil Tapu", font=make_image._font_yukle(FONT_SANS_MEDIUM, 12), fill=(60, 65, 75))

    # Yola Terk
    terk_x1 = pa_x2
    terk_x2 = terk_x1 + 40
    draw.rectangle([(terk_x1, sy1), (terk_x2, sy2)], fill=(245, 225, 225), outline=(200, 150, 150), width=1)
    draw.text((terk_x1 + 5, sy1 + 36), "YOLA\nTERK\n500m²", font=make_image._font_yukle(FONT_MONO_BOLD, 10), fill=(185, 28, 28))

    # Parsel B
    pb_x1, pb_y1, pb_x2, pb_y2 = terk_x2, sy1, sx2, sy2
    draw.rectangle([(pb_x1, pb_y1), (pb_x2, pb_y2)], fill=(225, 235, 225), outline=(218, 41, 28), width=2)
    draw.text((pb_x1 + 10, pb_y1 + 14), "PARSEL: 3", font=make_image._font_yukle(FONT_MONO_BOLD, 13), fill=(20, 24, 30))
    draw.text((pb_x1 + 10, pb_y1 + 36), "2.750 m²", font=make_image._font_yukle(FONT_MONO_BOLD, 14), fill=(218, 41, 28))
    draw.text((pb_x1 + 10, pb_y1 + 58), "Müstakil Tapu", font=make_image._font_yukle(FONT_SANS_MEDIUM, 12), fill=(60, 65, 75))

    draw.rectangle([(0, h - 34), (w - 1, h - 1)], fill=(238, 240, 234))
    f_btm = make_image._font_yukle(FONT_MONO_BOLD, 12)
    draw.text((20, h - 23), "ŞART: İfraz edilen her iki parselin de imar yoluna cephesi bulunması zorunludur.", font=f_btm, fill=(50, 55, 65))

def _belge_yerlestir(foto_ham: Image.Image, w: int, h: int) -> Image.Image:
    """Resmi belge veya fotoğrafı orantısını bozmadan, kesmeden paspartu ve gölgeyle çerçeveler."""
    canvas = Image.new("RGB", (w, h), (242, 244, 239))
    draw = ImageDraw.Draw(canvas)
    grid_col = (230, 232, 226)
    for x in range(0, w, 28):
        draw.line([(x, 0), (x, h)], fill=grid_col, width=1)
    for y in range(0, h, 28):
        draw.line([(0, y), (w, y)], fill=grid_col, width=1)

    pay = 8
    scale = min((w - (2 * pay)) / foto_ham.width, (h - (2 * pay)) / foto_ham.height)
    dw, dh = int(foto_ham.width * scale), int(foto_ham.height * scale)
    doc_res = foto_ham.resize((dw, dh), Image.Resampling.LANCZOS).convert("RGBA")

    dx = (w - dw) // 2
    dy = (h - dh) // 2
    golge = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(golge)
    gdraw.rectangle([(dx + 3, dy + 4), (dx + dw + 3, dy + dh + 4)], fill=(0, 0, 0, 45))
    golge = golge.filter(ImageFilter.GaussianBlur(6))

    canvas = Image.alpha_composite(canvas.convert("RGBA"), golge)
    canvas.paste(doc_res, (dx, dy), doc_res)
    cdraw = ImageDraw.Draw(canvas)
    cdraw.rectangle([(dx, dy), (dx + dw, dy + dh)], outline=(195, 200, 190), width=1)
    cdraw.rectangle([(0, 0), (w - 1, h - 1)], outline=(200, 204, 196), width=2)
    return canvas.convert("RGB")


def uret_sozluk_detay(
    cikti_yolu: Path,
    terim: str,
    kategori: str,
    ornek_baslik: str = "SAHADAN UYGULAMA ÖRNEĞİ",
    ornek_detay: str = "",
    uygulama_notu: str = "",
    foto_yolu: Optional[Path | str] = None,
    maddeler: Optional[List[Any]] = None,
    diyagram_tipi: Optional[str] = None,
    sayfa_no: str = "02 / 02",
) -> Path:
    """Emlak Sözlüğü 2. Slaytı (Teknik Şema, Resmi Belge veya Saha Örneği İncelemesi):
    Ana sözlük şemasını ve Kireç Bej kurumsal dilini bozmadan, terimi güçlendiren
    resmi belge/şema görseli ve görsel üzerinden madde madde anlatımla açıklar.
    """
    canvas = Image.new("RGB", (GENISLIK, YUKSEKLIK), RENK_KIREC_BEJ)
    canvas = make_image._filigran_uygula(canvas, acik_zemin=True)

    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]
    alt_y = yer["alt_bar"]
    ust_sinir = ku + 80

    # Header
    kat_temiz = kategori_temizle(kategori)
    draw_init = ImageDraw.Draw(canvas)
    logo_x = GENISLIK - kenar - 285
    make_image._rozet_ciz(draw_init, kenar, ku, make_image._rozet_kirp(f"EMLAK SÖZLÜĞÜ // {make_image.tr_buyuk(kat_temiz)}", 44),
                          bg_color=RENK_MUREKKEP, fg_color=RENK_BEYAZ, font_boyut=20, max_w=logo_x - kenar - 30)
    make_image._logo_yerlestir(canvas, beyaz=False, y=ku - 5, lw=285, golge=False, kirmizi_zemin=False)

    # Filigran
    overlay = Image.new("RGBA", (GENISLIK, YUKSEKLIK), (255, 255, 255, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    ciz_buyuk_sozluk_filigran_vector(overlay_draw, cx=320, cy=330 + (ku - 62), w=520, h=350, alpha=16)
    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # Footer
    draw.line([(kenar, alt_y), (GENISLIK - kenar, alt_y)], fill=RENK_KIREC_BORDER, width=1)
    draw.text((kenar, alt_y + 26), "EDM YAPI & GAYRİMENKUL // EMLAK SÖZLÜĞÜ", font=make_image._font_yukle(FONT_MONO, 19), fill=RENK_KURSUN)
    sf = make_image._font_yukle(FONT_MONO_BOLD, 19)
    sw = draw.textbbox((0, 0), sayfa_no, font=sf)[2]
    draw.text((GENISLIK - kenar - sw, alt_y + 26), sayfa_no, font=sf, fill=RENK_MUREKKEP)

    curr_y = ust_sinir

    # Kicker: Terim referansı
    kicker_txt = f"TERİM DETAYI // {make_image._temizle_tipografi(make_image.tr_buyuk(terim))}"
    draw.text((kenar, curr_y), kicker_txt, font=make_image._font_yukle(FONT_MONO_BOLD, 20), fill=RENK_KURSUN)
    curr_y += 34

    # Başlık: Ornek baslik
    baslik_res = _sigdir(ornek_baslik or "SAHADAN UYGULAMA ÖRNEĞİ", FONT_FRAUNCES, range(48, 34, -2), kullanilabilir_w, 120, 1.18, azami_satir=2)
    if baslik_res:
        f_b, b_satirlar, b_lh, _ = baslik_res
        for s in b_satirlar:
            draw.text((kenar, curr_y), s, font=f_b, fill=RENK_MUREKKEP)
            curr_y += b_lh
    curr_y += 14
    draw.line([(kenar, curr_y), (GENISLIK - kenar, curr_y)], fill=RENK_KIREC_BORDER, width=2)
    curr_y += 22

    # Alt Kutu Ölçümü: Uygulama Notu
    h_kutu = 0
    kutu_y = alt_y
    f_not = make_image._font_yukle(FONT_SANS_MEDIUM, 23)
    not_satirlar = []
    not_lh = 33
    if uygulama_notu:
        for p in (25, 23, 21):
            f_cand = make_image._font_yukle(FONT_SANS_MEDIUM, p)
            sats = _girintili_sar(uygulama_notu, f_cand, kullanilabilir_w - 56)
            lh = int(p * 1.34)
            if len(sats) * lh <= 140:
                f_not = f_cand
                not_satirlar = sats
                not_lh = lh
                break
        if not_satirlar:
            h_kutu = 46 + len(not_satirlar) * not_lh + 18
            kutu_y = alt_y - 20 - h_kutu

    # 2. Sayfada resim/çizim/belge KESİNLİKLE yer almaz (kullanıcı direktifi: "2. sayfalarda resim olmasın")
    callout_maddeleri: List[Dict[str, str]] = []
    d_tip = (diyagram_tipi or "").lower()
    t_up = make_image._temizle_tipografi(make_image.tr_buyuk(terim))

    if not d_tip:
        if any(k in t_up for k in ("İMAR ÇAPI", "İMAR DURUM", "ÇAP", "GABARİ", "HMAX")):
            d_tip = "imar_capi"
        elif any(k in t_up for k in ("ŞERH", "TAKYİDAT", "BEYAN", "HACİZ", "AİLE KONUTU", "İPOTEK")):
            d_tip = "tapu_serh"
        elif any(k in t_up for k in ("TAKS", "KAKS", "EMSAL", "TABAN ALANI", "RUHSAT")):
            d_tip = "taks_kaks"
        elif any(k in t_up for k in ("İFRAZ", "TEVHİD", "PARSELASYON", "AYIRMA", "BİRLEŞTİRME")):
            d_tip = "ifraz_tevhid"

    # Varsayılan callout maddeleri (Eğer dışarıdan maddeler verilmediyse)
    if not maddeler:
        if d_tip == "imar_capi":
            callout_maddeleri = [
                {"no": "1", "baslik": "TAKS (Taban Alanı):", "aciklama": "Parsel alanında binanın zemin kat taban oturumunun azami yasal sınırıdır."},
                {"no": "2", "baslik": "KAKS / EMSAL:", "aciklama": "Binanın tüm katlarındaki kapalı inşaat alanlarının arsa büyüklüğüne azami oranıdır."},
                {"no": "3", "baslik": "ÇEKME MESAFELERİ:", "aciklama": "İmar yolundan ve komşu parsellerden bırakılması zorunlu koruma ve bahçe hatlarıdır."},
                {"no": "4", "baslik": "RESMİ ONAY VE MÜHÜR:", "aciklama": "İlçe Belediyesi İmar Müdürlüğü ıslak mührü bulunmayan taslak belgelere itibar edilmez."}
            ]
        elif d_tip == "tapu_serh":
            callout_maddeleri = [
                {"no": "1", "baslik": "ŞERHLER VE REHİNLER:", "aciklama": "Taşınmazın mülkiyet ve tasarruf yetkisini kısıtlayan tüm resmi adli/idari kayıtlardır."},
                {"no": "2", "baslik": "İCRA VE HACİZ KAYDI:", "aciklama": "Borç ödenip icra dairesinden resmi fek yazısı gelmeden tapu devri yapılamaz veya devir büyük risk taşır."},
                {"no": "3", "baslik": "RESMİ YEVMİYE VE TARİH:", "aciklama": "Şerhin tapu kütüğüne işlendiği yevmiye numarası mahkemedeki hak ve rüçhan sırasını belirler."}
            ]
        elif d_tip == "taks_kaks":
            callout_maddeleri = [
                {"no": "1", "baslik": "TABAN ALANI HESABI:", "aciklama": "TAKS oranı arsa alanıyla çarpılarak yapının zemine basabileceği en fazla alan bulunur."},
                {"no": "2", "baslik": "KATLAR TOPLAMI (KAKS):", "aciklama": "Emsal katsayısı tüm normal katlardaki azami kapalı kullanım alanını tayin eder."},
                {"no": "3", "baslik": "RUHSAT PROJE UYUMU:", "aciklama": "Onaylı mimari projede emsal dışı bırakılan alanlar mevzuat limitlerini aşamaz."}
            ]
        elif d_tip == "ifraz_tevhid":
            callout_maddeleri = [
                {"no": "1", "baslik": "KÖK PARSEL:", "aciklama": "Bölünmeden önceki tek tapulu ana gayrimenkul mülkiyet alanıdır."},
                {"no": "2", "baslik": "YENİ PARSELLER:", "aciklama": "İfrazla oluşan her bir bağımsız parsel ayrı müstakil tapuya kavuşur."},
                {"no": "3", "baslik": "YOLA CEPHE ŞARTI:", "aciklama": "İfraz edilen her parselin imar yoluna mevzuatta öngörülen minimum cephesi bulunmalıdır."}
            ]

    # Dışarıdan maddeler geldiyse dönüştür
    if maddeler:
        callout_maddeleri = []
        for idx, m in enumerate(maddeler):
            if isinstance(m, dict):
                callout_maddeleri.append({
                    "no": str(m.get("no", idx + 1)),
                    "baslik": str(m.get("baslik", "")),
                    "aciklama": str(m.get("aciklama", m.get("metin", "")))
                })
            else:
                s_m = str(m)
                b_part, _, a_part = s_m.partition(":")
                callout_maddeleri.append({
                    "no": str(idx + 1),
                    "baslik": (b_part.strip() + ":") if a_part else "",
                    "aciklama": a_part.strip() if a_part else b_part.strip()
                })

    # Maddeler veya Metin Çizimi (Görselsiz, tertemiz editoryal tipografi)
    if callout_maddeleri:
        kalan_madde_h = kutu_y - 20 - curr_y
        satir_sayisi = len(callout_maddeleri)
        aralik = min(150, max(85, kalan_madde_h // max(1, satir_sayisi)))

        text_w = kullanilabilir_w - 42
        secili_olcu = None
        for p_mt in (21, 19, 17, 16):
            p_mb = p_mt + 2
            lh_mt = int(p_mt * 1.43)
            max_satir = max(3, (aralik - 14) // lh_mt)
            f_mb_aday = make_image._font_yukle(FONT_SANS_BOLD, p_mb)
            f_mt_aday = make_image._font_yukle(FONT_SANS_MEDIUM, p_mt)
            sigdi = True
            for m in callout_maddeleri:
                b_txt = m.get("baslik", "").strip()
                a_txt = m.get("aciklama", "").strip()
                if b_txt and a_txt:
                    bw = _satir_genisligi(b_txt + " ", f_mb_aday)
                    sat = _girintili_sar(a_txt, f_mt_aday, text_w, girinti=bw)
                elif a_txt:
                    sat = _girintili_sar(a_txt, f_mt_aday, text_w)
                else:
                    sat = []
                if len(sat) > max_satir:
                    sigdi = False
                    break
            secili_olcu = (f_mb_aday, f_mt_aday, lh_mt, max_satir)
            if sigdi:
                break

        f_mb, f_mt, lh_mt, max_satir = secili_olcu
        f_num = make_image._font_yukle(FONT_SANS_BOLD, 15)

        def _son_satiri_sonlandir(satirlar_l: List[str], limit_s: int, f_olcum, gen_olcum: int) -> List[str]:
            if len(satirlar_l) <= limit_s:
                return satirlar_l
            kalan = list(satirlar_l[:limit_s])
            son = kalan[-1].rstrip(" ,;:")
            while " " in son and _satir_genisligi(son + "…", f_olcum) > gen_olcum:
                son = son.rsplit(" ", 1)[0].rstrip(" ,;:")
            kalan[-1] = son + "…"
            return kalan

        for i, m in enumerate(callout_maddeleri):
            my = curr_y + (i * aralik)
            no_str = str(m.get("no", i + 1))
            draw.ellipse([(kenar, my + 2), (kenar + 28, my + 30)], fill=RENK_LOGO_KIRMIZI)
            draw.text((kenar + (10 if len(no_str) == 1 else 6), my + 5), no_str, font=f_num, fill=RENK_BEYAZ)

            b_txt = m.get("baslik", "").strip()
            a_txt = m.get("aciklama", "").strip()
            tx = kenar + 42

            if b_txt and a_txt:
                bw = _satir_genisligi(b_txt + " ", f_mb)
                draw.text((tx, my + 2), b_txt, font=f_mb, fill=RENK_MUREKKEP)
                satirlar = _girintili_sar(a_txt, f_mt, text_w, girinti=bw)
                satirlar = _son_satiri_sonlandir(satirlar, max_satir, f_mt, text_w)
                if satirlar:
                    draw.text((tx + bw, my + 3), satirlar[0], font=f_mt, fill=RENK_KURSUN)
                    sub_y = my + 3 + lh_mt
                    for extra_s in satirlar[1:]:
                        draw.text((tx, sub_y), extra_s, font=f_mt, fill=RENK_KURSUN)
                        sub_y += lh_mt
            elif b_txt:
                draw.text((tx, my + 2), b_txt, font=f_mb, fill=RENK_MUREKKEP)
            else:
                satirlar = _girintili_sar(a_txt, f_mt, text_w)
                satirlar = _son_satiri_sonlandir(satirlar, max_satir, f_mt, text_w)
                sub_y = my + 2
                for s in satirlar:
                    draw.text((tx, sub_y), s, font=f_mt, fill=RENK_MUREKKEP)
                    sub_y += lh_mt
    else:
        detay_txt = ornek_detay or ""
        if detay_txt:
            kalan_orta_h = max(80, kutu_y - 20 - curr_y)
            sol_pay = 28
            metin_w = kullanilabilir_w - sol_pay
            puntolar = range(38, 26, -2)
            detay_res = _sigdir(detay_txt, FONT_SANS_MEDIUM, puntolar, metin_w, kalan_orta_h, 1.40)
            if detay_res:
                f_d, d_satirlar, d_lh, _ = detay_res
                blok_h = len(d_satirlar) * d_lh
                dy = curr_y + max(0, (kalan_orta_h - blok_h) // 3)
                draw.line([(kenar + 6, dy + 4), (kenar + 6, dy + blok_h - 4)], fill=RENK_LOGO_KIRMIZI, width=4)
                for s in d_satirlar:
                    draw.text((kenar + sol_pay, dy), s, font=f_d, fill=RENK_MUREKKEP)
                    dy += d_lh

    # Alt Kutu Çizimi
    if h_kutu and not_satirlar:
        draw.rounded_rectangle([(kenar, kutu_y), (GENISLIK - kenar, kutu_y + h_kutu)], radius=12, fill=RENK_MUREKKEP, outline=(50, 53, 62), width=1)
        draw.rounded_rectangle([(kenar, kutu_y), (kenar + 6, kutu_y + h_kutu)], radius=2, fill=RENK_KART_CUBUK)
        f_puf_etiket = make_image._font_yukle(FONT_MONO_BOLD, 18)
        draw.text((kenar + 28, kutu_y + 16), "DİKKAT EDİLECEK AYRINTI:", font=f_puf_etiket, fill=RENK_KART_ETIKET)
        py = kutu_y + 46
        for s in not_satirlar:
            draw.text((kenar + 28, py), s, font=f_not, fill=RENK_BEYAZ)
            py += not_lh

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    log.info("Sözlük detay slaytı üretildi: %s", cikti_yolu.name)
    return cikti_yolu



# =============================================================================
# 2. FORMAT: NEDİR DOĞRUSU? (YANLIŞ / DOĞRU)
# =============================================================================
def ciz_tik_filigran(
    draw_target: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    boy: int = 320,
    renk: Tuple[int, int, int, int] = (34, 197, 94, 52),
    kalinlik: int = 46,
    r: Optional[int] = None,
) -> None:
    if r is not None:
        boy = r * 2
    # Sağ kenara taşan kalın mimari tik (Çembersiz, güçlü ve zarif)
    w_line = kalinlik
    p_radius = w_line // 2
    p1 = (cx - int(boy * 0.42), cy - int(boy * 0.05))
    p2 = (cx - int(boy * 0.12), cy + int(boy * 0.35))
    p3 = (cx + int(boy * 0.45), cy - int(boy * 0.40))
    draw_target.line([p1, p2], fill=renk, width=w_line)
    draw_target.line([p2, p3], fill=renk, width=w_line)
    for pt in (p1, p2, p3):
        draw_target.ellipse(
            [(pt[0] - p_radius, pt[1] - p_radius), (pt[0] + p_radius, pt[1] + p_radius)],
            fill=renk,
        )


def ciz_vektor_carpi_filigran(
    draw_target: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    boy: int = 300,
    renk: Tuple[int, int, int, int] = (255, 255, 255, 45),
    kalinlik: int = 46,
    r: Optional[int] = None,
) -> None:
    if r is not None:
        boy = r * 2
    # Sağ kenara taşan kalın mimari çarpı (Çembersiz, güçlü ve zarif)
    w_line = kalinlik
    p_radius = w_line // 2
    for p_line in [
        ((cx - boy // 2, cy - boy // 2), (cx + boy // 2, cy + boy // 2)),
        ((cx - boy // 2, cy + boy // 2), (cx + boy // 2, cy - boy // 2)),
    ]:
        draw_target.line(p_line, fill=renk, width=w_line)
        for pt in p_line:
            draw_target.ellipse(
                [(pt[0] - p_radius, pt[1] - p_radius), (pt[0] + p_radius, pt[1] + p_radius)],
                fill=renk,
            )


def uret_nedir_dogrusu(
    cikti_yolu: Path,
    konu: str,
    yanlis_metin: str,
    dogru_metin: str,
    altin_kural: str,
    sayfa_no: str = "01 / 01",
) -> Path:
    w, h = GENISLIK, YUKSEKLIK
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    # Üst: mürekkep (yanlış inanış), alt: kağıt (doğrusu). Eskiden üst bordo, alt
    # saf beyazdı — akış kırmızıya boğuluyordu; marka oranı %5 kırmızı.
    r1, g1, b1 = RENK_MUREKKEP
    r2, g2, b2 = 244, 244, 243
    y_start = int(h * 0.355)
    y_end = int(h * 0.474)
    arr[:y_start, :] = [r1, g1, b1]
    for y in range(y_start, y_end):
        t = (y - y_start) / (y_end - y_start)
        s = t * t * (3 - 2 * t)
        arr[y, :] = [int(r1 + (r2 - r1) * s), int(g1 + (r2 - g1) * s), int(b1 + (r2 - b1) * s)]
    arr[y_end:, :] = [r2, g2, b2]

    canvas = Image.fromarray(arr)
    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]

    # Altın Kural Kartı Yüksekliği (Alta dayalı)
    f_kural_baslik = make_image._font_yukle(FONT_MONO_BOLD, 20)
    f_kural_govde = make_image._font_yukle(FONT_SANS_BOLD, 29)
    img_temp = Image.new("RGB", (10, 10))
    d_temp = ImageDraw.Draw(img_temp)
    kural_satirlar = make_image._metin_sar(altin_kural or "", f_kural_govde, kullanilabilir_w - 52, d_temp)
    if len(kural_satirlar) > 3:
        f_kural_govde = make_image._font_yukle(FONT_SANS_BOLD, 26)
        kural_satirlar = make_image._metin_sar(altin_kural or "", f_kural_govde, kullanilabilir_w - 52, d_temp)
    # Kural yoksa kart da yok: eskiden koddaki genel bir cümle basılıyordu
    h_kutu = (48 + (len(kural_satirlar) * 40) + 20) if (altin_kural or "").strip() else 0

    alt_bar_y = yer["alt_bar"]
    kutu_y = alt_bar_y - 26 - h_kutu

    # Doğru Metni: kalan alana sığan en büyük punto (46 → 30). Eskiden sığmayınca
    # en küçük puntoyla basılıp alttaki kural kutusunun ALTINA giriyordu; ortak
    # satır kırıcı uzun kelimeyi de böler (URL tuvalden taşıyordu).
    beyaz_alan_h = kutu_y - (y_end + 25)
    dogru_sonuc = _sigdir(dogru_metin, FONT_SANS_MEDIUM, range(46, 29, -2), kullanilabilir_w,
                          beyaz_alan_h - 36 - 44, 1.36, girinti_carpani=1.6)
    if dogru_sonuc is None:
        raise TasmaHatasi(f"Nedir Doğrusu: doğrusu ({len(dogru_metin or '')} karakter) ve kural kutusu karta sığmadı")
    f_dogru, dogru_satirlar, line_h_dogru, indent_px = dogru_sonuc
    best_punto = f_dogru.size

    h_dogru = len(dogru_satirlar) * line_h_dogru
    # "DOĞRUSU" etiketi (44px) metnin üstünde; etiket de alanın içinde kalsın
    alt_bosluk = max(0, (beyaz_alan_h - 44 - h_dogru) // 2)
    dogru_y = y_end + 25 + 44 + alt_bosluk

    # Filigran Katmanı (Sağ kenardan taşan kalın mimari Çarpı + Tik + Paragraf başı '“' filigranı)
    overlay = Image.new("RGBA", (GENISLIK, YUKSEKLIK), (255, 255, 255, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    cx_carpi = GENISLIK - 45
    cy_carpi = ku + 280
    ciz_vektor_carpi_filigran(overlay_draw, cx=cx_carpi, cy=cy_carpi, boy=300, renk=(240, 0, 13, 70), kalinlik=46)
    cx_tik = GENISLIK - 65
    cy_tik = dogru_y + 135
    # Yeşil tik marka dışıydı; kağıtta mürekkep filigran
    ciz_tik_filigran(overlay_draw, cx=cx_tik, cy=cy_tik, boy=320, renk=(18, 19, 22, 26), kalinlik=46)

    # Paragraf başı '“' filigranı (puntoyla orantılı)
    f_quote_size = int(best_punto * 1.85)
    f_quote = make_image._font_yukle(FONT_FRAUNCES, f_quote_size)
    overlay_draw.text((kenar + 2, dogru_y - int(best_punto * 0.22)), "“", font=f_quote, fill=(18, 19, 22, 55))

    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    konu_baslik = kategori_temizle(konu)
    logo_x = GENISLIK - kenar - 285
    make_image._rozet_ciz(
        draw, kenar, ku,
        make_image._rozet_kirp(f"NEDİR DOĞRUSU? // {make_image.tr_buyuk(konu_baslik)}", 44),
        bg_color=RENK_LOGO_KIRMIZI, fg_color=RENK_BEYAZ, font_boyut=20, max_w=logo_x - kenar - 30,
    )
    make_image._logo_yerlestir(canvas, beyaz=True, y=ku - 5, lw=285, golge=True, kirmizi_zemin=False)

    # Yanlış Metni: SAĞA DOĞRU TAM GENİŞLİK (kullanilabilir_w) + TİPOGRAFİK TIRNAKLAR
    temiz_yanlis = re.sub(r"""^[\s"'“”‘’]+|[\s"'“”‘’]+$""", '', yanlis_metin or "")
    yanlis_formatli = f"“{temiz_yanlis}”"

    kirmizi_alan_h = y_start - (ku + 75)
    f_punto = 50
    while f_punto >= 32:
        f_test = make_image._font_yukle(FONT_SANS_BOLD, f_punto)
        lh_test = int(f_punto * 1.25)
        test_satirlar = make_image._metin_sar(yanlis_formatli, f_test, kullanilabilir_w, draw)
        if len(test_satirlar) * lh_test <= kirmizi_alan_h - 20:
            break
        f_punto -= 2
    else:
        raise TasmaHatasi(f"Nedir Doğrusu: yanlış inanış ({len(temiz_yanlis)} karakter) üst bölüme sığmadı")

    f_yanlis = make_image._font_yukle(FONT_SANS_BOLD, f_punto)
    line_h = int(f_punto * 1.25)
    yanlis_satirlar = make_image._metin_sar(yanlis_formatli, f_yanlis, kullanilabilir_w, draw)

    if yanlis_satirlar:
        yanlis_satirlar[0] = "“" + yanlis_satirlar[0].lstrip(' "“')
        yanlis_satirlar[-1] = yanlis_satirlar[-1].rstrip(' "”') + "”"

    h_yanlis = len(yanlis_satirlar) * line_h
    yanlis_y = ku + 75 + max(10, (kirmizi_alan_h - h_yanlis) // 2)

    for s in yanlis_satirlar:
        draw.text((kenar, yanlis_y), s, font=f_yanlis, fill=(255, 255, 255))
        yanlis_y += line_h

    # Doğru Metni Çizimi
    curr_dy = dogru_y
    for i, s in enumerate(dogru_satirlar):
        x_pos = kenar + (indent_px if i == 0 else 0)
        draw.text((x_pos, curr_dy), s, font=f_dogru, fill=RENK_MUREKKEP)
        curr_dy += line_h_dogru

    # "DOĞRUSU" etiketi: kağıt zeminde kırmızı yalnızca 18px üstü kalın metinde
    draw.text((kenar, dogru_y - 44), "DOĞRUSU", font=make_image._font_yukle(FONT_MONO_BOLD, 22), fill=RENK_LOGO_KIRMIZI)

    # EDM kuralı kartı (alta dayalı) — yalnızca model bir kural yazdıysa
    if h_kutu:
        draw.rounded_rectangle([(kenar, kutu_y), (GENISLIK - kenar, kutu_y + h_kutu)], radius=12, fill=RENK_MUREKKEP, outline=(55, 58, 66), width=1)
        draw.rounded_rectangle([(kenar, kutu_y), (kenar + 6, kutu_y + h_kutu)], radius=2, fill=RENK_KART_CUBUK)
        draw.text((kenar + 28, kutu_y + 18), "EDM KURALI:", font=f_kural_baslik, fill=RENK_KART_ETIKET)
        ky = kutu_y + 52
        for s in kural_satirlar:
            draw.text((kenar + 28, ky), s, font=f_kural_govde, fill=RENK_BEYAZ)
            ky += 40

    # Footer
    draw.line([(kenar, alt_bar_y), (GENISLIK - kenar, alt_bar_y)], fill=RENK_CIZGI_ACIK, width=1)
    draw.text((kenar, alt_bar_y + 26), "EDM YAPI & GAYRİMENKUL // NEDİR DOĞRUSU", font=make_image._font_yukle(FONT_MONO, 19), fill=RENK_KURSUN)
    if sayfa_no and str(sayfa_no).strip():
        sf = make_image._font_yukle(FONT_MONO_BOLD, 19)
        sw = draw.textbbox((0, 0), sayfa_no, font=sf)[2]
        draw.text((GENISLIK - kenar - sw, alt_bar_y + 26), sayfa_no, font=sf, fill=RENK_MUREKKEP)

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


# =============================================================================
# 3. FORMAT: ÖRNEK OLAY (SLAYT 1 & SLAYT 2)
# =============================================================================
def uret_vaka_slayt1(cikti_yolu: Path, vaka_kodu: str, yargitay_kaynak: str, manset: str, olay_detay: str, sayfa_no: str = "01 / 02") -> Path:
    canvas = Image.new("RGB", (GENISLIK, YUKSEKLIK), RENK_MUREKKEP)
    canvas = make_image._filigran_uygula(canvas, acik_zemin=False)
    draw = ImageDraw.Draw(canvas)

    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]

    logo_w = 285
    logo_x = GENISLIK - kenar - logo_w
    azami_rozet_w = logo_x - kenar - 30
    # "Gerçek hukuki vaka" yanıltıcıydı: anlatılan tipik bir örnek olay, dava değil
    vaka_etiket = _vaka_etiketi_temizle(vaka_kodu)
    rozet_metni = make_image._rozet_kirp(f"ÖRNEK OLAY // {vaka_etiket}", 44)
    make_image._rozet_ciz(draw, kenar, ku, rozet_metni, bg_color=(32, 35, 42), fg_color=RENK_BEYAZ, font_boyut=20, max_w=azami_rozet_w)
    make_image._logo_yerlestir(canvas, beyaz=True, y=ku - 5, lw=logo_w, golge=True, kirmizi_zemin=False)

    alt_y = yer["alt_bar"]
    draw.line([(kenar, alt_y), (GENISLIK - kenar, alt_y)], fill=RENK_CIZGI_KOYU, width=1)
    f_kaynak_alt = make_image._font_yukle(FONT_MONO, 17)
    # Dayanak yalnızca başlığın üstündeki rozette; alt bilgide tekrar edilmez
    draw.text((kenar, alt_y + 26), "EDM YAPI & GAYRİMENKUL // ÖRNEK OLAY", font=f_kaynak_alt, fill=RENK_KURSUN)
    if sayfa_no and str(sayfa_no).strip():
        sf = make_image._font_yukle(FONT_MONO_BOLD, 20)
        draw.text((GENISLIK - kenar - draw.textbbox((0, 0), sayfa_no, font=sf)[2], alt_y + 26), sayfa_no, font=sf, fill=RENK_BEYAZ)

    # Kırmızı "KAYDIRIN" şeridi kaldırıldı: kaydırma işareti diğer formatlardaki gibi
    # sayfa numarasındaki "›" (aynı bilgi iki yerde tekrarlanıyordu); alan olaya kalır.
    ust_sinir = yer["ust"] - 15
    dayanak_var = bool((yargitay_kaynak or "").strip())
    rozet_payi = 46 if dayanak_var else 0
    kullanilabilir_orta_h = (alt_y - 40) - ust_sinir - rozet_payi

    # Kaydırma şeridinin boşalttığı alan kullanılsın: başlık 88, olay 38'den başlar
    punto_manset = 88
    punto_olay = 38
    while punto_manset >= 52:
        f_manset_test = make_image._font_yukle(FONT_FRAUNCES, punto_manset)
        leading_manset_test = punto_manset + 16
        manset_satirlar_test = make_image._metin_sar(manset, f_manset_test, kullanilabilir_w, draw)
        h_manset_test = len(manset_satirlar_test) * leading_manset_test

        f_olay_test = make_image._font_yukle(FONT_SANS_MEDIUM, punto_olay)
        leading_olay_test = punto_olay + 18
        olay_satirlar_test = make_image._metin_sar(olay_detay, f_olay_test, kullanilabilir_w, draw)
        h_olay_test = len(olay_satirlar_test) * leading_olay_test

        if (h_manset_test + 28 + 32 + 36 + h_olay_test) <= kullanilabilir_orta_h:
            punto_manset_final = punto_manset
            leading_manset = leading_manset_test
            manset_satirlar = manset_satirlar_test
            punto_olay_final = punto_olay
            leading_olay = leading_olay_test
            olay_satirlar = olay_satirlar_test
            break
        if punto_manset > 56:
            punto_manset -= 4
        elif punto_olay > 26:
            punto_olay -= 2
        else:
            punto_manset -= 4
    else:
        # Hiçbir punto birleşimi sığmadı: en küçük puntoyla basmak kutunun altına taşırdı
        raise TasmaHatasi(f"Örnek olay: başlık ({len(manset)}) ve olay ({len(olay_detay)} karakter) ilk slayta sığmadı")

    f_manset = make_image._font_yukle(FONT_FRAUNCES, punto_manset_final)
    f_etiket = make_image._font_yukle(FONT_MONO_BOLD, 21)
    f_olay = make_image._font_yukle(FONT_SANS_MEDIUM, punto_olay_final)

    h_manset = len(manset_satirlar) * leading_manset
    h_olay = len(olay_satirlar) * leading_olay
    toplam_orta_h = rozet_payi + h_manset + 28 + 32 + 36 + h_olay
    curr_y = ust_sinir + max(0, (kullanilabilir_orta_h + rozet_payi - toplam_orta_h) // 3)

    # "EMSAL İÇTİHAT" etiketi BDDK kararını bile mahkeme içtihadı gibi gösteriyordu (#157).
    # Dayanak yoksa rozet de yok (eskiden boş "DAYANAK //" basılıyordu).
    if dayanak_var:
        emsal_etiket = make_image._rozet_kirp(f"DAYANAK // {make_image.tr_buyuk(yargitay_kaynak)}", 60)
        make_image._rozet_ciz(draw, kenar, curr_y, emsal_etiket, bg_color=RENK_LOGO_KIRMIZI, fg_color=RENK_BEYAZ, font_boyut=17, max_w=kullanilabilir_w)
        curr_y += 46

    for s in manset_satirlar:
        draw.text((kenar, curr_y), s, font=f_manset, fill=RENK_BEYAZ)
        curr_y += leading_manset
    curr_y += 16

    draw.line([(kenar, curr_y), (GENISLIK - kenar, curr_y)], fill=RENK_CIZGI_KOYU, width=2)
    curr_y += 28

    # Anlatılan tipik bir örnek; mahkemeye yansımış gibi sunmak yanıltıcıydı
    draw.text((kenar, curr_y), "// ÖRNEK OLAY:", font=f_etiket, fill=RENK_KURSUN)
    curr_y += 36
    for s in olay_satirlar:
        draw.text((kenar, curr_y), s, font=f_olay, fill=(225, 230, 240))
        curr_y += leading_olay


    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


def uret_vaka_slayt2(
    cikti_yolu: Path,
    vaka_kodu: str,
    yargitay_hukmu: str,
    cikarilacak_ders: str,
    sayfa_no: str = "02 / 02",
    rozet_baslik: Optional[str] = None,
    hukum_baslik: Optional[str] = None,
    ders_baslik: Optional[str] = None,
    alt_arsiv_metni: Optional[str] = None,
) -> Path:
    canvas = Image.new("RGB", (GENISLIK, YUKSEKLIK), RENK_MUREKKEP)
    canvas = make_image._filigran_uygula(canvas, acik_zemin=False)
    draw = ImageDraw.Draw(canvas)

    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]

    logo_w = 285
    logo_x = GENISLIK - kenar - logo_w
    azami_rozet_w = logo_x - kenar - 30
    vaka_etiket = _vaka_etiketi_temizle(vaka_kodu)
    rozet_metni = rozet_baslik or make_image._rozet_kirp(f"ÖRNEK OLAY // {vaka_etiket} — SONUÇ", 46)
    make_image._rozet_ciz(draw, kenar, ku, rozet_metni, bg_color=RENK_LOGO_KIRMIZI, fg_color=RENK_BEYAZ, font_boyut=20, max_w=azami_rozet_w)
    make_image._logo_yerlestir(canvas, beyaz=True, y=ku - 5, lw=logo_w, golge=True, kirmizi_zemin=False)

    alt_y = yer["alt_bar"]
    draw.line([(kenar, alt_y), (GENISLIK - kenar, alt_y)], fill=RENK_CIZGI_KOYU, width=1)
    # "Hukuk arşivi" avukatlık algısı yaratıyordu; biz emlak ofisiyiz
    alt_txt = alt_arsiv_metni or "EDM YAPI & GAYRİMENKUL // ÖRNEK OLAY"
    draw.text((kenar, alt_y + 26), alt_txt, font=make_image._font_yukle(FONT_MONO, 18), fill=RENK_KURSUN)
    if sayfa_no and str(sayfa_no).strip():
        sf = make_image._font_yukle(FONT_MONO_BOLD, 20)
        draw.text((GENISLIK - kenar - draw.textbbox((0, 0), sayfa_no, font=sf)[2], alt_y + 26), sayfa_no, font=sf, fill=RENK_BEYAZ)

    punto_ders = 29
    leading_ders = 41
    f_ders_govde = make_image._font_yukle(FONT_SANS_BOLD, punto_ders)
    ders_satirlar = make_image._metin_sar(cikarilacak_ders, f_ders_govde, kullanilabilir_w - 56, draw)

    if len(ders_satirlar) > 3:
        punto_ders = 25
        leading_ders = 35
        f_ders_govde = make_image._font_yukle(FONT_SANS_BOLD, punto_ders)
        ders_satirlar = make_image._metin_sar(cikarilacak_ders, f_ders_govde, kullanilabilir_w - 56, draw)

    f_ders_etiket = make_image._font_yukle(FONT_MONO_BOLD, 21)
    h_kutu = (54 + (len(ders_satirlar) * leading_ders) + 20) if (cikarilacak_ders or "").strip() else 0
    kutu_alt_bosluk = 26
    kutu_y = alt_y - kutu_alt_bosluk - h_kutu

    ust_sinir = yer["ust"] - 10
    mevcut_hukum_h = (kutu_y - 28) - ust_sinir

    # Sığan EN BÜYÜK punto: kısa hükümde 54'te kalınca sayfanın yarısı boş kalıyordu (2026-10-07 ölçümü:
    # gövde dolulukla %24); uzun hükümde döngü eskisi gibi küçültür.
    punto_hukum = 62
    while punto_hukum >= 30:
        f_hukum_test = make_image._font_yukle(FONT_FRAUNCES, punto_hukum)
        leading_hukum_test = int(punto_hukum * 1.32)
        hukum_satirlar_test = make_image._metin_sar(yargitay_hukmu, f_hukum_test, kullanilabilir_w, draw)
        h_hukum_test = len(hukum_satirlar_test) * leading_hukum_test
        if (36 + 22 + h_hukum_test) <= mevcut_hukum_h:
            punto_hukum_final = punto_hukum
            leading_hukum = leading_hukum_test
            hukum_satirlar = hukum_satirlar_test
            h_hukum = h_hukum_test
            break
        punto_hukum -= 2
    else:
        raise TasmaHatasi(f"Örnek olay: sonuç ({len(yargitay_hukmu)}) ve ders ({len(cikarilacak_ders or '')} karakter) ikinci slayta sığmadı")

    f_etiket = make_image._font_yukle(FONT_MONO_BOLD, 22)
    f_hukum = make_image._font_yukle(FONT_FRAUNCES, punto_hukum_final)

    hukum_blok_h = 36 + 18 + h_hukum
    # Blok, rozet ile ders kutusu arasındaki boşlukta dikey ortalanır (tepeye yapışık bırakınca orta boştu)
    curr_y = ust_sinir + max(0, (mevcut_hukum_h - hukum_blok_h) // 2 - make_image.OPTIK_KALDIRMA)
    # Belirli bir karar yokken "Yargıtay'ın verdiği kesin hüküm" demek yanıltıcı
    # (#157, 2026-09-21). Model artık karar numarası uyduramıyor; etiket de uydurmasın.
    etiket_txt = hukum_baslik or "KANUNA GÖRE SONUÇ"
    make_image._rozet_ciz(draw, kenar, curr_y, etiket_txt, bg_color=RENK_LOGO_KIRMIZI, fg_color=RENK_BEYAZ, font_boyut=17, max_w=kullanilabilir_w)
    curr_y += 44

    for s in hukum_satirlar:
        draw.text((kenar, curr_y), s, font=f_hukum, fill=RENK_BEYAZ)
        curr_y += leading_hukum

    if h_kutu:
        draw.rounded_rectangle([(kenar, kutu_y), (GENISLIK - kenar, kutu_y + h_kutu)], radius=12, fill=(28, 32, 42), outline=(55, 65, 85), width=1)
        draw.rounded_rectangle([(kenar, kutu_y), (kenar + 6, kutu_y + h_kutu)], radius=2, fill=RENK_KART_CUBUK)
        # Dava değil örnek olay: "bu davadan" yanıltıcıydı
        ders_etiket_txt = ders_baslik or "BU ÖRNEKTEN ÇIKARILACAK DERS:"
        draw.text((kenar + 28, kutu_y + 18), ders_etiket_txt, font=f_ders_etiket, fill=RENK_KART_ETIKET)

        dy = kutu_y + 52
        for s in ders_satirlar:
            draw.text((kenar + 28, dy), s, font=f_ders_govde, fill=RENK_BEYAZ)
            dy += leading_ders

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


# =============================================================================
# 4. FORMAT: NET CEVAP REHBERİ / SORU-CEVAP
# =============================================================================
def uret_net_cevap_tek_kare(cikti_yolu: Path, kategori: str, soru: str, net_cevap: str, aciklama: str, tavsiye_metin: str) -> Path:
    w, h = GENISLIK, YUKSEKLIK
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    r1, g1, b1 = RENK_MUREKKEP  # Üstte Derin Mürekkep
    r2, g2, b2 = 255, 255, 255  # Altta Beyaz
    y_start = 480
    y_end = 640
    arr[:y_start, :] = [r1, g1, b1]
    for y in range(y_start, y_end):
        t = (y - y_start) / (y_end - y_start)
        s = t * t * (3 - 2 * t)
        arr[y, :] = [int(r1 + (r2 - r1) * s), int(g1 + (r2 - g1) * s), int(b1 + (r2 - b1) * s)]
    arr[y_end:, :] = [r2, g2, b2]

    canvas = Image.fromarray(arr)
    yer = make_image._yerlesim()
    kenar = yer["kenar"]
    kullanilabilir_w = GENISLIK - (2 * kenar)
    ku = yer["kronik_ust"]
    alt_bar_y = yer["alt_bar"]

    img_temp = Image.new("RGB", (10, 10))
    d_temp = ImageDraw.Draw(img_temp)

    # 1. EDM Uzman Tavsiyesi Kartı (Alta Dayalı - Altın Sarısı Vurgu)
    f_tavsiye_baslik = make_image._font_yukle(FONT_MONO_BOLD, 20)
    f_tavsiye_govde = make_image._font_yukle(FONT_SANS_BOLD, 26)
    tavsiye_satirlar = make_image._metin_sar(tavsiye_metin or "", f_tavsiye_govde, kullanilabilir_w - 56, d_temp)
    if len(tavsiye_satirlar) > 3:
        f_tavsiye_govde = make_image._font_yukle(FONT_SANS_BOLD, 24)
        tavsiye_satirlar = make_image._metin_sar(tavsiye_metin or "", f_tavsiye_govde, kullanilabilir_w - 56, d_temp)
    leading_tavsiye = 38
    h_kutu = 52 + (len(tavsiye_satirlar) * leading_tavsiye) + 20
    kutu_y = alt_bar_y - 26 - h_kutu

    # 2. Cevap Rozeti ve Açıklama Metni Alanı (Alt Beyaz Alan)
    # Cevap biraz daha aşağıda başlasın: y_end + 35
    cevap_y = y_end + 35

    # Açıklama Metni: Dinamik Punto (36px - 42px) + Paragraf Başı Boşluğu
    beyaz_alan_h = (kutu_y - 20) - (cevap_y + 60)
    best_punto = 38
    best_satirlar = []
    best_line_h = 52
    best_indent = 60

    for punto_test in (42, 40, 38, 36):
        f_test = make_image._font_yukle(FONT_SANS_MEDIUM, punto_test)
        lh_test = int(punto_test * 1.36)
        ind_test = int(punto_test * 1.6)

        d_words = (aciklama or "").split()
        cand_lines = []
        c_line = []
        for word in d_words:
            cand_str = (" ".join(c_line + [word])) if c_line else word
            max_w = (kullanilabilir_w - ind_test) if len(cand_lines) == 0 else kullanilabilir_w
            if d_temp.textbbox((0, 0), cand_str, font=f_test)[2] <= max_w:
                c_line.append(word)
            else:
                if c_line:
                    cand_lines.append(" ".join(c_line))
                c_line = [word]
        if c_line:
            cand_lines.append(" ".join(c_line))

        h_calc = len(cand_lines) * lh_test
        if h_calc <= (beyaz_alan_h - 10):
            best_punto = punto_test
            best_satirlar = cand_lines
            best_line_h = lh_test
            best_indent = ind_test
            break

    f_aciklama = make_image._font_yukle(FONT_SANS_MEDIUM, best_punto)
    aciklama_satirlar = best_satirlar if best_satirlar else make_image._metin_sar(aciklama or "", f_aciklama, kullanilabilir_w, d_temp)
    line_h_aciklama = best_line_h
    indent_px = best_indent
    aciklama_y = cevap_y + 60

    # 3. Filigran Katmanı (Üstte şık soru işareti, altta paragraf başı '“' tırnak filigranı)
    overlay = Image.new("RGBA", (GENISLIK, YUKSEKLIK), (255, 255, 255, 0))
    overlay_draw = ImageDraw.Draw(overlay)

    # Üst koyu alan soru işareti filigranı
    f_soru_mark = make_image._font_yukle(FONT_FRAUNCES, 280)
    overlay_draw.text((GENISLIK - 240, ku + 50), "?", font=f_soru_mark, fill=(255, 255, 255, 28))

    # Alt beyaz alan paragraf başı '“' filigranı
    f_quote_size = int(best_punto * 1.85)
    f_quote = make_image._font_yukle(FONT_FRAUNCES, f_quote_size)
    overlay_draw.text((kenar + 2, aciklama_y - int(best_punto * 0.22)), "“", font=f_quote, fill=(18, 19, 22, 55))

    canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(canvas)

    # Header: Sol üstte Net Cevap rozeti, sağ üstte EDM Logosu
    kat_temiz = kategori_temizle(kategori)
    logo_x = GENISLIK - kenar - 285
    make_image._rozet_ciz(
        draw, kenar, ku,
        make_image._rozet_kirp(f"NET CEVAP // {make_image.tr_buyuk(kat_temiz)}", 44),
        bg_color=RENK_LOGO_KIRMIZI, fg_color=RENK_BEYAZ, font_boyut=20, max_w=logo_x - kenar - 30,
    )
    make_image._logo_yerlestir(canvas, beyaz=True, y=ku - 5, lw=285, golge=True, kirmizi_zemin=False)

    # Soru Metni: Üst Koyu Alanda (Fraunces Beyaz, dinamik punto)
    koyu_alan_h = y_start - (ku + 75)
    punto_soru = 62
    while punto_soru >= 44:
        f_s_test = make_image._font_yukle(FONT_FRAUNCES, punto_soru)
        lh_s_test = int(punto_soru * 1.25)
        s_test_satirlar = make_image._metin_sar(soru or "", f_s_test, kullanilabilir_w, draw)
        if len(s_test_satirlar) * lh_s_test <= koyu_alan_h - 20:
            break
        punto_soru -= 2

    f_soru = make_image._font_yukle(FONT_FRAUNCES, punto_soru)
    line_h_soru = int(punto_soru * 1.25)
    soru_satirlar = make_image._metin_sar(soru or "", f_soru, kullanilabilir_w, draw)
    h_soru = len(soru_satirlar) * line_h_soru
    sy = ku + 75 + max(10, (koyu_alan_h - h_soru) // 2)

    for s in soru_satirlar:
        draw.text((kenar, sy), s, font=f_soru, fill=RENK_BEYAZ)
        sy += line_h_soru

    # Cevap Rozeti (Alt Beyaz Alanda)
    make_image._rozet_ciz(draw, kenar, cevap_y, net_cevap, bg_color=RENK_MUREKKEP, fg_color=RENK_BEYAZ, font_boyut=22, max_w=kullanilabilir_w)

    # Açıklama Metni Çizimi (İlk satır girintili)
    ay = aciklama_y
    for i, s in enumerate(aciklama_satirlar):
        x_pos = kenar + (indent_px if i == 0 else 0)
        draw.text((x_pos, ay), s, font=f_aciklama, fill=RENK_MUREKKEP)
        ay += line_h_aciklama

    # EDM Uzman Tavsiyesi Kartı (Alta dayalı - Altın Sarısı Vurgu)
    draw.rounded_rectangle([(kenar, kutu_y), (GENISLIK - kenar, kutu_y + h_kutu)], radius=12, fill=RENK_MUREKKEP, outline=(50, 53, 62), width=1)
    draw.rounded_rectangle([(kenar, kutu_y), (kenar + 6, kutu_y + h_kutu)], radius=2, fill=RENK_KART_CUBUK)
    draw.text((kenar + 28, kutu_y + 18), "EDM UZMAN TAVSİYESİ:", font=f_tavsiye_baslik, fill=RENK_KART_ETIKET)
    ty = kutu_y + 52
    for s in tavsiye_satirlar:
        draw.text((kenar + 28, ty), s, font=f_tavsiye_govde, fill=RENK_BEYAZ)
        ty += leading_tavsiye

    # Footer
    draw.line([(kenar, alt_bar_y), (GENISLIK - kenar, alt_bar_y)], fill=RENK_CIZGI_ACIK, width=1)
    draw.text((kenar, alt_bar_y + 26), "EDM YAPI & GAYRİMENKUL // NET CEVAP REHBERİ", font=make_image._font_yukle(FONT_MONO, 19), fill=RENK_KURSUN)
    draw.text((GENISLIK - kenar - 170, alt_bar_y + 26), "TEK KARE / CEVAP", font=make_image._font_yukle(FONT_MONO_BOLD, 19), fill=RENK_MUREKKEP)

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


# =============================================================================
# 4b. NET CEVAP KAPAĞI (2026-09-24)
# =============================================================================
def _cumle_duzeni(metin: str) -> str:
    """Tamamı büyük harfle gelen metni cümle düzenine çeker (Türkçe İ/ı doğru)."""
    harfler = [c for c in metin if c.isalpha()]
    if not harfler or not all(c.isupper() for c in harfler):
        return metin
    kucuk = metin.replace("I", "ı").replace("İ", "i").lower()

    def buyut(m: "re.Match[str]") -> str:
        h = m.group(2)
        return m.group(1) + ("İ" if h == "i" else h.upper())

    # Metnin ve her cümlenin ilk harfi büyük ("Hayır. Önce …")
    return re.sub(r"(^|[.!?]\s+)(\w)", buyut, kucuk)


def uret_net_cevap_kapak(
    cikti_yolu: Path,
    kategori: str,
    soru: str,
    net_cevap: str,
    gerekce: str,
    sayfa_no: str = "01 / 01",
    olcu: str = "besleme",
) -> Path:
    """Net Cevap kapağı: soru küçük, CEVAP sayfanın en büyük yazısı.

    Eski tek kare tasarımda cevap, sorunun altında 22 piksellik mono bir
    şeritteydi — formatın varlık sebebi olan cevap telefonda okunmuyordu
    (2026-09-24 denetimi). Kağıt zemin, mürekkep yazı; kırmızı yalnızca
    cevabın üstündeki kısa çizgide (marka oranı %5 kırmızı).
    """
    cevap = re.sub(r"^\s*CEVAP\s*[:：]\s*", "", net_cevap or "", flags=re.IGNORECASE).strip()
    cevap = _cumle_duzeni(cevap)
    soru = (soru or "").strip()
    gerekce = (gerekce or "").strip()

    with make_image.tuval(olcu):
        canvas, draw, p = make_image._slayt_cercevesi(
            "kagit", f"NET CEVAP // {make_image.tr_buyuk(kategori_temizle(kategori))}",
            "EDM YAPI & GAYRİMENKUL // NET CEVAP", sayfa_no,
        )
        yer = make_image._yerlesim()
        kenar = yer["kenar"]
        genislik = make_image.GENISLIK - 2 * kenar
        ust, alt = yer["ust"], yer["alt"]
        alan = alt - ust

        def olc(metin: str, font_yolu: Path, punto: int, satir_carpani: float):
            f = make_image._font_yukle(font_yolu, punto)
            satirlar = make_image._metin_sar(metin, f, genislik, draw) if metin else []
            return f, satirlar, int(punto * satir_carpani)

        secim = None
        # Kısa cevap daha iri (128px'e kadar), gerekçe 40px'e kadar büyür
        for c_p in range(128, 51, -4):
            for s_p, g_p in ((48, 40), (46, 36), (42, 34), (38, 31), (36, 29)):
                fs, ss, lhs = olc(soru, FONT_FRAUNCES, s_p, 1.22)
                fc, sc, lhc = olc(cevap, FONT_FRAUNCES, c_p, 1.1)
                fg, sg, lhg = olc(gerekce, FONT_SANS_MEDIUM, g_p, 1.42)
                h = len(ss) * lhs + 34 + 8 + 40 + len(sc) * lhc + (44 + len(sg) * lhg if sg else 0)
                if h <= alan and len(sc) <= 5 and len(ss) <= 3:
                    secim = (fs, ss, lhs, fc, sc, lhc, fg, sg, lhg, h)
                    break
            if secim:
                break
        if secim is None:
            # Eskiden gerekçe sessizce kısaltılıyordu: okur yarım cümle görürdü
            raise TasmaHatasi(f"Net Cevap: soru ({len(soru)}), cevap ({len(cevap)}) ve gerekçe ({len(gerekce)} karakter) kapağa sığmadı")
        fs, ss, lhs, fc, sc, lhc, fg, sg, lhg, h = secim

        # İri "?" filigranı sağ üstte, kireç tonunda
        overlay = Image.new("RGBA", (make_image.GENISLIK, make_image.YUKSEKLIK), (0, 0, 0, 0))
        ImageDraw.Draw(overlay).text(
            (make_image.GENISLIK - kenar - 190, ust - 60), "?",
            font=make_image._font_yukle(FONT_FRAUNCES, 300), fill=(18, 19, 22, 16),
        )
        canvas = Image.alpha_composite(canvas.convert("RGBA"), overlay).convert("RGB")
        draw = ImageDraw.Draw(canvas)

        y = ust + max(0, (alan - h) * 2 // 5)
        for satir in ss:
            draw.text((kenar, y), satir, font=fs, fill=p["govde"])
            y += lhs
        y += 34
        draw.rectangle([(kenar, y), (kenar + 96, y + 8)], fill=make_image.RENK_KIRMIZI)
        y += 8 + 40
        for satir in sc:
            draw.text((kenar, y), satir, font=fc, fill=p["ana"])
            y += lhc
        if sg:
            y += 44
            for satir in sg:
                draw.text((kenar, y), satir, font=fg, fill=p["govde"])
                y += lhg

    cikti_yolu.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(cikti_yolu, "JPEG", quality=95)
    return cikti_yolu


# =============================================================================
# OTOMATİK ŞABLON SEÇİCİ VE ÜRETİCİ DİSPATCHER
# =============================================================================
def _ilk_dolu(*degerler: Any) -> str:
    for d in degerler:
        if isinstance(d, str) and d.strip():
            return d.strip()
    return ""


def _kartlar(veri: Dict[str, Any]) -> List[Dict[str, Any]]:
    s2 = veri.get("slayt_2_detay") or {}
    if not isinstance(s2, dict):
        return []
    kartlar = [k for k in (s2.get("kartlar") or []) if isinstance(k, dict)]
    if not kartlar:
        kartlar = [k for k in (s2.get("kart_1"), s2.get("kart_2")) if isinstance(k, dict)]
    return kartlar


def _adimlar(veri: Dict[str, Any]) -> List[Dict[str, str]]:
    s3 = veri.get("slayt_3_cozum") or {}
    ham = s3.get("maddeler") if isinstance(s3, dict) else None
    sonuc: List[Dict[str, str]] = []
    for i, m in enumerate(ham or [], start=1):
        if isinstance(m, dict) and _ilk_dolu(m.get("baslik"), m.get("aciklama")):
            sonuc.append({"no": str(m.get("no") or f"{i:02d}"), "baslik": _ilk_dolu(m.get("baslik")),
                          "aciklama": _ilk_dolu(m.get("aciklama"))})
        elif isinstance(m, str) and m.strip():
            baslik, _, aciklama = m.partition(":")
            sonuc.append({"no": f"{i:02d}", "baslik": baslik.strip(), "aciklama": aciklama.strip()})
    return sonuc[:5]


def _sayfa(sira: int, toplam: int) -> str:
    if make_image.YUKSEKLIK >= 1700:
        return ""
    etiket = f"{sira:02d} / {toplam:02d}"
    return etiket if sira >= toplam else f"{etiket}  ›"


def _devam_slaytlari(
    veri: Dict[str, Any],
    adimlar: List[Dict[str, str]],
    cikti_dizini: Path,
    cikti_onek: str,
    bas_sira: int,
    toplam: int,
    olcu: str = "besleme",
) -> List[Path]:
    """Format kapağından sonraki slaytlar: her adım ayrı sayfa + kapanış.

    Tek kare formatlar (Nedir Doğrusu, Net Cevap, Vaka) her kanalda en düşük
    erişimdeydi; çok slaytlı B1 en yüksekti (2026-09-24 denetimi). Adımlar
    kağıt zeminde — akış mürekkep ve kırmızıya boğuluyordu.
    """
    yollar: List[Path] = []
    normal = make_image.veriyi_normalize_et(veri)
    vurgu = (veri.get("slayt_3_cozum") or {}).get("baslik_vurgu") if isinstance(veri.get("slayt_3_cozum"), dict) else ""
    rozet = _ilk_dolu(vurgu if rozet_okunur_mu(vurgu) else "",
                      veri.get("rozet_metni"), "ATILACAK ADIMLAR")
    iri = make_image.adim_iri_mi(adimlar)
    with make_image.tuval(olcu):
        hiza = make_image.adim_blok_yuksekligi(adimlar, iri)
        for i, m in enumerate(adimlar):
            sira = bas_sira + i
            yol = cikti_dizini / f"{cikti_onek}_{sira:02d}_adim.jpg"
            yollar.append(make_image.slayt_adim(
                "kagit", rozet, m["no"], m["baslik"], m["aciklama"], len(adimlar),
                "EDM YAPI & GAYRİMENKUL // DANIŞMANLIK", _sayfa(sira, toplam), yol, iri=iri, hiza_yuksekligi=hiza,
            ))
        normal["_toplam_slayt"] = toplam
        yol = cikti_dizini / f"{cikti_onek}_{toplam:02d}_kapanis.jpg"
        yollar.append(make_image.slayt_kapanis(normal, _sayfa(toplam, toplam), yol))
    return yollar


@make_image._gorsel_girdisi
def slaytlari_uret(
    veri: Dict[str, Any],
    cikti_dizini: Optional[Path] = None,
    cikti_onek: str = "post",
    format_turu: Optional[str] = None,
    olcu: str = "besleme",
) -> List[Path]:
    """İçerik verisinden formatın slaytlarını üretir.

    Sözlük tek karedir. Nedir Doğrusu, Net Cevap ve Vaka kendi kapak(lar)ının
    ardından adım slaytlarına ve kapanışa açılır. Tanınmayan biçim standart
    B1 carousel'e gider.

    Zorunlu alan yoksa `EksikIcerik` fırlatır — koddaki genel cümleyle doldurmaz.
    """
    if cikti_dizini is None:
        cikti_dizini = config.yol_al("data/output/gonderiler")
    cikti_dizini = Path(cikti_dizini)
    cikti_dizini.mkdir(parents=True, exist_ok=True)

    format_turu = str(format_turu or veri.get("format_turu") or veri.get("format") or "").lower()
    kat_ham = veri.get("kategori") or veri.get("kategori_kodu") or "TAPU VE HUKUK"
    kategori = kategori_temizle(kat_ham)
    brief = veri.get("_brief", {}) or {}
    kartlar = _kartlar(veri)
    adimlar = _adimlar(veri)

    global GENISLIK, YUKSEKLIK
    with make_image.tuval(olcu):
        GENISLIK = make_image.GENISLIK
        YUKSEKLIK = make_image.YUKSEKLIK

        # 1. SÖZLÜK — tek veya iki kare (kullanıcı kuralı: örnek, detay veya görsel varsa 2 slayt)
        if format_turu in ("sozluk", "sozluk_uret") or ("terim" in veri and ("tanim_metni" in veri or "tanim" in veri)):
            terim = _ilk_dolu(veri.get("terim"), veri.get("manset_vurgu"))
            tanim = _ilk_dolu(veri.get("tanim_metni"), veri.get("tanim"), veri.get("spot"))
            if not terim or not tanim:
                raise EksikIcerik("Sözlük: terim ya da tanım üretilmedi")
            # Liste yerine düz metin gelirse karakter karakter bölünmesin
            maddeler = _madde_listesi(veri.get("puf_maddeleri") or veri.get("maddeler"))
            if not maddeler:
                maddeler = [f"{a['baslik']}: {a['aciklama']}".strip(": ") for a in adimlar[:3]]

            # Kullanıcı direktifi: Sözlük varsayılan olarak kesinlikle TEK karedir ("gerekmiyosa 2. sayfa olmasın direkt vazgeçtim").
            # Yalnızca açıkça iki_sayfa=True veya detay_sayfasi=True istenirse 2. slayt üretilir.
            iki_sayfa = bool(veri.get("iki_sayfa") or veri.get("detay_sayfasi"))

            if iki_sayfa:
                toplam = 2
                p1 = cikti_dizini / f"{cikti_onek}_01_sozluk.jpg"
                p2 = cikti_dizini / f"{cikti_onek}_02_sozluk_detay.jpg"
                uret_sozluk(p1, terim=terim, kategori=kategori, tanim_metni=tanim, puf_maddeleri=maddeler, sayfa_no=_sayfa(1, toplam),
                            kutu_etiketi=sozluk_kutu_etiketi(veri.get("kategori_kodu")))
                ornek_baslik = _ilk_dolu(veri.get("ornek_baslik"), veri.get("detay_baslik"), "SAHADAN UYGULAMA VE DETAYLAR")
                uygulama_notu = _ilk_dolu(veri.get("uygulama_notu"), veri.get("dikkat_notu"), (maddeler[0] if maddeler else ""))
                ornek_detay = _ilk_dolu(veri.get("ornek"), veri.get("ornek_detay"), veri.get("ornek_metin"),
                                        veri.get("ornek_olay"), veri.get("detay"), tanim)
                anlatim_maddeleri = veri.get("anlatim_maddeleri") or veri.get("ornek_maddeleri") or veri.get("detay_maddeleri")
                uret_sozluk_detay(
                    p2,
                    terim=terim,
                    kategori=kategori,
                    ornek_baslik=ornek_baslik,
                    ornek_detay=ornek_detay,
                    uygulama_notu=uygulama_notu,
                    maddeler=anlatim_maddeleri,
                    sayfa_no=_sayfa(2, toplam),
                )
                log.info("Format üretildi (SÖZLÜK, 2 slayt - metin odaklı): %s, %s", p1, p2)
                return [p1, p2]

            p1 = cikti_dizini / f"{cikti_onek}_sozluk.jpg"
            uret_sozluk(p1, terim=terim, kategori=kategori, tanim_metni=tanim, puf_maddeleri=maddeler,
                        kutu_etiketi=sozluk_kutu_etiketi(veri.get("kategori_kodu")))
            log.info("Format üretildi (SÖZLÜK, 1 slayt): %s", p1)
            return [p1]

        # 2. NEDİR DOĞRUSU
        if format_turu in ("nedir_dogrusu", "dogrusu", "yaygin_yanlis") or ("yanlis_metin" in veri and "dogru_metin" in veri):
            yanlis = _ilk_dolu(veri.get("yanlis_metin"), veri.get("yanlis"), (kartlar[0].get("aciklama") if kartlar else ""), veri.get("kanca"))
            dogru = _ilk_dolu(veri.get("dogru_metin"), veri.get("dogru"), veri.get("altin_kural"), (kartlar[1].get("aciklama") if len(kartlar) > 1 else ""), veri.get("spot"), veri.get("manset"))
            if not yanlis or not dogru:
                raise EksikIcerik("Nedir Doğrusu: yanlış inanış ya da doğrusu üretilmedi")
            toplam = 1 + len(adimlar) + 1
            p1 = cikti_dizini / f"{cikti_onek}_01_nedir_dogrusu.jpg"
            konu = kategori_temizle(veri.get("konu") or veri.get("rozet_metni") or kat_ham)
            uret_nedir_dogrusu(p1, konu=konu, yanlis_metin=yanlis, dogru_metin=dogru,
                               altin_kural=_ilk_dolu(veri.get("altin_kural")), sayfa_no=_sayfa(1, toplam))
            yollar = [p1] + _devam_slaytlari(veri, adimlar, cikti_dizini, cikti_onek, 2, toplam, olcu=olcu)
            log.info("Format üretildi (NEDİR DOĞRUSU, %d slayt)", len(yollar))
            return yollar

        # 3. NET CEVAP
        if format_turu in ("net_cevap", "soru", "kim_hakli") or ("soru" in veri and "net_cevap" in veri and "aciklama" in veri):
            soru = _ilk_dolu(
                veri.get("soru"),
                veri.get("soru_metni"),
                veri.get("manset"),
                veri.get("baslik"),
                veri.get("kanca"),
                (f"{veri.get('konu', '')}?" if veri.get("konu") else None),
            )
            cevap = _ilk_dolu(
                veri.get("net_cevap"),
                veri.get("cevap"),
                veri.get("yanit"),
                veri.get("hukum"),
                veri.get("spot"),
                " ".join(x for x in (veri.get("manset_vurgu"), veri.get("manset_parca_2")) if x),
            )
            if not soru or not cevap:
                raise EksikIcerik("Net Cevap: soru ya da cevap üretilmedi")
            if not soru.endswith("?"):
                soru += "?"
            tavsiye = _ilk_dolu(veri.get("tavsiye_metin"), veri.get("tavsiye"), veri.get("uzman_notu"))
            if not adimlar and tavsiye:
                adimlar = [{"no": "01", "baslik": "Ne yapmalı", "aciklama": tavsiye}]
            toplam = 1 + len(adimlar) + 1
            p1 = cikti_dizini / f"{cikti_onek}_01_net_cevap.jpg"
            uret_net_cevap_kapak(p1, kategori=kat_ham, soru=soru, net_cevap=cevap,
                                 gerekce=_ilk_dolu(veri.get("aciklama"), veri.get("gerekce"), veri.get("spot")), sayfa_no=_sayfa(1, toplam), olcu=olcu)
            yollar = [p1] + _devam_slaytlari(veri, adimlar, cikti_dizini, cikti_onek, 2, toplam, olcu=olcu)
            log.info("Format üretildi (NET CEVAP, %d slayt)", len(yollar))
            return yollar

        # 4. ÖRNEK OLAY (vaka)
        if format_turu in ("vaka", "emsal_karar") or ("yargitay_hukmu" in veri and "cikarilacak_ders" in veri):
            olay = _ilk_dolu(veri.get("olay_detay"), veri.get("olay"), veri.get("spot"), veri.get("aciklama"), veri.get("manset"))
            hukum = _ilk_dolu(veri.get("yargitay_hukmu"), veri.get("hukum"), veri.get("karar"), (kartlar[0].get("aciklama") if kartlar else ""), veri.get("uzman_notu"))
            if not olay or not hukum:
                raise EksikIcerik("Örnek olay: olay ya da kanuna göre sonuç üretilmedi")
            manset = _ilk_dolu(veri.get("manset"), " ".join(
                x for x in (veri.get("manset_parca_1"), veri.get("manset_vurgu"), veri.get("manset_parca_2")) if x))
            # Dayanak yalnızca içerikte ya da brief'te varsa; "Yargıtay Emsal İçtihadı" yedeği uydurmaydı
            kaynak = _ilk_dolu(veri.get("yargitay_kaynak"), veri.get("yasal_dayanak"), brief.get("mevzuat"))
            vaka_kodu = _vaka_etiketi_temizle(veri.get("vaka_kodu"), yedek=kat_ham)
            toplam = 2 + len(adimlar) + 1
            p1 = cikti_dizini / f"{cikti_onek}_01_vaka.jpg"
            p2 = cikti_dizini / f"{cikti_onek}_02_vaka.jpg"
            uret_vaka_slayt1(p1, vaka_kodu=vaka_kodu, yargitay_kaynak=kaynak, manset=manset or olay[:75],
                             olay_detay=olay, sayfa_no=_sayfa(1, toplam))
            uret_vaka_slayt2(p2, vaka_kodu=vaka_kodu, yargitay_hukmu=hukum,
                             cikarilacak_ders=_ilk_dolu(veri.get("cikarilacak_ders")), sayfa_no=_sayfa(2, toplam))
            yollar = [p1, p2] + _devam_slaytlari(veri, adimlar, cikti_dizini, cikti_onek, 3, toplam, olcu=olcu)
            log.info("Format üretildi (ÖRNEK OLAY, %d slayt)", len(yollar))
            return yollar

        # 5. DAILYBRIEF HABER FORMATI
        if format_turu in ("dailybrief", "haber", "haber_dailybrief") or veri.get("bicim") in ("haber", "B5"):
            foto_yolu = veri.get("foto_yolu") or veri.get("gorsel_yolu")
            slaytlar = make_image.haber_dailybrief_slaytlari_uret(
                haber=veri,
                cikti_dizini=cikti_dizini,
                cikti_onek=cikti_onek,
                olcu=olcu,
                foto_yolu=foto_yolu,
            )
            log.info("Format üretildi (HABER, %d slayt)", len(slaytlar))
            return slaytlar

        # Tanınmayan biçim: standart çok slaytlı carousel.
        return make_image.otorite_gonderi_slaytlari_uret(veri, cikti_onek=cikti_onek, olcu=olcu)
