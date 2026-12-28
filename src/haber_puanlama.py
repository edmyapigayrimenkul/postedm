"""
haber_puanlama.py — Haber Değerlendirme Motoru

Bir haberin EDM için paylaşmaya değer olup olmadığına karar verir ve kararı
AÇIKLAR. Tek bir sayı yerine adlandırılmış bileşenler üretir; böylece "bu haber
neden elendi" sorusu yanıtlanabilir.

Neden yeniden yazıldı — gerçek veriyle ölçülen üç kusur:

1. KAYNAK AĞIRLIĞI İÇERİĞİ EZİYORDU. Eski formül `onem = agirlik + sinyal`
   idi; ağırlık 7-10, sinyal 0-10. Sonuç: aynı Yargıtay kararı AA'dan geçiyor,
   Hürriyet'ten eleniyordu. "Silivri imar planı askıya çıktı" (EDM için
   olabilecek en değerli haber) eleniyor, genel bir faiz haberi geçiyordu.
   Kaynağın prestiji, O HABERİN değerli olduğunu söylemez.

2. TÜRKÇE EK YAPISI GÖZ ARDI EDİLİYORDU. `\\bev sahibi\\b` deseni
   "ev sahipleri"ni tutmuyor, `\\bkira\\b` "kiracının"ı tutmuyordu. Emlakkulisi
   beslemesinde "Ev sahipleri dikkat! Bu maddeyi kontrol etmeden tahliye davası
   açmayın" başlığı bu yüzden eleniyordu — oysa aradığımız içeriğin tarifi bu.

3. REKLAM GÜRÜLTÜSÜ SÜZÜLMÜYORDU. Emlak haber kaynaklarının yarısı proje
   tanıtımı ("X projesinde 6 milyon TL'den başlayan fiyatlarla satışta").
   İçinde "konut" geçtiği için süzgeçten geçiyorlardı.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from . import filtre

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Türkçe ek-duyarlı eşleşme
# ---------------------------------------------------------------------------

# Türkçe eklemeli bir dil: kök sabit kalır, ekler sona yapışır.
# "tapu" → tapuda, tapunun, tapuya, tapusuz; "kira" → kiralık, kiracı, kirada.
# Bu yüzden kelime sonu sınırı (\b) yerine EK TOLERANSLI desen kullanılıyor.
_EK_DESEN = r"(?:[a-zçğıöşü']{0,8})?(?=\b|[^a-zçğıöşü])"

# Kök eşleşmesinin yanlış kelimeyi yakaladığı bilinen durumlar.
# Emlakkulisi beslemesinde "Lego Kiraztepe'de 48 ay taksitle yazlık" başlığı
# "kira" köküne takılıyordu.
YANLIS_ESLESME = {
    "kira": ["kiraz", "kirazl", "kiraath"],
    "arsa": ["arsen"],
    "daire": ["dairesel"],
    "imar": ["imaj", "imalat", "imam"],
    "kat": ["katıl", "katk", "katil", "katman", "kate", "katr"],
    "emsal": ["emsalleri", "emsaline", "emsalinden"],
    "ev": [],          # "ev" tek başına çok kısa; aşağıda özel ele alınıyor
}

# Tek başına aranmayacak kadar kısa/yaygın kökler yalnızca tamlama içinde geçer
KISA_KOKLER = {"ev", "kat"}


# Türkçe ünsüz yumuşaması: sonu p/ç/t/k ile biten kök, ünlüyle başlayan ek
# alınca b/c/d/ğ'ye döner. "sahip" → "sahibi" ama "sahipleri".
# Bu yüzden kökün iki biçimi de aranmalı; birim testi bunu
# `terim_gecer("Ev sahipleri", "ev sahip")` vakasıyla yakaladı.
_YUMUSAMA = {"p": "b", "ç": "c", "t": "d", "k": "ğ"}


def _kok_varyantlari(kok: str) -> List[str]:
    varyantlar = [kok]
    if kok and kok[-1] in _YUMUSAMA:
        varyantlar.append(kok[:-1] + _YUMUSAMA[kok[-1]])
    # "k" çoğu zaman "ğ" yerine korunur (park → parkı); ters yönü de dene
    ters = {v: k for k, v in _YUMUSAMA.items()}
    if kok and kok[-1] in ters:
        varyantlar.append(kok[:-1] + ters[kok[-1]])
    return varyantlar


def _desen(kok: str) -> re.Pattern:
    govde = "|".join(re.escape(v) for v in _kok_varyantlari(kok.lower()))
    return re.compile(r"(?:^|[^a-zçğıöşü])(?:" + govde + r")" + _EK_DESEN, re.IGNORECASE)


_DESEN_ONBELLEK: Dict[str, re.Pattern] = {}


def terim_gecer(metin: str, kok: str) -> bool:
    """Kökün metinde (ekleriyle birlikte) geçip geçmediğini söyler."""
    kok = filtre.kucult(kok).strip()
    metin_k = filtre.kucult(metin)
    if kok in KISA_KOKLER and " " not in kok:
        # "ev" gibi kökler yalnızca tam kelime olarak sayılır; "evrak", "evlilik"
        # gibi kelimeler yanlış pozitif üretiyordu.
        return re.search(r"(?:^|[^a-zçğıöşü])" + re.escape(kok) + r"(?=\b|[^a-zçğıöşü])", metin_k) is not None

    if kok not in _DESEN_ONBELLEK:
        _DESEN_ONBELLEK[kok] = _desen(kok)
    if not _DESEN_ONBELLEK[kok].search(metin_k):
        return False

    for yanlis in YANLIS_ESLESME.get(kok, []):
        if yanlis in metin_k:
            # Yanlış eşleşme kelimesi dışında gerçek bir geçiş var mı
            temiz = re.sub(re.escape(yanlis) + r"[a-zçğıöşü']*", " ", metin_k)
            if not _DESEN_ONBELLEK[kok].search(temiz):
                return False
    return True


def _kacini_tutuyor(metin: str, kokler: List[str]) -> List[str]:
    return [k for k in kokler if terim_gecer(metin, k)]


# ---------------------------------------------------------------------------
# Terim kümeleri — her biri bir içerik sütununa bağlı (ICERIK-SISTEMI.md §3)
# ---------------------------------------------------------------------------

MEVZUAT = [
    "yargıtay", "danıştay", "kanun", "yönetmelik", "genelge", "tebliğ",
    "resmî gazete", "resmi gazete", "içtihat", "emsal karar", "mahkeme",
    "yasa", "düzenleme", "madde", "hüküm", "yürürlü",
]

EYLEM = [   # okuyanın bir şey YAPMASI gereken haberler
    "başvuru", "son tarih", "süre", "itiraz", "askıya çık", "askı",
    "beyan", "bildirim", "zorunlu", "ceza", "yaptırım", "muafiyet",
    "indirim", "istisna", "hak düşürücü", "ihtar", "dava aç",
]

# Sütun eşlemesi: haber bir sütuna oturmuyorsa bizim işimiz değildir
SUTUN_TERIMLERI: Dict[str, List[str]] = {
    "S1": ["tapu", "şufa", "önalım", "hisseli", "şerh", "kadastro", "miras",
           "intikal", "ipotek", "vekâlet", "vekalet", "kaparo", "temellük",
           "harç", "devir", "tescil", "iskân", "iskan", "kat mülkiyet", "kat irtifak",
           "izale-i şuyu", "ortaklığın gideril", "ecrimisil", "satış vaadi",
           "tapu iptal", "web tapu", "yetki belgesi", "elektronik ilan", "eids"],
    "S2": ["kiracı", "ev sahip", "kira", "tahliye", "depozito",
           "taahhütname", "tahliye taahhüt", "aidat", "kontrat", "kira artış", "tüfe",
           "kira tespit", "kira uyarlama", "arabulucu", "yönetim planı", "site yönetim",
           "ortak alan"],
    "S3": ["imar", "arsa", "tarla", "parsel", "emsal", "taks", "kaks",
           "ifraz", "tevhid", "tiny house", "ruhsat", "kamulaştırma",
           "tarım arazisi", "yapı kayıt", "kentsel dönüşüm", "rezerv yapı",
           "riskli yapı", "güçlendirme", "zemin etüdü", "imar plan", "askı süre",
           "milli emlak", "hazine arazi", "deprem yönetmeli", "yapı denetim",
           "dask", "zorunlu deprem", "yarısı bizden", "metro", "hızlı tren",
           "otoyol", "ulaşım proje", "organize sanayi", "osb", "lojistik merkez",
           "altyapı", "belediye meclis", "belediye proje", "köprü", "kavşak",
           "tramvay", "marmaray", "yht", "sanayi bölge", "toplu taşıma", "hal",
           "kent lokantası", "sahil düzenle"],
    "S4": ["konut fiyat", "metrekare", "m2", "kira çarpan", "getiri",
           "konut satış", "faiz", "konut kredisi", "mortgage", "enflasyon", "amortisman",
           "değer artış", "emlak vergisi", "rayiç", "tcmb", "bddk", "toki",
           "emlak konut", "gyo", "değerli konut vergisi", "tapu harcı",
           "inşaat maliyet", "ipotekli satış", "yabancıya konut", "politika faiz",
           "kredi faiz", "kira yardım", "sosyal konut", "gayrimenkul sertifika",
           "merkez bankası", "ppk", "faiz karar", "tüfe", "üfe",
           "vergi düzenle", "vergi aff", "yeniden değerleme", "asgari ücret",
           "kredi limit", "mevduat faiz"],
}

# Doğrudan gayrimenkul/konut/kira/tapu/imar çıpası: S4'teki genel makro kelimeler
# (tcmb, enflasyon, asgari ücret, yeniden değerleme, mevduat...) bu çıpa OLMADAN
# (kesinleşmiş PPK politika faizi kararı hariç) yüksek puan alıp oto-yayına sızamaz.
DOGRUDAN_GAYRIMENKUL_TERIMLERI: List[str] = [
    "emlak", "gayrimenkul", "konut", "daire", "kira", "kiracı", "ev sahip",
    "tapu", "arsa", "tarla", "imar", "parsel", "toki", "emlak konut", "gyo",
    "inşaat", "kentsel dönüşüm", "yarısı bizden", "sosyal konut", "konut kredisi",
    "mortgage", "rayiç", "tapu harc", "emlak vergisi", "değerli konut",
    "kat mülkiyet", "kat irtifak", "iskân", "iskan", "yapı ruhsat", "yapı kayıt",
    "tahliye", "depozito", "aidat", "site yönetim", "ortak alan", "hisseli",
    "şufa", "önalım", "izale-i şuyu", "ecrimisil", "satış vaadi", "eids",
    "tiny house", "kamulaştırma", "milli emlak", "hazine arazi", "dask",
    "ekspertiz", "ipotek", "metrekare", "m2",
    "2b", "2/b", "orman arazisi", "kadastro", "mülk", "kiralık",
    "konut satış", "kira artış", "acele kamulaştırma", "enerji kimlik",
    "bina tadilat", "yapı kullanım",
]

# Kamu kurumları ve resmi veri kaynakları: özel proje reklamı ("kampanya", "taksitle",
# "satışa çıktı") veya PR demeci sanılarak elenmemesi gereken resmi aktörler.
KAMU_KURUMLARI = [
    "toki", "emlak konut", "milli emlak", "tüik", "tcmb", "merkez bankası",
    "bddk", "tapu ve kadastro", "tkgm", "çevre, şehircilik", "çevre ve şehircilik",
    "ticaret bakanlığı", "hazine ve maliye", "resmi gazete", "resmî gazete",
    "büyükşehir belediye", "silivri belediye", "belediye meclis",
    "gelir idaresi", "gib", "tbb", "bankalar birliği",
    "ibb", "tekirdağ büyükşehir", "ulaştırma ve altyapı",
    "yarısı bizden", "kentsel dönüşüm",
]

VERI_KURUMLARI = [
    "tüik", "tcmb", "merkez bankası", "bddk", "tapu ve kadastro", "tkgm",
    "resmi gazete", "resmî gazete", "gib", "gelir idaresi",
]

YEREL_YAKIN = ["silivri", "trakya", "çatalca", "büyükçekmece", "beylikdüzü",
               "çorlu", "çerkezköy", "tekirdağ", "edirne", "kırklareli", "marmaraereğlisi",
               "selimpaşa", "gümüşyaka", "değirmenköy", "çanta", "ortaköy", "kavaklı"]
YEREL_GENIS = ["istanbul", "marmara"]

KITLE_GENIS = ["kiracı", "ev sahip", "konut", "daire", "kira", "tapu"]

# ---------------------------------------------------------------------------
# Olumsuz sinyaller
# ---------------------------------------------------------------------------

# Proje tanıtımı / ilan. Emlak haber kaynaklarının yarısı bu.
REKLAM = [
    "fiyatlarla satışta", "başlayan fiyatlarla", "fiyat listesi", "güncel fiyat",
    "taksitle", "peşinat", "senetle", "kampanya", "fırsat", "teslimler",
    "satışa çıktı", "satışta", "yeni proje", "lansman", "ödeme planı",
    "cazip", "ayrıcalık", "hemen teslim", "anahtar teslim",
]

PR_DEMEC = ["açıkladı", "konuştu", "ziyaret etti", "mesaj yayımladı",
            "değerlendirdi", "imzayı attı", "protokol imzaland", "ödül aldı"]

# Emlak kelimesi geçse de haber değeri olmayan veya kesinlikle yayınlanmayacak konular (Siyaset, Asayiş, Magazin, Spor, Borsa vb.)
DISLANAN = [
    "cezaevi", "tutuklu", "gözaltı", "şafak operasyon", "terör operasyon",
    "emniyet operasyon", "polis operasyon", "jandarma operasyon", "uyuşturucu operasyon",
    "cinayet", "trafik kazası",
    "yangın", "maç", "transfer", "dizi", "konser", "festival", "altın fiyat",
    "döviz kuru", "borsa", "kripto", "vatandaşlık",
    "siyasi parti", "parti genel", "partisi genel", "parti grup", "parti meclis",
    "seçim", "chp", "ak parti", "mhp", "iyi parti", "dem parti",
    "yeniden refah", "zafer partisi", "saadet partisi", "deva partisi", "gelecek partisi",
    "milletvekili",
    "siber", "hacker", "istismar", "uyuşturucu",
    "magazin", "ünlü", "oyuncu", "şarkıcı", "futbol", "basketbol", "süper lig",
    "şampiyonlar ligi", "derbi", "puan durumu",
    "pert araç", "ağır hasarlı araç", "motorlu araç sigorta", "sovtaj", "kasko",
    "trafik sigorta", "rekabet kurumu", "rekabet cezası", "rekabetin korunması",
    "cari işlemler", "cari denge", "cari açık", "cari fazla", "menkul kıymet",
    "devlet iç borçlanma", "hazine bonosu", "fitch", "moody's", "tl payı hedef",
    "zorunlu karşılık", "dış ticaret", "otomobil satış", "akaryakıt zam",
    "asliye hukuk mahkemesinden", "sulh hukuk mahkemesinden",
    "asliye ticaret mahkemesinden", "aile mahkemesinden", "kadastro mahkemesinden",
    "icra dairesinden", "icra müdürlüğünden", "gayrimenkul satış memurluğundan",
    "tebligat yerine", "ilanen tebligat", "esas no :", "esas no:", "mahkemesinden ilan",
    "kredi kartı", "aidatsız kart", "aidsiz", "evlilik kredisi", "ticari taksi",
    "taksi kdv", "makine ve teçhizat", "kalkınma yolu", "izinsiz fotoğraf",
    "elektrik dağıtım tarife", "çevre cezaları", "çevre kanunu uyarınca",
]

# Türkiye dışı — okuyucumuz için eyleme dönüşmez
UZAK = ["abd", "avrupa", "londra", "dubai", "ispanya", "karayip", "almanya",
        "euro bölgesi", "new york", "yunanistan"]

# Bölgemiz dışındaki büyük şehirler. Tam eleme değil, sıralama düzeltmesi:
# "Karayollarından Ankara'da satılık imarlı arsalar" en yüksek puanı alıp
# triyaj sırasının başına geçiyordu ve boşuna LLM çağrısı yakıyordu.
# Silivri'deki takipçi için Ankara arsa ihalesi eyleme dönüşmüyor.
UZAK_SEHIR = ["ankara", "izmir", "bursa", "antalya", "adana", "konya",
              "gaziantep", "trabzon", "samsun", "kayseri", "diyarbakır", "mersin"]

# Açıklayıcı/rehber içerik. Haber değil ama KONU ÖNERİSİ olarak değerli:
# "Temellük nedir?" bizim konu bankamızda olmayan bir konuyu işaret ediyor.
REHBER_KALIPLARI = ["nedir", "ne demek", "nasıl", "kimler", "hangi durumda",
                    "dikkat edilmesi", "nelere dikkat", "kaç gün", "ne zaman",
                    "gerekir mi", "alınır mı", "yapılır mı", "olur mu"]


@dataclass
class Degerlendirme:
    """Bir haberin puan dökümü. Karar açıklanabilir olsun diye her bileşen ayrı."""
    puan: int = 0
    sutun: Optional[str] = None
    bilesenler: Dict[str, int] = field(default_factory=dict)
    isaretler: List[str] = field(default_factory=list)
    rehber_mi: bool = False
    red_sebebi: Optional[str] = None

    @property
    def gecti(self) -> bool:
        return self.red_sebebi is None

    def ozet(self) -> str:
        if self.red_sebebi:
            return f"RED ({self.red_sebebi})"
        dokum = " ".join(f"{k}{v:+d}" for k, v in self.bilesenler.items() if v)
        return f"{self.puan:2} [{self.sutun}] {dokum}"


def dogrudan_gayrimenkul_mu(baslik: str, ozet: str = "") -> bool:
    """Metinde doğrudan gayrimenkul/konut/kira/tapu/imar/TOKİ/2B çıpası var mı?"""
    metin = f"{baslik} {ozet}".strip()
    return bool(metin and _kacini_tutuyor(metin, DOGRUDAN_GAYRIMENKUL_TERIMLERI))


def kesin_ppk_karari_mi(baslik: str, ozet: str = "") -> bool:
    """Beklenti/tahmin değil, kesinleşmiş TCMB/PPK politika faizi kararı mı?"""
    metin = f"{baslik} {ozet}".strip()
    if not metin:
        return False
    metin_k = filtre.kucult(metin)
    beklenti_var = bool(re.search(
        r"(?:görüşme(?:si|leri)\s+(?:yarın\s+|bugün\s+)?başl[ıi]yor|ilk\s+toplant[ıi]|tahmin(?:i|leri)|senaryo(?:su|lar[ıi])|"
        r"beklentiler\s+ne\s+yönde|gözler\s+.*kararında|ekonomistlerin\s+beklentisi|"
        r"faiz\s+karar[ıi]\s+öncesi|beklenti\s+anketi)",
        metin_k,
    )) and not bool(re.search(r"(?:belli\s+oldu|resmen\s+açıklandı|yürürlüğe\s+girdi|yayımlandı)", filtre.kucult(baslik)))
    return (
        bool(_kacini_tutuyor(metin, ["tcmb", "merkez bankası", "ppk"]))
        and bool(_kacini_tutuyor(metin, ["politika faiz", "faiz karar"]))
        and not beklenti_var
        and bool(re.search(r"(?:sabit\s+(?:tuttu|bıraktı)|indirdi|artırdı|yükseltti|çekti|açıkladı|belli\s+oldu)", metin_k))
    )


def degerlendir(baslik: str, ozet: str = "", yas_saat: float = 0.0) -> Degerlendirme:
    """Haberi puanlar ve hangi içerik sütununa ait olduğunu belirler.

    Puan 0-10 ölçeğinde (en fazla 10). Karşılaştırma noktası: konu bankasından
    iyi hazırlanmış bir brief yaklaşık 8 değerindedir. Haber 7 ve üzeri puan alırsa
    öneri veya içerik değerlendirmesine hak kazanır.
    """
    d = Degerlendirme()
    metin = f"{baslik} {ozet}".strip()
    if not metin:
        d.red_sebebi = "boş içerik"
        return d

    baslik_k = filtre.kucult(baslik)
    metin_k = filtre.kucult(metin)

    # --- Kesin elemeler ---
    if any(t in metin_k for t in DISLANAN):
        d.red_sebebi = "konu dışı"
        return d

    if re.search(r"\bt\.?c\.?\s+.{1,60}mahkemesinden\b", baslik_k):
        d.red_sebebi = "resmi mahkeme ilanı"
        return d

    kamu_kurumu_var = bool(_kacini_tutuyor(metin, KAMU_KURUMLARI))
    veri_kurumu_var = bool(_kacini_tutuyor(metin, VERI_KURUMLARI))

    reklam_isaretleri = [r for r in REKLAM if r in metin_k]
    # Başlıkta hem reklam kalıbı hem fiyat varsa bu bir ilandır, haber değil
    # (TOKİ, Emlak Konut, Milli Emlak vb. resmi kurumların sosyal konut/arsa duyuruları hariç)
    fiyat_var = bool(re.search(r"\d[\d.,]*\s*(?:milyon|bin|tl|₺)", baslik_k))
    if reklam_isaretleri and not kamu_kurumu_var and (fiyat_var or len(reklam_isaretleri) >= 2):
        d.red_sebebi = f"proje tanıtımı ({reklam_isaretleri[0]})"
        return d

    # --- Sütun eşlemesi: hangi içerik sütununa oturuyor ---
    sutun_skorlari: List[Tuple[int, str]] = []
    for sutun, terimler in SUTUN_TERIMLERI.items():
        tutan = _kacini_tutuyor(metin, terimler)
        if tutan:
            sutun_skorlari.append((len(tutan), sutun))
    if not sutun_skorlari:
        d.red_sebebi = "içerik sütununa oturmuyor"
        return d
    sutun_skorlari.sort(reverse=True)
    d.sutun = sutun_skorlari[0][1]
    # Kalibrasyon: Sütun eşleşmesi bir kategori şartıdır; 1 terimse 1, 2+ terimse 2 puan
    d.bilesenler["sutun"] = min(2, sutun_skorlari[0][0])

    # --- Mevzuat: Kanun, Yargıtay veya Resmi Gazete ---
    mevzuat_tutan = _kacini_tutuyor(metin, MEVZUAT)
    if mevzuat_tutan:
        if any(m in metin_k for m in ["anayasa mahkemesi", "yargıtay", "danıştay", "resmi gazete", "resmî gazete", "emsal karar"]):
            d.bilesenler["mevzuat"] = 3
        else:
            d.bilesenler["mevzuat"] = 2
        d.isaretler.append(f"mevzuat: {', '.join(mevzuat_tutan[:3])}")

    # --- Eylem: okuyanın yapması gereken somut eylem/süre/yaptırım ---
    eylem_tutan = _kacini_tutuyor(metin, EYLEM)
    if eylem_tutan:
        d.bilesenler["eylem"] = 2 if len(eylem_tutan) >= 2 else 1
        d.isaretler.append(f"eylem: {', '.join(eylem_tutan[:3])}")

    # --- Yerellik: yakın bölge bizim işimiz, İstanbul geneli kısmen ---
    if _kacini_tutuyor(metin, YEREL_YAKIN):
        d.bilesenler["yerel"] = 3
        d.isaretler.append("yakın bölge")
    elif _kacini_tutuyor(metin, YEREL_GENIS):
        d.bilesenler["yerel"] = 1

    # --- Kitle genişliği ---
    kitle = _kacini_tutuyor(metin, KITLE_GENIS)
    if kitle:
        d.bilesenler["kitle"] = 1

    # --- Somutluk: rakam, tarih, madde numarası ---
    somut = 0
    if re.search(r"\bmd\.?\s*\d+|\bmadde\s*\d+|\b\d{4}\s*sayılı", metin, re.IGNORECASE):
        somut += 1
    if re.search(r"%\s*\d+|\byüzde\s*\d+", metin):
        somut += 1
    if re.search(r"\b\d+\s*(?:gün|ay|yıl)\b", metin):
        somut += 1
    if somut:
        d.bilesenler["somut"] = min(2, somut)

    # --- Tazelik ---
    if yas_saat <= 12:
        d.bilesenler["taze"] = 1

    # --- Olumsuzlar ---
    pr_terimleri = [p for p in PR_DEMEC if not (veri_kurumu_var and p == "açıkladı")]
    if any(p in baslik_k for p in pr_terimleri):
        d.bilesenler["pr"] = -1 if (kamu_kurumu_var and mevzuat_tutan) else -2
        d.isaretler.append("demeç/PR dili")
    if re.search(
        r"(?:görüşme(?:si|leri)\s+(?:yarın\s+|bugün\s+)?başl[ıi]yor|ilk\s+toplant[ıi]|tahmin(?:i|leri)|senaryo(?:su|lar[ıi])|"
        r"beklentiler\s+ne\s+yönde|gözler\s+.*kararında|ekonomistlerin\s+beklentisi|"
        r"faiz\s+karar[ıi]\s+öncesi|beklenti\s+anketi)",
        metin_k,
    ) and not re.search(r"(?:belli\s+oldu|resmen\s+açıklandı|yürürlüğe\s+girdi|yayımlandı)", baslik_k):
        d.bilesenler["beklenti"] = -2
        d.isaretler.append("beklenti/tahmin haberi")
    if re.search(r"(?:yıkılması\s+işi|yapım\s+işi|bakım\s+onarım\s+işi|ihalesi\s+ilanı)", baslik_k):
        d.bilesenler["rutin_ihale"] = -3
        d.isaretler.append("rutin ihale ilanı")
    if reklam_isaretleri and not kamu_kurumu_var:
        d.bilesenler["reklam"] = -3
        d.isaretler.append(f"reklam dili: {reklam_isaretleri[0]}")
    if _kacini_tutuyor(metin, UZAK) and not d.bilesenler.get("yerel"):
        d.bilesenler["uzak"] = -3
        d.isaretler.append("Türkiye dışı")
    elif not d.bilesenler.get("yerel"):
        uzak_sehirler = _kacini_tutuyor(metin, UZAK_SEHIR)
        if uzak_sehirler:
            d.bilesenler["baska_sehir"] = -2
            d.isaretler.append(f"bölge dışı: {uzak_sehirler[0]}")

    # --- Rehber/açıklayıcı içerik: haber değil, konu önerisi ---
    if any(k in baslik_k for k in REHBER_KALIPLARI):
        d.rehber_mi = True
        d.isaretler.append("rehber içerik — konu bankası adayı")

    # --- Paylaşılabilirlik / Kaydedilebilirlik Boyutu (Instabot standardı) ---
    FAYDA_TERIMLERI = [
        "tapu harc", "kira artış", "tahliye taahhüt", "miras", "hisseli tapu", "imar barış",
        "kentsel dönüşüm", "kira yardım", "vergi muafiyet", "faiz indirim", "konut kredisi",
        "aidat", "itiraz hakk", "yargıtay", "emsal karar", "hak sahipliği", "başvuru süre",
        "parsel sorgu", "ecrimisil", "şufa", "önalım",
    ]
    fayda_tutan = _kacini_tutuyor(metin, FAYDA_TERIMLERI)
    if fayda_tutan:
        d.bilesenler["paylasilabilirlik"] = min(2, len(fayda_tutan))
        d.isaretler.append(f"yüksek paylaşım potansiyeli: {', '.join(fayda_tutan[:2])}")

    # --- S4 Gayrimenkul Çıpası: Genel makro haberleri emlak bağlantısı yoksa oto-yayına çıkamaz ---
    dogrudan_emlak = dogrudan_gayrimenkul_mu(baslik, ozet)
    kesin_ppk_karari = kesin_ppk_karari_mi(baslik, ozet) and "beklenti" not in d.bilesenler
    if kesin_ppk_karari:
        d.bilesenler["ppk_karari"] = 2
        d.isaretler.append("kesinleşmiş TCMB/PPK faiz kararı")
    if d.sutun == "S4" and not dogrudan_emlak and not kesin_ppk_karari:
        d.bilesenler["genel_makro"] = -4
        d.isaretler.append("doğrudan gayrimenkul bağlantısı zayıf (genel makro)")

    raw_puan = sum(d.bilesenler.values())
    d.puan = min(10, max(0, raw_puan))
    if d.sutun == "S4" and not dogrudan_emlak and not kesin_ppk_karari:
        d.puan = min(d.puan, 4)
    return d
