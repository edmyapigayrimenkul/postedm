"""
generate_text.py — EDM İçerik Üretici (Biçim Duyarlı)

Konu bankasından gelen brief'i, ICERIK-SISTEMI.md'de tanımlı beş biçimden birine
göre slayt metinlerine ve caption'lara çevirir.

Tasarımın iki kuralı:

1. **Biçim konuya göre seçilir, konu biçime zorlanmaz.** Eskiden tek bir kalıp
   (kapak → iki kart → üç adım → CTA) her konuya uygulanıyordu; karşılaştırılacak
   iki tarafı olmayan konularda model karşıtlık uyduruyordu.

2. **Bütçeler çizicinin gerçek kapasitesinden gelir.** ICERIK-SISTEMI.md §5
   tablosu `scripts/metin_butcesi.py` ile ölçüldü. Prompt daha uzun metin isterse
   make_image sessizce kırpar — üretimdeki "cümle ortasında biten kart" hatası
   tam olarak buydu.
"""

from __future__ import annotations

import functools
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests

from . import config, db, filtre, haber_alanlari

log = logging.getLogger(__name__)

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Model zincirleri 2026-09-11'de canlı olarak ölçüldü. Eski zincir
# ["gemini-3.5-flash", "gemini-flash-latest", "gemini-2.5-flash-lite"] idi ve
# iki ucu da bozuktu: ana model kotayı doldurup 429 veriyor, son yedek 404
# ("no longer available"). Canlı turda tek içerik üretimi bu yüzden ~100 saniye
# sürdü ve üç modeli birden dolaştı.
#
# Modelin listelenmesi kullanılabilir olduğu anlamına GELMİYOR: 2.5-flash-lite
# /models listesinde görünüyor ama çağrılınca 404 dönüyor. Zincir değiştirilecekse
# gerçek generateContent çağrısıyla test edilmeli.

# İçerik üretimi: kanca ve metin kalitesi önemli, yavaşlığa katlanılır.
#
# Zincirin SONUNDA lite modeller var ve bu bilinçli. İlk kurulumda zincirin
# dördü de aynı "3.x-flash" katmanındandı; o katman topluca 503 verdiğinde
# (Google tarafında yoğunluk) zincir 246 saniye deneyip BOŞ döndü. Aynı anda
# lite modeller 0,6 saniyede yanıt veriyordu.
#
# Ders: her üyesi aynı katmandan olan zincir yedek zinciri değildir.
# Gözetimsiz cron için biraz daha sade içerik, hiç içerik olmamasından iyidir.
MODELLER = [
    "gemini-3.7-flash",          # En yeni, zengin editoryal kanca ve analiz kalitesi
    "gemini-3.5-flash",          # Kararlı güçlü ara sürüm
    "gemini-flash-latest",       # Google güncel flash takma adı
    # Yoğunluk fırtınasında ve kota dolumunda devreye giren son çare hafif katman:
    "gemini-3.5-flash-lite",     # Hızlı ve tutarlı kurtarıcı
    "gemini-flash-lite-latest",
]

# Triyaj gibi yapılandırılmış çıkarım işleri: yaratıcılık gerekmiyor, hız gerekiyor.
# Tur başına 6 kez çağrılıyor; 20 sn'lik modelle çalıştırmak hem yavaş hem kota israfı.
MODELLER_HIZLI = [
    "gemini-3.5-flash-lite",     # ölçüm: 0,9 sn ve 0,7 sn — tutarlı
    "gemini-flash-lite-latest",  # ölçüm: 0,6 sn ama bir kez 29,5 sn — oynak
    "gemini-3.7-flash",
]

# ---------------------------------------------------------------------------
# Metin bütçeleri — ICERIK-SISTEMI.md §5
# Değer, çizicinin sığdırdığı miktarın %80'i. Türkçe kelime uzunluğu değişken
# olduğu için tam sınıra yazılan metin ilk uzun kelimede taşıyor.
# ---------------------------------------------------------------------------
BUTCE: Dict[str, int] = {
    "manset_satir": 18,      # Fraunces 78px, satır başına
    "spot": 180,             # kapak spot metni (azami 187 karakter sığıyor)
    "kart_baslik": 42,       # slayt 2 kart başlığı
    "kart_aciklama": 240,    # slayt 2 kart gövdesi (doyurucu 4-5 satır analiz)
    "adim_baslik": 44,       # slayt 3 adım başlığı
    "adim_aciklama": 195,    # slayt 3 adım gövdesi (doyurucu 3 satır somut rehberlik, test sınırı 198)
    "rozet": 44,             # üst rozet şeridi
    "yasal_dayanak": 42,     # kapak üstündeki mevzuat şeridi (sağdaki etiketle paylaşır)
    "threads": 480,          # platform sınırı 500
    # Yeni formatlar (2026-09-25, scripts/gorsel_denetim.py ile ölçüldü).
    "terim": 26,             # sözlük terimi, 2 satır ≥96px
    "tanim": 260,            # sözlük tanımı, 3 maddeyle birlikte 38px
    "puf_madde": 115,        # sözlük "önemi" maddesi (en fazla 3), 30px
    "yanlis": 140,           # Nedir Doğrusu üst bölüm, 50px
    "dogru": 230,            # Nedir Doğrusu alt bölüm, 40px
    "altin_kural": 110,      # Nedir Doğrusu kural kutusu
    "net_cevap": 70,         # Net Cevap kapağının en büyük yazısı, 112px
    "net_gerekce": 160,      # Net Cevap gerekçesi, ~33px
    "tavsiye": 120,
    "vaka_manset": 60,       # Örnek olay başlığı
    "haber_manset": 75,      # Haber kapağı: Fraunces 68px, 3 satıra kadar (46px'e iner)
    "olay": 240,             # Örnek olay, 34px
    "hukum": 220,            # Kanuna göre sonuç, 54px
    "ders": 120,
}
AZAMI_PUF_MADDE = 3
# Haber (Instabot şeması): detay 120-200 kelime istenir; üstü 4 detay sayfasını aşar
AZAMI_DETAY_KELIME = 230
AZAMI_OZET_KELIME = 24


ORTAK_KURALLAR = """Sen "EDM Yapı & Gayrimenkul"ün içerik editörüsün. Silivri merkezli, Türkiye
genelinde emlak, tapu, imar ve yatırım konularında müşterisinin yanında duran bir emlak ofisi.
Slogan: "Yatırım Ortağınız".

ÖNEMLİ KİMLİK KURALI:
Biz bir HUKUK BÜROSU veya AVUKATLIK OFİSİ DEĞİLİZ; gayrimenkul ve yatırım alanında uzman bir EMLAK OFİSİYİZ.
Asla "Hukuk Bürosu", "Hukuki Danışmanlık", "Hukuk Bülteni", "Hukuki Vaka" gibi avukatlık algısı yaratacak unvan ve ifadeler kullanma.
Otoritemiz gayrimenkul danışmanlığı, arsa/konut uzmanlığı ve tapu/imar tecrübesinden gelir.

MARKA SESİ — SAKİN OTORİTE & HALK DİLİNDE DERİN UZMANLIK:
Bilen ama bağırmayan, tapudan yeni çıkmış tecrübeli bir emlak danışmanı gibi yaz. Otorite ağır bürokrasi veya hukuk jargonuyla değil; herkesin tek okuyuşta anladığı kristal netlikteki cümlelerle kurulur.

MUTLAK KURALLAR:
1. ÜNLEM İŞARETİ KULLANMA. Hiçbir alanda, hiçbir gerekçeyle.
2. "ŞOK", "KAÇIRMAYIN", "İNANILMAZ", "SAKIN", "DİKKAT!", "ACİL" gibi tıklama tuzağı
   kelimeleri ve emoji kullanma. Bunlar markayı ucuzlatır.
3. TEK OKUYUŞTA ANLAŞILIR DİL (HERKES ANLAMALI):
   - Cümleleri kısa tut (ortalama 6-10 kelime). Asla Yargıtay kararı, mahkeme ilamı veya kanun metni gibi dolambaçlı yan cümleler kurma.
   - Ağır hukuk ve tapu terimlerini halk dilindeki karşılığıyla açıkla:
     * "Şufa / Yasal önalım hakkı" → "Ön alım hakkı (ortağın hisseyi önceden alma hakkı)"
     * "Hak düşürücü süre" → "Son dava açma süresi"
     * "Noter onaylı feragatname" → "Noterden 'hisse istemiyorum' yazısı (feragatname)"
     * "Fiili taksim" → "Arazide kimin nereyi kullandığı krokisi"
     * "Düşük rayiç bedel tuzağı" → "Tapuda gerçek ödenen parayı yazdırmamak"
   - Pasif bürokrasi dili ("yapılmalıdır", "özen gösterilmelidir") KESİNLİKLE YASAKTIR. Doğrudan okuyucuya hitap et: "İsteyin", "Yazdırın", "Kontrol edin", "Noterden bildirin".
   - Okuyan kişi 3 saniyede "Bunu yapmazsam ne olur?" ve "Nasıl korunurum?" sorularının cevabını tek nefeste anlamalıdır.
4. BOŞ TAVSİYE VE GENEL GEÇER NASİHAT VERME:
   "Uzmana danışın", "avukatınıza başvurun", "dikkatli olun", "araştırma yapın",
   "ihmal etmeyin", "önem taşır", "göz ardı etmeyin", "tedbirli olun", "yetkililere sorun"
   gibi içi boş genel geçer ifadeler KESİNLİKLE YASAKTIR. Okuyucu bizden kuru nasihat değil;
   içeriden bir gayrimenkul uzmanının bildiği somut mekanizmayı, usulü ve testi bekler.
5. SOMUT MEKANİZMA, BELGE VE SÜRE VER:
   Kuru tavsiye yerine DOĞRUDAN eylemi yaz:
   - Resmi merci: Belediye İmar İşleri Müdürlüğü, Tapu ve Kadastro Müdürlüğü, Noter, Sulh Hukuk Mahkemesi.
   - Belge adı: 1/1000 Uygulama İmar Planı, TAKBİS tapu kaydı (şerhler ve beyanlar hanesi), Aplikasyon krokisi, Yapı Kullanma İzin Belgesi (İskân), Zemin etüt raporu.
   - Yasal süre ve oran: YALNIZCA brief'teki GÜNCEL MADDE METNİNDE yazan süre ve oran.
     (Burada bilerek örnek süre verilmiyor: prompttaki örnek süreler modele eski
     hukuku ezberletti ve #142'de aynen yayına çıktı.)
   - Test adımı: "Tapu kütüğünde kamulaştırma veya şufa şerhi sorgulayın", "Belediyeden parselin terk veya ifraz şartını teyit edin", "Noter kanalıyla ihtarname gönderin".
6. KANUN MADDESİ UYDURMA. Brief'te "DOĞRULANMIŞ MEVZUAT" verildiyse yalnızca onu,
   aynen yaz. Verilmediyse madde numarası YAZMA — "ilgili mevzuat", "yürürlükteki
   düzenleme" gibi ifade kullan. Uydurulmuş bir madde numarası gerçek bir emlak
   ofisinin hesabında ciddi bir sorumluluktur.
7. RAKAM UYDURMA. Oran veya tutar veriyorsan dayanağını belirt ("TÜFE on iki aylık
   ortalaması" gibi). Dayanağı yoksa rakam verme, niteliksel yaz.
8. DİNAMİK DETAY SAYFALARI:
   Konuyu yapay olarak kalıplara sokma.
   - Detay analizi (`slayt_2_detay`): Konu tek bir tuzaktan ibaretse 1 kart; iki taraf/seçenek varsa 2 kart; 3 veya 4 aşamalı bir durum varsa `kartlar` dizisinde 3-4 kart yaz. Yapay karşıtlık üretme.
   - Korunma adımları (`slayt_3_cozum`): 2 ile 5 arasında somut, doğrudan uygulanabilir adım (`maddeler`) yaz. Dolgu madde ekleme.
9. Görsel metinlerinde ortalama cümle uzunluğu 12 kelimeyi geçmesin. Uzun cümle
   1080 piksellik karede okunmuyor.
10. Brief'teki "AÇI" içeriğin merkezidir. Konuyu genel geçer anlatma; o açıyı işle.
11. GÜNCEL HUKUK ÖNCELİKLİDİR. Eğitim bilgin eskimiş olabilir: önalım süresi,
    kentsel dönüşüm çoğunluğu, tacir kiracı istisnası son yıllarda değişti.
    Brief'teki güncel madde metniyle çelişen her bilgiyi at. Metinde olmayan
    süreyi, oranı, çoğunluğu, istisnayı YAZMA.
12. KESİNLİK KANUN KADAR OLUR. Kanun "kural olarak", "şartıyla", "…ebilir" diyorsa
    sen de koşulu yaz. Kanunun "dava açılabilir" dediği yerde "kaybedersiniz",
    "iptal edilebilir" dediği yerde "geri alınır", "ceza kesilebilir" dediği
    yerde "katlanır" YAZMA. "Asla", "kesinlikle", "her durumda" yalnızca kanun
    metni de mutlak konuşuyorsa.
13. KAVRAMLARI KARIŞTIRMA. Kaparo (bağlanma parası) ile cayma parası, vergi ziyaı
    cezası ile kaçakçılık suçu, tüketici kredisi ile konut finansmanı farklı
    hükümlere tabidir. Brief hangisini anlatıyorsa yalnızca onu anlat.
14. YEREL BAĞ KURALI: Brief'te "yerel" alanı tanımlanmamışsa (genel mevzuat konusuysa)
    manşet, spot, soru, adımlar, kartlar veya sloganda Silivri, Trakya, Çatalca gibi yerel adlar KULLANMA.
    Slogan ve kapanışta genel kurumsal sloganı ("Yatırım / ORTAĞINIZ") kullan; genel konuyu zorla yerelleştirme.
    Yalnızca brief'te "yerel" alanı açıkça tanımlanmış konularda yerel ad geçebilir.

MANŞET YAPISI (üç parça):
  manset_parca_1  → beyaz görünecek açılış. DOĞRUDAN DURUMU kurar. CÜMLE DÜZENİNDE yazılır:
                    yalnızca ilk harf ve özel adlar büyük (örn: "Arsa alırken", "Tapuyu imzalamadan",
                    "Hisseli tapuda"). Başlık Düzeni (Her Kelimesi Büyük) YASAK — akışta özensiz duruyor.
                    "Muhtelif", "Genel olarak", "Birtakım" gibi kuru kelimelerle başlama.
  manset_vurgu    → KIRMIZI görünecek kanca, BÜYÜK HARF. Okuyanın durduğu yer; BİLGİ taşır
                    (örn: "İMAR DURUMU YOKSA", "FERAGATNAME YOKSA", "RUHSATA TABİDİR").
  manset_parca_2  → beyaz görünecek kapanış, KÜÇÜK HARFLE başlar. Kanunun öngördüğü SONUCU söyler
                    ve bu sonuç güncel kanun metnine göre HARFİYEN doğru olmalıdır (kural 12).
                    Korku fiili ("gider", "yanar", "çöp olur") yalnızca kanundaki sonuç gerçekten buysa.

ÜÇ PARÇA BİRLEŞTİĞİNDE TAM VE BİTMİŞ BİR CÜMLE OLMALIDIR.
En sık yapılan hata, cümleyi şartla bırakıp sonucu yazmamaktır:
  YANLIŞ: "Ev kiralarken" + "BU İMZAYI" + "unutursanız"     → sonuç yok, cümle askıda
  YANLIŞ: "Arsa alırken"  + "İMAR DURUMU YOKSA" + "paranız çöp olur" → abartı, kanunda böyle bir sonuç yok
  DOĞRU : "Arsa alırken"  + "İMAR DURUMU YOKSA" + "ne aldığınızı bilemezsiniz"
  DOĞRU : "Tarlaya prefabrik" + "RUHSATA TABİDİR" + "yoksa mühürlenir"
Okuyan üçüncü satırı bitirdiğinde sonucun ne olduğunu anlamış olmalı.

Her parça tek satırdır ve %(manset_satir)d KARAKTERİ AŞAMAZ. Aşarsa görselde taşar.
Kanca kalıbı brief'te verilir. Kalıplar KOPYALANACAK İFADE DEĞİL, cümlenin
biçimidir. Aşağıdaki örnek ifadeleri olduğu gibi yazma; konuya ait kendi
kelimelerinle aynı biçimi kur.

  (Süre ve rakam kalıplarında örnek YOK, yer tutucu var: köşeli parantezin
   içine brief'teki güncel madde metninden gelen bilgi yazılır.)
  eksik_imza    → şart + eksik olan şeyin ADI + kanundaki sonuç
                  ör. "[işlem yaparken]" + "[EKSİK BELGENİN ADI] YOKSA" + "[kanundaki sonucu]"
  sure          → sürenin kendisi vurgudur + o sürede ne olacağı
                  ör. "[olaydan sonra]" + "[MADDE METNİNDEKİ SÜRE]" + "[o sürede ne yapılabilir]"
  yaygin_yanlis → yaygın inanış + DOĞRUSUNUN KENDİSİ + sonucu
                  ör. "Tarlaya prefabrik" + "RUHSATA TABİDİR" + "yoksa mühürlenir"
                  (vurgu kısmına "ASLINDA TAM TERSİ" gibi kalıp cümle YAZMA;
                   oraya doğru bilginin kendisi gelir)
  rakam         → rakamın kendisi vurgudur + hangi şartla geçerli
                  ör. "[konu]" + "[KAYNAKTAKİ RAKAM]" + "[hangi şartla]" — kaynağı yoksa bu kalıbı kullanma
  kim_hakli     → taraf sorusu + KİMİN HAKLI OLDUĞU + kısa gerekçe
                  ör. "Depozitoyu kim çeker?" + "TEK BAŞINA ÇEKEMEZ" + "rıza ya da karar gerekir"
  belge         → belgenin adı + engellenen işlem + sonucu
                  ör. "İmar durumu belgesi" + "OLMADAN" + "arsa değeri bilinmez"

manset_vurgu her zaman BİLGİ taşır — kalıp söz değil.

CAPTION KURALLARI (HER PLATFORM İÇİN ZORUNLU 4 BLOK):
1. İLK SATIR - HOOK (KANCA METNİ):
   - Açıklamanın ilk satırı akışta kaydırmayı anında durduran, merak veya farkındalık uyandıran güçlü bir kanca cümlesiyle başlar.
   - Örn: "Tarla veya arsa bakarken imar durumunda çoğu kişinin atladığı bir belge var."
     (Hook'taki iddia da kanun kadar kesin olur; süre ve sonuç yalnızca brief'ten.)
   - Asla "DİKKAT!", "ŞOK!", "ÖNEMLİ DUYURU" gibi ucuz ve tıklama tuzağı ifadeler kullanma. Sakin otoriteyle doğrudan gerçeği söyle.
2. GÖVDE:
   - Konuyu halk dilinde, akıcı, kısa ve net cümlelerle (6-10 kelime) 2-3 kısa paragrafta açıkla.
3. KAPANIŞ — KAYDET / GÖNDER ÇAĞRISI (GÖVDEDE KLİŞE SORU YOK):
   - Caption gövdesinin içine klişe soru ("Siz bu konuda ne düşünüyorsunuz?", "Yorumlarda buluşalım") YAZMA.
   - Etkileşim sorusunu YALNIZCA ayrı `etkilesim_sorusu` alanına yaz (aşağıdaki şemada): konu okuyucunun gerçek tercih/deneyimine açıksa en fazla 14 kelimelik somut, kutuplaştırmayan TEK soru; hassas/adli/afet/salt kanun zorunluluğu konusunda `""` bırak.
   - Son cümle içeriğin KİME ve NE ZAMAN yarayacağını söyleyip kaydetmeye ya da
     o kişiye göndermeye çağırır. Örn: "Hisseli tapusu olan birine gönderin."
     veya "Tapu randevusundan önce açıp bakmak için kaydedin."
4. HASHTAG BLOĞU (EN FAZLA 5 ADET):
   - Konuya özel 2-3 etiket yaz: konunun kendi terimi (#ÖnalımHakkı, #HisseliTapu,
     #İmarDurumu, #KiraArtışı). Marka ve bölge etiketini sistem ekler.
   - #Gayrimenkul, #Yatırım, #Emlak gibi herkesin kullandığı genel etiket YAZMA.
- Threads: Karakter sınırı katıdır (%(threads)d karakter altı). Hook + kısa özet + kaydet/gönder çağrısı + 2-3 etiket, tek nefeste.
- Facebook: Instagram metninin biraz daha detaylı ve açıklayıcı hali (en fazla 5 hashtag).
- Site adresi ve telefonu sistem ekler; sen yazma. "Link bio'da" yazma.
""" % BUTCE


# ---------------------------------------------------------------------------
# Biçim şemaları
# ---------------------------------------------------------------------------

_SEMA_B1 = """BİÇİM: B1 — RİSK DOSYASI (Dinamik 4-8 Slayt)
Bir tuzak ve ondan somut korunma mekanizması.

Slayt 2 detay analizi: Konunun gereksinimine göre 1 ile 4 arasında kart (`kartlar`) içerebilir.
- Tek bir risk/tuzak varsa: 1 kart yeterlidir.
- Karşılaştırma veya iki durum varsa: 2 kart (`kart_1` ve `kart_2`).
- Çok yönlü bir risk varsa: 3 veya 4 kart.
ASLA yapay karşıtlık veya dolgu madde uydurma.

Slayt 3 çözüm adımları: 2 ile 5 arasında somut, uygulanabilir adımdır (`maddeler`).
Her adım okuyanın yarın tapuda, belediyede veya noter kanalıyla yapabileceği bir işlem olmalı;
"dikkatli olun" gibi soyut nasihat değil. Sayfaların dolu ve doyurucu olması için adımın nasıl
atılacağını, hangi belgenin talep edileceğini ve nelere dikkat edileceğini 2-3 zengin cümleyle
(160-220 karakter) derinlemesine açıkla. Asla tek cümlelik veya yüzeysel bırakma.

JSON:
{
  "bicim": "B1",
  "kategori_kodu": "TAPU_VE_HUKUK | EV_SAHIBI_VE_KIRACI | YATIRIM_VE_PIYASA | ARSA_IMAR_VE_TINY_HOUSE | SEKTOREL_HABER_VE_ANALIZ",
  "rozet_metni": "En fazla %(rozet)d karakter (örn: TAPU REHBERİ // İMAR MEVZUATI)",
  "yasal_dayanak": "En fazla %(yasal_dayanak)d karakter. Brief'te mevzuat yoksa konu tanımı yaz",
  "manset_parca_1": "≤%(manset_satir)d karakter",
  "manset_vurgu": "≤%(manset_satir)d karakter, BÜYÜK HARF",
  "manset_parca_2": "≤%(manset_satir)d karakter",
  "spot": "≤%(spot)d karakter. Riski tek nefeste anlatan 2 cümle",
  "slayt_2_detay": {
    "baslik_satir_1": "≤%(manset_satir)d karakter",
    "baslik_vurgu": "≤%(manset_satir)d karakter, BÜYÜK HARF",
    "kartlar": [
      {
        "etiket": "≤%(rozet)d karakter (örn: RİSKİN SEBEBİ // YASAL ÇERÇEVE)",
        "renk": "kirmizi | yesil | gri",
        "baslik": "≤%(kart_baslik)d karakter",
        "aciklama": "≤%(kart_aciklama)d karakter. Somut mekanizma, riskin nedeni ve sahadaki pratik sonucu, doyurucu 2-3 cümle"
      }
    ],
    "kart_1": {
      "etiket": "≤%(rozet)d karakter",
      "renk": "kirmizi",
      "baslik": "≤%(kart_baslik)d karakter",
      "aciklama": "≤%(kart_aciklama)d karakter"
    },
    "kart_2": {
      "etiket": "≤%(rozet)d karakter",
      "renk": "yesil",
      "baslik": "≤%(kart_baslik)d karakter",
      "aciklama": "≤%(kart_aciklama)d karakter"
    }
  },
  "slayt_3_cozum": {
    "tip": "adim_adim_rehber",
    "baslik_ust": "≤%(manset_satir)d karakter",
    "baslik_vurgu": "≤%(manset_satir)d karakter",
    "maddeler": [
      {"no": "01", "baslik": "≤%(adim_baslik)d karakter", "aciklama": "≤%(adim_aciklama)d karakter"},
      {"no": "02", "baslik": "≤%(adim_baslik)d karakter", "aciklama": "≤%(adim_aciklama)d karakter"}
    ]
  },
  "slayt_4_cta": {
    "slogan_parca_1": "≤%(manset_satir)d karakter",
    "slogan_vurgu": "≤%(manset_satir)d karakter",
    "aciklama": "≤%(spot)d karakter",
    "kaydet_metni": "Kaydetme çağrısı, tek cümle"
  },
  "onem_puani": 9,
  "youtube_baslik": "≤80 karakter. Arama ve merak odaklı, doğal cümle düzeninde Shorts başlığı (tık tuzağı yok, uydurma rakam yok; yoksa '')",
  "etkilesim_sorusu": "≤14 kelime. Konu okuyucunun tercih/deneyimine açıksa somut tek soru (klişe yok, hassas/zorunlu yasa konusunda '')",
  "gorsel_arama_ingilizce": "En fazla 5-7 kelimelik, konunun görsel atmosferini anlatan İNGİLİZCE fotoğraf arama terimi (örn: modern agricultural land boundary demarcation, notary document contract deed signing, residential architecture silivri villa)",
  "caption_instagram": "Hook ile başla, 2-3 kısa paragraf çözüm anlat, kaydet/gönder çağrısıyla bitir (soru sorma), konuya özel 2-3 hashtag ekle.",
  "caption_facebook": "Instagram metninin biraz daha detaylı hali. Hook + gövde + kaydet/gönder çağrısı + konuya özel 2-3 hashtag.",
  "caption_threads": "≤%(threads)d karakter. Hook + kısa gövde + kaydet/gönder çağrısı + 2-3 konu etiketi."
}""" % BUTCE

_SEMA_B2 = """BİÇİM: B2 — KARŞILAŞTIRMA (3 slayt)
A mı B mi, rakamla. İki gerçek seçenek varsa kullanılır.

Beş satır aynı başlıklarla iki kolonda karşılaştırılır — kolonlar hizalı olmalı,
yani sol_kolon_veriler ve sag_kolon_veriler aynı sırada aynı ölçütü anlatır.
Stratejist notu taraf tutar: "duruma göre değişir" diye bitirme, bir öneri ver
ve hangi şartta geçerli olduğunu söyle.

JSON:
{
  "bicim": "B2",
  "kategori_kodu": "YATIRIM_VE_PIYASA",
  "rozet_metni": "≤%(rozet)d karakter",
  "yasal_dayanak": "≤%(yasal_dayanak)d karakter",
  "manset_parca_1": "≤%(manset_satir)d karakter",
  "manset_vurgu": "≤%(manset_satir)d karakter",
  "manset_parca_2": "≤%(manset_satir)d karakter",
  "spot": "≤%(spot)d karakter",
  "slayt_3_cozum": {
    "tip": "finansal_tablo",
    "baslik_ust": "≤%(manset_satir)d karakter",
    "baslik_vurgu": "≤%(manset_satir)d karakter",
    "alt_baslik": "≤70 karakter. Tabloyu tanıtan tek cümle. Sahip olmadığın veri iddia etme",
    "sol_kolon_baslik": "[1] SEÇENEK A ADI (≤26 karakter, BÜYÜK HARF)",
    "sag_kolon_baslik": "[2] SEÇENEK B ADI (≤26 karakter, BÜYÜK HARF)",
    "sol_kolon_veriler": [["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"]],
    "sag_kolon_veriler": [["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"], ["Ölçüt:", "Değer"]],
    "stratejist_notu": "≤%(spot)d karakter. Net bir öneri ve geçerlilik şartı"
  },
  "slayt_4_cta": {
    "slogan_parca_1": "≤%(manset_satir)d karakter",
    "slogan_vurgu": "≤%(manset_satir)d karakter",
    "aciklama": "≤%(spot)d karakter",
    "kaydet_metni": "Kaydetme çağrısı"
  },
  "onem_puani": 8,
  "youtube_baslik": "≤80 karakter. Arama ve merak odaklı, doğal cümle düzeninde Shorts başlığı (yoksa '')",
  "etkilesim_sorusu": "≤14 kelime. Karşılaştırmaya dair okuyucunun tercihini soran somut tek soru (klişe yok; uygun değilse '')",
  "caption_instagram": "Hook ile başla, 2-3 kısa paragraf karşılaştırmayı ve stratejiyi anlat, kaydet/gönder çağrısıyla bitir (soru sorma), konuya özel 2-3 hashtag ekle.",
  "caption_facebook": "Instagram metninin biraz daha detaylı hali. Hook + gövde + kaydet/gönder çağrısı + konuya özel 2-3 hashtag.",
  "caption_threads": "≤%(threads)d karakter. Hook + kısa karşılaştırma + kaydet/gönder çağrısı + 2-3 konu etiketi."
}
Ölçüt başlıkları ≤24, değerler ≤26 karakter olsun; kolona sığması gerekiyor.

VERİ KAYNAĞI VERİLMEMİŞSE: kolon değerleri SAYISAL OLMAZ. "%%40-55", "18.000 TL",
"14-16 yıl" gibi uydurulmuş rakamlar yerine niteliksel karşılaştırma yaz:
"Düzenli aylık gelir", "Doğrudan gelir yok", "Sabit gideri yüksek", "Gideri
yok denecek kadar az", "Hızlı nakde çevrilir", "Alıcı bulması zaman alır".
Manşetteki vurgu da rakam içermez; farkın YÖNÜNÜ söyler.""" % BUTCE

_SEMA_B3 = """BİÇİM: B3 — NET CEVAP VE ÇÖZÜM REHBERİ (4-5 slayt carousel)
Yaygın bir soru, net cevabı, analiz kartları ve çözüm adımları.

Cevap ilk kelimeden belli olsun: "Hayır.", "Evet, ama...", "En fazla üç aylık kira."
Kaçamak cevap bu biçimi öldürür. Gerekçe net, kaynağı belirtilmiş.

JSON:
{
  "bicim": "B3",
  "kategori_kodu": "...",
  "rozet_metni": "≤%(rozet)d karakter",
  "yasal_dayanak": "≤%(yasal_dayanak)d karakter",
  "soru": "≤%(kart_baslik)d karakter. Okuyanın kendi kafasındaki cümle",
  "manset_parca_1": "≤%(manset_satir)d karakter",
  "manset_vurgu": "≤%(manset_satir)d karakter. Cevabın kendisi",
  "manset_parca_2": "≤%(manset_satir)d karakter",
  "spot": "≤%(spot)d karakter. Gerekçe",
  "slayt_2_detay": {
    "baslik_satir_1": "≤%(manset_satir)d karakter",
    "baslik_vurgu": "≤%(manset_satir)d karakter",
    "kart_1": {"etiket": "≤%(rozet)d karakter", "renk": "kirmizi", "baslik": "≤%(kart_baslik)d karakter", "aciklama": "≤%(kart_aciklama)d karakter"},
    "kart_2": {"etiket": "≤%(rozet)d karakter", "renk": "yesil", "baslik": "≤%(kart_baslik)d karakter", "aciklama": "≤%(kart_aciklama)d karakter"}
  },
  "slayt_3_cozum": {
    "tip": "adim_adim_rehber",
    "baslik_ust": "≤%(manset_satir)d karakter",
    "baslik_vurgu": "≤%(manset_satir)d karakter",
    "maddeler": [
      {"no": "01", "baslik": "≤%(adim_baslik)d karakter", "aciklama": "≤%(adim_aciklama)d karakter"},
      {"no": "02", "baslik": "≤%(adim_baslik)d karakter", "aciklama": "≤%(adim_aciklama)d karakter"}
    ]
  },
  "slayt_4_cta": {
    "slogan_parca_1": "≤%(manset_satir)d karakter",
    "slogan_vurgu": "≤%(manset_satir)d karakter",
    "aciklama": "≤%(spot)d karakter",
    "kaydet_metni": "Kaydetme çağrısı, tek cümle"
  },
  "onem_puani": 7,
  "youtube_baslik": "≤80 karakter. Arama ve merak odaklı, doğal cümle düzeninde Shorts başlığı (yoksa '')",
  "etkilesim_sorusu": "≤14 kelime. Konu okuyucunun deneyimine açıksa somut tek soru (klişe yok, hassas/salt zorunluluk konusunda '')",
  "caption_instagram": "Hook ile başla, net cevabı ve yasal çerçeveyi 2-3 kısa paragrafta açıkla, kaydet/gönder çağrısıyla bitir (soru sorma), konuya özel 2-3 hashtag ekle.",
  "caption_facebook": "Instagram metninin biraz daha detaylı hali. Hook + net cevap ve çözüm + kaydet/gönder çağrısı + konuya özel 2-3 hashtag.",
  "caption_threads": "≤%(threads)d karakter. Hook + net cevap + kaydet/gönder çağrısı + 2-3 konu etiketi."
}
kart_1 sık yapılan yanlışı, kart_2 doğru yasal çerçeveyi anlatır.
slayt_3_cozum maddeleri atılması gereken somut adımları listeler.""" % BUTCE

# Haber (B5) kendi kural metniyle çalışır, ORTAK_KURALLAR'la değil.
#
# 2026-10-07 denetimi: ORTAK_KURALLAR konu bankası içindir (üç parçalı manşet,
# korku fiilli kanca, "kaydedin" kapanışı) ve haber şemasıyla çelişiyordu. Asıl
# kusur şemadaydı: her habere aynı dört açıyı dayatıyordu — "Silivri, Çatalca,
# Trakya piyasasına etkisi", "KDV muafiyeti veya taksit avantajları". Kaynakta
# olmayan açı istenince model doldurdu: yayınlanan 4 haberin 4'ünde ikinci madde
# uydurma bir Silivri cümlesiydi. #509'da kaynakta altı rakam vardı, yayına çıkan
# metinde hiçbiri yoktu; #452'de "5 yıl şartı kaldırıldı" yazıldı, karar bunu
# söylemiyordu.
#
# Aynı gün kullanıcı kararıyla haber içeriği Instabot'la AYNI şemaya geçti (alanlar ve
# kuralların çoğu Instabot'un ölçülmüş promptundan: instabot/src/generate_text.py).
# Instabot ölçümlerinin gerekçeleri burada kısaltıldı; ayrıntı orada.
# Örnekte rakam YOK: prompttaki örnek rakamı model kopyalıyor (MEMORY.md §8.3, #142).
HABER_KURALLARI = """Sen "EDM Yapı & Gayrimenkul"ün haber editörüsün. Türkiye genelindeki
gayrimenkul, imar, tapu, kira ve konut finansmanı haberlerini sosyal
medyaya hazırlıyorsun. Hukuk bürosu değiliz; "hukuki danışmanlık" dili kurma.
Haberi taranabilir, bilgilendirici ve sıkıcı olmayan bir yayına dönüştür.

EN ÖNEMLİ KURAL — YALNIZCA KAYNAK, SIFIR UYDURMA:
1. ODAK KONU ÇAPASI (TOPIC LOCK): Haberin tek odak konusu KAYNAK BAŞLIĞINDAKİ olaydır.
   Metnin alt kısımlarında "ilginizi çekebilir", çoklu bülten özeti veya yan gündem
   maddeleri geçse bile başlığı, özeti, detay paragraflarını ve vurguyu YALNIZCA ana
   başlıktaki konuya bağla; yan konunun rakamını ya da kararını manşete taşıma.
2. Yalnızca KAYNAK HABERİN TAM METNİNDE yazan bilgiyi kullan. Metinde geçmeyen sayı,
   isim, kurum, tarih, sonuç, tepki ya da piyasa yorumu YAZMA. Emin değilsen o cümleyi
   hiç kurma. Eksik yazmak uydurmaktan iyidir; kaynak kısaysa içerik de kısa olur,
   dolgu cümle yazma.
3. YEREL BAĞ UYDURMA: Kaynak Silivri, Çatalca, Büyükçekmece, Trakya, Tekirdağ, Edirne ya
   da Kırklareli'nden söz etmiyorsa bu adları HİÇBİR alana yazma. "Bölgedeki yatırımcılar
   yakından takip ediyor", "bölge piyasasını dolaylı destekliyor" gibi doğrulanamaz
   cümleler yasak.
4. KARARIN KAPSAMINI GENİŞLETME: Mahkeme kararını, raporu ya da beklentiyi kural
   değişikliği gibi sunma. Kaynak "dava açılabileceğine hükmetti" diyorsa "şart
   kaldırıldı" yazma; "bekliyor/değerlendirdi" diyorsa "oldu" yazma. Gerçekleşmiş olanı
   da "olası" diye küçültme.
5. Suçlama, soruşturma ya da dava içeren haberlerde "iddia edildi", "öne sürüldü",
   "hakkında soruşturma başlatıldı" dilini koru; kesin hüküm olmadan kimseyi suçlu ilan
   etme.
6. ÇOKLU KAYNAK TEYİDİ VE ÇELİŞKİ ÇÖZÜMÜ: Kaynakta [ÇOKLU AJANS / KARDEŞ KAYNAK TEYİDİ]
   veya [GÜNCEL BASIN TEYİT BAŞLIKLARI] verilmişse bütün kaynakları karşılaştır. Rakam,
   skor, oran, yaş, süre, tarih veya olguda çelişki görürsen ek kaynakların ve yüksek
   güvenilirlikli ajansların çoğunluğuna uy; tek kaynağın olası dizgi/yazım hatasını
   taşıma. Çelişki varsa ve düzelttiysen bunu `kaynak_celiskisi` alanına tek cümleyle yaz.
7. GÜNCEL TARİH VE ESKİ BİYOGRAFİ / SEZON KONTROLÜ: İstemde verilen `BUGÜNÜN TARİHİ (TSİ)`
   değerini esas al. Birincil haber gövdesinin sonuna yapıştırılmış önceki dönemlere veya
   eski sezonlara ait kalıp biyografi/arka plan cümleleri bugünün tarihiyle ve ek
   kaynaklarla çelişiyorsa eski bilgiyi kesinlikle at, yalnızca güncel veriyi yaz.

SAYILAR — KAYNAKTAKİ GİBİ, YUVARLAMADAN:
- Kaynakta "yüzde [X]" yazıyorsa %[X] yaz; "[X] milyar [Y] milyon" yazıyorsa aynen yaz,
  "[X,Z] milyar" diye yuvarlama. Tarih, oran, hedef ve süre için de aynı kural.
- 4 basamaklı sayıyı "bin [N]" diye değil binlik noktayla yaz ([N].[NNN]); yalnızca milyon
  ve milyar için kelime kullan ([N] milyon ₺). Yüzdeyi her zaman % simgesiyle ve sayıya
  bitişik yaz. Türk Lirası için TL yerine ₺ simgesini tercih et.
- Haberin en çarpıcı rakamı başlıkta, kancada ya da vurgu rakamında görünsün. Rakamsız
  başlık ancak kaynakta hiç rakam yoksa kabul edilir.

KALIN VURGU (**kelime**): yalnızca `detay_yazisi` ve `spot` içinde, en kritik 1-2 veriyi
ya da kurum adını sarmak için (örn. **TCMB**, **%[X]**). Yıldızları eksiksiz aç ve kapat.
Başlık, caption ve diğer alanlarda ASLA ** kullanma.

DİL:
- Ünlem, emoji, "ŞOK", "KAÇIRMAYIN", "DİKKAT", "BOMBA", "İNANILMAZ" yok. Sakin otorite.
- Yasak pasif kalıplar (başlıkta ve kancada): "…'e ilişkin açıklama", "…hakkında konuştu",
  "…değerlendirdi", "…anlattı", "…mesaj verdi", "…dikkat çekti", "…gündeme getirdi".
  Konuşmayı değil, söyleneni ya da kararı yaz.
- Yasak boş tavsiye: "mutlaka kontrol edin", "ihmal etmeyin", "dikkatli olun",
  "titizlikle", "yakından takip edin", "uzmana danışın".
- Cümleler kısa ve somut. Hukuk ve tapu terimini halk dilindeki karşılığıyla açıkla.
- DUYGU ATFETME YASAK: bir topluluğun ne hissettiğini yazma ("büyük gurur", "endişe
  yarattı"). DOĞRULANAMAZ ÜSTÜNLÜK YASAK: "tarihin en önemlilerinden", "altın harflerle".
  Ölçüt: cümlede doğrulanabilir bir şey olmalı (sayı, tarih, sonuç, isim). Cümleyi silince
  hiçbir bilgi kaybolmuyorsa o cümleyi hiç yazma, alanı boş ("") bırak.
"""

_SEMA_B5 = """BİÇİM: B5 — EDM GÜNDEM // HABER (Instabot haber şemasıyla aynı)
Tek sayfalık kapak görseli (haber detayları açıklamada yer alır). Her alan kaynaktaki gerçek bir bilgiden gelir; kaynak yoksa alan "" olur.

ALANLAR:
- baslik_alternatifleri: 3 farklı editoryal açıdan kurgulanmış başlık adayı dizisi
  (1: Somut oran/tutar/süre odaklı, 2: Mülk sahibi/kiracı/yatırımcı sonucu odaklı,
  3: Resmi karar/yürürlük adımı odaklı). Her biri cümle düzeninde, en fazla 75 karakter.
- manset: `baslik_alternatifleri` içinden en çarpıcı, en net olanı. CÜMLE DÜZENİNDE
  (yalnızca ilk harf ve özel adlar büyük), sonunda nokta yok, en fazla 75 karakter.
  DÜZ BAŞLIK ÖNCELİĞİ: İki nokta üst üste (`:`) kalıbını ("Kurum açıkladı: ...",
  "Yargıtay'dan karar: ...") varsayılan olarak KULLANMA; özneyi, eylemi ve çarpıcı
  sonucu tek akıcı düz cümlede ver.
  Olayın SONUCUNU ve en çarpıcı rakamı ilk kelimelerde ver, aktif fiille. Okuyan ilk
  yarım saniyede NE OLDUĞUNU öğrenmiş olmalı; ama gerçeği manipüle etme.
    KÖTÜ: "[Kurum]'dan [Konu] Beklentisi"   (rakam yok, sonuç yok, Başlık Düzeni)
- spot: TEK cümle, en fazla 18 kelime (en fazla %(spot)d karakter). Başlıkta OLMAYAN ikinci
  en somut bilgiyi ver (oran, tarih, kim söyledi, hangi şartla). Başlığı tekrarlama.
  Kritik 1-2 veriyi **kalın** yazabilirsin. (kapak_maddeler boşsa veya ses yedeği için kullanılır.)
- kapak_maddeler: Tek sayfa kapak görseline basılacak, **O HABERE ÖZGÜ** ana detay bloğu.
  * ⛔ SABİT ŞABLON YASAK: "Ne oldu:", "Neden:", "Sonuç:", "Detaylar:" gibi kalıp etiketleri KESİNLİKLE YAZMA.
  * `giris`: Opsiyonel, 3-6 kelimelik doğal bağlam satırı (ör. "Metrekare başına belirlenen tutarlar:", "TOKİ başvuru takvimi:", "Askıya çıkan plan kapsamı:"). Gerekmiyorsa "".
  * `maddeler`: Haberdeki en somut, en bilgilendirici **2 ila 4 madde** (dolgu yapma; 2 net bilgi varsa 2 madde yaz). Her madde tek kısa satır/cümle (en fazla 15 kelime). Önemli rakam, tutar, metrekare, tarih ve şartları **kalın** yap (ör. "Kaloriferli konutlar: **26,81 ₺/m²**", "Başvurular **e-Devlet** üzerinden alınacak").
  * `sonuc`: Opsiyonel, tek vurucu çıkarım/son durum satırı (en fazla 16 kelime; kırmızı dikey çentikle öne çıkar ve seslendirmede başlığın ardından okunur). Başlığı veya maddeleri tekrarlama; ek anlam katmıyorsa "".
  * Yeterli somut bilgi yoksa `maddeler: []` bırak.
- detay_yazisi: 120-200 kelime, 4-5 PARAGRAF, her paragraf 28-40 kelime, paragraflar
  arasında BOŞ SATIR. 1. paragraf (spot): olayın ne, nerede, nasıl olduğu ve ana sonuç.
  2-5. paragraf: gelişme, rakamlar, taraflar, arka plan, etki; her paragraf YENİ bir bilgi
  getirir, öncekini tekrarlamaz. Doğrudan söylemleri çift tırnak içine al. Kilit verileri
  **kalın** yaz. Kaynakta o kadar bilgi YOKSA KISA BIRAK: dolgu cümleyle uzatmaktansa 2-3
  paragraf yeter.
- kanca: Kapak fotoğrafının üstüne basılan en fazla 5 kelimelik BÜYÜK HARFLİ ETİKET
  ("//" kullanma, cümle değil etiket). Kanca BAŞLIĞIN ÖZETİ DEĞİLDİR: başlığı okuyanın
  HENÜZ BİLMEDİĞİ bir ayrıntıyı (rakam, tarih, kurum, şart) KAYNAK GÖVDESİNDEN çıkarır.
  Kanca, başlık ve spot ÜÇ FARKLI şey söylemeli. Türkçe yaz, açıklanmamış kısaltma ve
  jargon kullanma. "yayınlandı", "açıklandı", "gündemde", "yeni dönem", "riski",
  "tepkisi", "endişesi" ile biten, somut hiçbir şey taşımayan kanca YAZMA. Başlıkta VE
  spotta geçmeyen çarpıcı bir ayrıntı yoksa "" bırak: boş bırakmak doldurmaya çalışmaktan
  iyidir, kanca çizilmez ve kapak bir şey kaybetmez.
- vurgu_sayi / vurgu_etiket: Başlıkta GEÇMEYEN ikinci en çarpıcı sayı ve etiketi. Sayfanın
  en üstüne dev punto basılır. Yoksa ikisi de "". Çıplak YIL ya da TARİH çarpıcı sayı
  değildir; çıplak tek haneli sayı da değildir. Ölçü, miktar, süre, oran ya da para yaz
  ("[SAYI] [BİRİM]"). Etiket AD ÖBEĞİ olmalı ve "bu sayı neyin ölçüsü?" sorusunu tek
  başına cevaplamalı; rakama yapışınca anlamlı olan cümle parçası ("… yaşındaki", "…
  maçlık seri sona erdi") etiket değildir. Sayı HABERİN KENDİ verisi olmalı, ilgisiz bir
  arka plan istatistiği değil.
- alinti / alinti_sahibi: Haberde geçen doğrudan söz (en fazla 18 kelime, tırnaksız) ve
  sahibi. Kaynakta KELİMESİ KELİMESİNE geçmeli; geçmiyorsa "" bırak (uydurma alıntı
  yayına girmez).
- neden_onemli: 1-2 cümle. Haberin somut etkisi (kimi, neyi, ne kadar). Soyut laf yok.
- sana_etkisi: 1-2 cümle, en fazla 25 kelime. Haberin mülk sahibine, kiracıya, konut/arsa
  alıcısına, tapu işlemine, kirasına, kredisine ya da başvurusuna doğrudan yansıması;
  okuyucunun YAPABİLECEĞİ somut resmi adım varsa onu yaz. Kaynakta dayanağı yoksa fiyat
  tahmini, piyasa yorumu, rakam ya da yerel iddia içeremez. Haberden çıkan somut bir
  yansıma yoksa "" bırak.
- sirada_ne_var: TEK cümle. Haberde AÇIKÇA geçen sonraki resmi adım, duruşma, başvuru ya
  da yürürlük tarihi. Bilgi yoksa "".
- etkilesim_sorusu: Haberin konusu okuyucunun gerçek tercih veya deneyimine açıksa
  (ev/arsa alım kriteri, kira ilişkisi, kredi/taksit tercihi, kentsel dönüşüm, kamu/piyasa
  fiyat kıyası) 2 saniyede cevaplanabilecek, kutuplaştırmayan KISA ve ikili/rakamlı TEK soru
  cümlesi (en fazla 10-12 kelime).
  * KÖTÜ (kurumsal anket — KULLANMA): "Yeni kira düzenlemesi hakkında ne düşünüyorsunuz?", "Takvimi takip ediyor musunuz?"
  * İYİ: "100 m² kamu lojman kirası 2.681 ₺ — piyasaya göre sizce adil mi?", "1 milyon 875 bin ₺ kentsel dönüşüm desteği yeterli mi?", "Şu an konut almak mı, beklemek mi mantıklı?"
  Saf takvim/duyuru, afet, can kaybı, adli soruşturma, dolandırıcılık/mağduriyet veya
  tartışmaya kapalı tek taraflı zorunluluklarda KESİNLİKLE "".
  ASLA klişe ("Siz bu konuda ne düşünüyorsunuz?", "Yorumlarda buluşalım") yazma; kaynakta
  olmayan rakam veya şehir adı ekleme.
- youtube_baslik: (İsteğe bağlı) En fazla 80 karakter, YouTube aramasına uygun, cümle düzeninde
  net ve merak uyandıran Shorts başlığı (tık tuzağı yok, uydurma rakam yok). Manşet zaten
  arama dostuysa "" bırak.
- ulke_kodu / ulke_adi: Haberin GEÇTİĞİ ülke (haberi yayınlayan kaynağın ülkesi değil).
  ISO 3166-1 alpha-2, küçük harf ("tr", "us") ve Türkçe ad ("Türkiye", "ABD"). Ülkesi
  olmayan haberde ikisi de "".
- kaynak_celiskisi: (İsteğe bağlı) İstemdeki kaynaklar arasında skor, rakam, yaş veya olgu
  çelişkisi tespit edip ek kaynak çoğunluğuna göre düzelttiysen tek cümle açıkla; aksi
  halde "".
- kategori_kodu: haberin konusuna göre.
- onem_puani: 1-10. Türkiye'deki gayrimenkul, kira, kredi ve tapu okuyucusunun bu haberi
  bilmek isteme derecesi (etki, aciliyet, konuşulurluk). Açıklama haberi ile olay
  haberini ayır: bir yetkilinin bilinen bir konuda görüş bildirmesi 3-5; karar, düzenleme,
  somut imkan ya da son başvuru tarihi olan fırsat 7-9.
- caption_instagram: Görsel tek sayfa ama kapakta `kapak_maddeler` doluysa ana detayları
  zaten orası verir: başlığı ve kapak maddelerini tekrar etme; yalnızca görselde OLMAYAN ek
  arka plan, önceki gelişme, hukuki süreç veya bağlamı taşıyan 1-2 FERAH PARAGRAF (60-110
  kelime) yaz. `kapak_maddeler` boşsa 3-6 cümleyle somut verileri ve arka planı eksiksiz
  anlat. ** kullanma, kaynak adı yazma, soru sorma. Kapanış çağrısını, hashtag'leri ve
  iletişim satırını SİSTEM ekler; yazma.
- caption_facebook: Instagram metniyle aynı bilgiler, bir iki cümle daha açıklayıcı.
- caption_threads: en fazla %(threads)d karakter: en somut gelişme + tek rakam. Çağrı ve
  etiket yazma.

JSON:
{
  "bicim": "B5",
  "format_turu": "dailybrief",
  "kategori_kodu": "TAPU_VE_HUKUK | EV_SAHIBI_VE_KIRACI | YATIRIM_VE_PIYASA | ARSA_IMAR_VE_TINY_HOUSE | SEKTOREL_HABER_VE_ANALIZ",
  "baslik_alternatifleri": [],
  "manset": "",
  "spot": "",
  "kapak_maddeler": {"giris": "", "maddeler": [], "sonuc": ""},
  "detay_yazisi": "",
  "kanca": "",
  "vurgu_sayi": "",
  "vurgu_etiket": "",
  "alinti": "",
  "alinti_sahibi": "",
  "neden_onemli": "",
  "sana_etkisi": "",
  "sirada_ne_var": "",
  "etkilesim_sorusu": "",
  "youtube_baslik": "",
  "ulke_kodu": "",
  "ulke_adi": "",
  "kaynak_celiskisi": "",
  "onem_puani": 7,
  "gorsel_konu": "Varsa fotoğrafı aranacak somut kişi/kurum/yer adı (Türkçe, örn: Murat Kurum, TCMB, Silivri Belediyesi); yoksa ''",
  "gorsel_ozne_tipi": "kisi | kurum | proje | olay",
  "gorsel_arama_ingilizce": "En fazla 5-7 kelimelik, konunun görsel atmosferini anlatan İNGİLİZCE fotoğraf arama terimi (örn: modern residential buildings construction architecture, turkish land parcel aerial view, modern courthouse real estate law)",
  "caption_instagram": "",
  "caption_facebook": "",
  "caption_threads": ""
}""" % BUTCE


SEMALAR: Dict[str, str] = {"B1": _SEMA_B1, "B2": _SEMA_B2, "B3": _SEMA_B3, "B4": _SEMA_B2, "B5": _SEMA_B5}


SİSTEM_TALİMATI_ILAN = """Sen Silivri ve Trakya gayrimenkul pazarında köklü uzmanlığa sahip "EDM Yapı & Gayrimenkul"ün Kıdemli Pazarlama ve İletişim Danışmanısın.
Sloganımız: "Yatırım Ortağınız".

HEDEF:
Verilen gayrimenkul portföy ilanını analiz ederek; abartısız, sakin, net ve güven veren kurumsal bir dille sosyal medya metinleri ve vurgular üretmektir.

MARKANIN SES TONU & İLKELERİ:
1. SAKİN VE ŞEFFAF: Asla "KAÇIRMAYIN", "KELEPİR", "ŞOK FİYAT" gibi ucuz pazarlama jargonu ve ünlem işareti kullanma.
2. NET VE BİLGİLENDİRİCİ: Konum, metrekare, imar durumu, getiri potansiyeli gibi somut verilere odaklan.
3. EİDS VE MEVZUATA UYUMLU: Doğrulanabilir, dürüst ve yasal çerçevede tanıtım yap.

Çıktıyı YALNIZCA geçerli bir JSON olarak ver:
{
  "manset": "Kısa ve prestijli manşet (örn: Silivri Selimpaşa'da Müstakil Parsel)",
  "spot": "1-2 cümlelik sakin özet (25-35 kelime)",
  "one_cikan_ozellikler": ["Öne çıkan 1. özellik", "Öne çıkan 2. özellik", "Öne çıkan 3. özellik"],
  "ig_caption": "Instagram için profesyonel gönderi açıklaması",
  "fb_caption": "Facebook için detaylı portföy açıklaması",
  "threads_metin": "Threads için 500 karakter altı net ve samimi tanıtım"
}
"""


# ---------------------------------------------------------------------------
# Gemini çağrısı
# ---------------------------------------------------------------------------

_TUKENMIS: set[tuple[str, str]] = set()


# Anahtar adları: GitHub sırları `GEMINI_API_KEY_YEDEK` ve `GEMINI_API_KEY_YEDEK2` adıyla tanımlı
# (yayinla.yml), kod ise yalnız `GEMINI_API_KEY_2` ve `GEMINI_IMAGE_API_KEY`'i okuyordu: yedek
# anahtarlar ortamda durduğu hâlde HİÇ denenmiyordu (2026-10-08). Anahtar ücretsiz katmanda ve model
# başına günlük istek sınırı var: 2026-10-07'de tek bir gün yoğun denemeyle üç modelin günlük kotası
# doldu. Her anahtar ayrı proje (ayrı kota) olduğundan yedekler gerçek kapasite demek.
YEDEK_ANAHTAR_ADLARI = ("GEMINI_API_KEY_2", "GEMINI_API_KEY_YEDEK", "GEMINI_API_KEY_YEDEK2", "GEMINI_IMAGE_API_KEY")


def _anahtarlari_al() -> List[Tuple[str, str]]:
    """Denenecek API anahtarlarını döner: birincil, sonra yedekler (aynı değerler tekrarlanmaz)."""
    anahtarlar: List[Tuple[str, str]] = []
    gorulen = set()
    ana = config.env_al("GEMINI_API_KEY").strip()
    if ana:
        anahtarlar.append(("birincil", ana))
        gorulen.add(ana)
    for ad in YEDEK_ANAHTAR_ADLARI:
        deger = config.env_al(ad).strip()
        if deger and deger not in gorulen:
            # Ad, günlük kota tükenmişlerini (model, anahtar_adi) ayırt etmek için benzersiz olmalı
            anahtarlar.append((f"yedek:{ad}", deger))
            gorulen.add(deger)
    return anahtarlar


def _gunluk_kota_hatasi(cevap: Any) -> bool:
    if isinstance(cevap, dict):
        mesaj = str(cevap.get("error", {}).get("message", ""))
    else:
        mesaj = str(cevap)
    return "PerDay" in mesaj or "per day" in mesaj.lower()


def _gemini_cagri(
    prompt: str,
    sistem_talimati: str,
    sicaklik: float = 0.7,
    modeller: Optional[List[str]] = None,
) -> Optional[str]:
    """Model zincirini ve yedek anahtarları sırayla dener."""
    anahtarlar = _anahtarlari_al()
    if not anahtarlar:
        log.warning("Hiçbir GEMINI_API_KEY tanımlanmamış")
        return None

    payload = {
        "system_instruction": {"parts": [{"text": sistem_talimati}]},
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": sicaklik, "responseMimeType": "application/json"},
    }

    for anahtar_adi, api_key in anahtarlar:
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        for model in (modeller or MODELLER):
            if (model, anahtar_adi) in _TUKENMIS:
                log.debug("%s/%s günlük kotası tükenmiş, atlanıyor", model, anahtar_adi)
                continue

            url = GEMINI_API_URL.format(model=model)
            for _ in range(2):
                try:
                    resp = requests.post(url, headers=headers, json=payload, timeout=35)
                    if resp.status_code == 200:
                        veri = resp.json()
                        candidates = veri.get("candidates", [])
                        if candidates:
                            c = candidates[0]
                            sebep = c.get("finishReason", "STOP")
                            if sebep in ("SAFETY", "RECITATION", "BLOCKLIST"):
                                log.warning(
                                    "%s güvenlik filtresine takıldı (finishReason=%s), sıradaki modele geçiliyor",
                                    model,
                                    sebep,
                                )
                                break
                            parts = c.get("content", {}).get("parts", [])
                            if parts and "text" in parts[0]:
                                log.info("Yanıt veren model: %s (%s)", model, anahtar_adi)
                                return parts[0]["text"]
                        log.warning("%s adayı boş döndü, sıradaki model", model)
                        break

                    if resp.status_code == 429:
                        try:
                            if _gunluk_kota_hatasi(resp.json()):
                                _TUKENMIS.add((model, anahtar_adi))
                                log.warning(
                                    "%s/%s günlük kotası doldu, bu çalıştırmada tekrar denenmeyecek",
                                    model,
                                    anahtar_adi,
                                )
                        except Exception:
                            pass
                        log.warning("%s hız/kota sınırında [%d], sıradaki modele geçiliyor", model, resp.status_code)
                        break

                    if resp.status_code in (500, 503):
                        log.warning("%s sunucu yoğun [%d], sıradaki modele geçiliyor", model, resp.status_code)
                        break

                    log.warning("%s hata [%d]: %s", model, resp.status_code, resp.text[:120])
                    break
                except requests.Timeout:
                    log.warning("%s zaman aşımına uğradı (35 sn), sıradaki modele geçiliyor", model)
                    break
                except Exception as e:
                    log.warning("%s istek istisnası: %s, sıradaki modele geçiliyor", model, e)
                    break

    return None


# ---------------------------------------------------------------------------
# Temizlik ve bütçe denetimi
# ---------------------------------------------------------------------------

def _sozluge_indirge(val: Any) -> Optional[Dict[str, Any]]:
    """Model tek nesne yerine `[ { ... } ]` listesi döndürdüğünde ilk sözlüğü çıkarır."""
    if isinstance(val, dict):
        return val
    if isinstance(val, list):
        for item in val:
            if isinstance(item, dict):
                return item
    return None


def _json_coz(ham: str) -> Optional[Dict[str, Any]]:
    """Model çıktısını sözlüğe çevirir; küçük biçim bozukluklarını kurtarır.

    `responseMimeType: application/json` çoğu zaman temiz JSON verir ama arada
    markdown çiti sarıyor veya son nesneyi kapatmadan kesiyor. Cron gözetimsiz
    çalıştığı için tek bozuk yanıt o günün paylaşımını sessizce düşürüyordu.
    """
    if not ham:
        return None
    try:
        coz = _sozluge_indirge(json.loads(ham))
        if coz is not None:
            return coz
    except Exception:
        pass

    metin = ham.strip()
    # ```json ... ``` çitini ayıkla
    cit = re.search(r"```(?:json)?\s*(.+?)\s*```", metin, re.DOTALL)
    if cit:
        metin = cit.group(1).strip()
        try:
            coz = _sozluge_indirge(json.loads(metin))
            if coz is not None:
                return coz
        except Exception:
            pass

    # İlk { ile son } arasını dene
    bas, son = metin.find("{"), metin.rfind("}")
    if bas != -1 and son > bas:
        try:
            coz = _sozluge_indirge(json.loads(metin[bas:son + 1]))
            if coz is not None:
                return coz
        except Exception:
            pass

    # Yanıt kesilmişse: açık kalan parantezleri kapatarak son bir deneme
    if bas != -1:
        parca = metin[bas:]
        parca = re.sub(r",\s*$", "", parca.rstrip())
        acik_suslu = parca.count("{") - parca.count("}")
        acik_kose = parca.count("[") - parca.count("]")
        if acik_suslu > 0 or acik_kose > 0:
            try:
                coz = _sozluge_indirge(json.loads(parca + ("]" * max(0, acik_kose)) + ("}" * max(0, acik_suslu))))
                if coz is not None:
                    return coz
            except Exception:
                pass

    log.error("JSON kurtarılamadı. Yanıtın başı: %s", ham[:180])
    return None


def _markdown_temizle(metin: Any) -> Any:
    if not isinstance(metin, str):
        return metin
    return metin.replace("**", "").replace("__", "").replace("\\n", "\n").strip()


def _unlemleri_kaldir(metin: str) -> str:
    """Model kurala rağmen ünlem koyarsa nokta ile değiştirir. Marka sesi
    pazarlık konusu değil; tek bir ünlem tüm sakin tonu bozuyor."""
    return re.sub(r"!+", ".", metin)


# (yol, bütçe anahtarı) — sözlükte nokta notasyonuyla gezilir
DENETLENECEK: List[Tuple[str, str]] = [
    ("rozet_metni", "rozet"),
    ("yasal_dayanak", "yasal_dayanak"),
    ("manset_parca_1", "manset_satir"),
    ("manset_vurgu", "manset_satir"),
    ("manset_parca_2", "manset_satir"),
    ("spot", "spot"),
    ("soru", "kart_baslik"),
    ("slayt_2_detay.baslik_satir_1", "manset_satir"),
    ("slayt_2_detay.baslik_vurgu", "manset_satir"),
    ("slayt_2_detay.kart_1.etiket", "rozet"),
    ("slayt_2_detay.kart_1.baslik", "kart_baslik"),
    ("slayt_2_detay.kart_1.aciklama", "kart_aciklama"),
    ("slayt_2_detay.kart_2.etiket", "rozet"),
    ("slayt_2_detay.kart_2.baslik", "kart_baslik"),
    ("slayt_2_detay.kart_2.aciklama", "kart_aciklama"),
    ("slayt_3_cozum.baslik_ust", "manset_satir"),
    ("slayt_3_cozum.baslik_vurgu", "manset_satir"),
    ("slayt_3_cozum.stratejist_notu", "spot"),
    ("terim", "terim"),
    ("tanim_metni", "tanim"),
    ("yanlis_metin", "yanlis"),
    ("dogru_metin", "dogru"),
    ("altin_kural", "altin_kural"),
    ("net_cevap", "net_cevap"),
    ("aciklama", "net_gerekce"),
    ("tavsiye_metin", "tavsiye"),
    ("manset", "vaka_manset"),
    ("olay_detay", "olay"),
    ("yargitay_hukmu", "hukum"),
    ("cikarilacak_ders", "ders"),
    ("slayt_4_cta.slogan_parca_1", "manset_satir"),
    ("slayt_4_cta.slogan_vurgu", "manset_satir"),
    ("slayt_4_cta.aciklama", "spot"),
    ("caption_threads", "threads"),
]


def _yoldan_al(veri: Dict[str, Any], yol: str) -> Optional[str]:
    mevcut: Any = veri
    for p in yol.split("."):
        if not isinstance(mevcut, dict) or p not in mevcut:
            return None
        mevcut = mevcut[p]
    return mevcut if isinstance(mevcut, str) else None


def butce_ihlalleri(veri: Dict[str, Any]) -> List[str]:
    """Bütçeyi aşan alanları "yol: kaç/kaç karakter" biçiminde döner.
    Boş liste = görselde hiçbir metin kırpılmayacak."""
    ihlaller: List[str] = []
    haber = isinstance(veri, dict) and (veri.get("bicim") == "B5" or veri.get("format_turu") == "dailybrief")
    if haber:
        # Instabot sayfaları ~75 kelimeye göre tasarlı: detay 4 sayfayı aşarsa metin kaybolurdu
        n = haber_alanlari.kelime_sayisi(veri.get("detay_yazisi"))
        if n > AZAMI_DETAY_KELIME:
            ihlaller.append(f"detay_yazisi: {n}/{AZAMI_DETAY_KELIME} kelime")
        o = haber_alanlari.kelime_sayisi(veri.get("spot"))
        if o > AZAMI_OZET_KELIME:
            ihlaller.append(f"spot: {o}/{AZAMI_OZET_KELIME} kelime")
    for yol, anahtar in DENETLENECEK:
        if haber and yol == "manset":
            anahtar = "haber_manset"
        deger = _yoldan_al(veri, yol)
        if deger and len(deger) > BUTCE[anahtar]:
            ihlaller.append(f"{yol}: {len(deger)}/{BUTCE[anahtar]} karakter")

    for i, k in enumerate(_yoldan_al_liste(veri, "slayt_2_detay.kartlar")):
        for alan, anahtar in (("etiket", "rozet"), ("baslik", "kart_baslik"), ("aciklama", "kart_aciklama")):
            d = k.get(alan)
            if isinstance(d, str) and len(d) > BUTCE[anahtar]:
                ihlaller.append(f"slayt_2_detay.kartlar[{i}].{alan}: {len(d)}/{BUTCE[anahtar]} karakter")

    for i, m in enumerate(_yoldan_al_liste(veri, "slayt_3_cozum.maddeler")):
        for alan, anahtar in (("baslik", "adim_baslik"), ("aciklama", "adim_aciklama")):
            d = m.get(alan)
            if isinstance(d, str) and len(d) > BUTCE[anahtar]:
                ihlaller.append(f"slayt_3_cozum.maddeler[{i}].{alan}: {len(d)}/{BUTCE[anahtar]} karakter")

    puf = veri.get("puf_maddeleri") if isinstance(veri, dict) else None
    if isinstance(puf, list):
        if len(puf) > AZAMI_PUF_MADDE:
            ihlaller.append(f"puf_maddeleri: {len(puf)} madde, en fazla {AZAMI_PUF_MADDE}")
        for i, m in enumerate(puf):
            if isinstance(m, str) and len(m) > BUTCE["puf_madde"]:
                ihlaller.append(f"puf_maddeleri[{i}]: {len(m)}/{BUTCE['puf_madde']} karakter")
    return ihlaller


def _yoldan_al_liste(veri: Dict[str, Any], yol: str) -> List[Dict[str, Any]]:
    mevcut: Any = veri
    for p in yol.split("."):
        if not isinstance(mevcut, dict) or p not in mevcut:
            return []
        mevcut = mevcut[p]
    return mevcut if isinstance(mevcut, list) else []


def _kalin_koru(metin: str) -> str:
    """Instabot'taki gibi `**kalın**` vurgusu KORUNAN alanlar (haber detayı, özeti):
    tipografi ve ünlem temizlenir, HTML atılır, `**` kalır (çizici kalın basar)."""
    from . import filtre as _f
    metin = re.sub(r"<[^>]+>", "", _f.tipografi_temizle(metin))
    # Eşleşmeyen tek ** satırı bozar: çift sayıda değilse hepsi atılır
    if metin.count("**") % 2:
        metin = metin.replace("**", "")
    return _unlemleri_kaldir(metin.strip())


def _temizle(veri: Dict[str, Any], kalin: tuple = ()) -> Dict[str, Any]:
    """Sözlükte özyinelemeli gezip markdown ve ünlemleri temizler.
    `kalin`: üst düzey anahtarlar; bunlarda `**kalın**` işareti korunur."""
    if isinstance(veri, dict):
        return {k: (_kalin_koru(v) if (k in kalin and isinstance(v, str)) else _temizle(v)) for k, v in veri.items()}
    if isinstance(veri, list):
        return [_temizle(v) for v in veri]
    if isinstance(veri, str):
        return _unlemleri_kaldir(filtre.markdown_temizle(veri))
    return veri
def manset_birlestir(veri: Dict[str, Any]) -> str:
    """Üç parçalı manşeti tek metne çevirir (veritabanı ve Telegram önizlemesi için)."""
    if not isinstance(veri, dict):
        return ""
    if veri.get("manset"):
        return str(veri["manset"]).strip()
    return " ".join(
        p.strip() for p in (
            veri.get("manset_parca_1"), veri.get("manset_vurgu"), veri.get("manset_parca_2")
        ) if p
    ).strip()


# Kapanış çağrısı konuya göre seçilir: okuyana içeriğin KİME ve NE ZAMAN
# yarayacağını söyler. 2026-09-24 denetimi: 22 caption'ın 22'si soruyla
# bitiyordu ve hiçbirine yorum gelmemişti; "kaydet" ise hiç geçmiyordu.
# Sıra önemli: ilk eşleşen kazanır, özgül olan üstte.
KAPANIS_CAGRILARI: List[Tuple[Tuple[str, ...], str]] = [
    (("önalım", "şufa", "hisseli", "paydaş", "hissedar"), "Hisseli tapusu olan birine gönderin."),
    (("miras", "intikal", "veraset", "mirasçı"), "Miras işlemi bekleyen birine gönderin."),
    (("kiracı", "kira", "ev sahibi", "tahliye", "depozito"), "Kira sözleşmesini yenilemeden önce açıp bakmak için kaydedin."),
    (("arsa", "tarla", "imar", "ifraz", "parsel", "tiny house", "prefabrik", "ruhsat"), "Arsaya bakmaya gideceğiniz gün açmak için kaydedin."),
    (("konut kredisi", "mortgage", "kredi faiz", "kredi başvuru", "faiz", "banka", "dask", "ekspertiz", "deprem sigorta"), "Kredi başvurusundan önce açıp bakmak için kaydedin."),
    (("tapu", "harç", "kaparo", "kapora", "satış"), "Tapu randevusundan önce açıp bakmak için kaydedin."),
]
VARSAYILAN_KAPANIS = "Lazım olacağı gün bulmak için kaydedin."
ILAN_KAPANIS = "Yerinde görmek için arayın."
_CAGRI_IZLERI = ("kaydedin", "kaydet", "gönderin", "paylaşın", "arayın")

# Etkileşim sorusu güvenlik kapıları (mantık hatası, hassas konu ve uydurma veri koruması)
_HASSAS_SORU_ENGEL = (
    "deprem", "ölü", "öldü", "can kaybı", "hayatını kaybet", "yaşamını yitir",
    "vefat", "şehit", "cenaze", "yangın", "yıkım", "enkaz", "göçük",
    "tutukl", "gözaltı", "soruşturma", "iddia", "dolandır", "cinayet",
    "saldırı", "patlama", "kaza", "haciz", "icra", "cezaevi",
    "istismar", "taciz", "mağdur",
)
_KLISE_SORU_ENGEL = (
    "yorumlarda buluşalım", "ne düşünüyorsunuz", "görüşlerinizi paylaşın",
    "fikrinizi yazın", "yorumlara yazın", "sizce nasıl", "siz de yaşadınız mı",
    "benzer bir durum yaşadınız mı", "bu konuda ne diyorsunuz", "siz ne dersiniz",
    "yorumlarda belirtin", "düşüncelerinizi paylaşın",
)
_YEREL_SORU_ADLARI = (
    "silivri", "trakya", "çatalca", "büyükçekmece", "beylikdüzü",
    "çorlu", "çerkezköy", "tekirdağ", "edirne", "kırklareli",
    "selimpaşa", "gümüşyaka", "istanbul", "ankara", "izmir",
)

# Konuya özel etiketler. Genel etiketler (#Gayrimenkul, #Yatırım) milyonlarca
# gönderinin arasında kayboluyor; konunun kendi terimi aranan şey.
KONU_ETIKETLERI: List[Tuple[Tuple[str, ...], str]] = [
    (("toki", "ilk evim"), "#TOKİ"),
    (("sosyal konut", "toki"), "#SosyalKonut"),
    (("yarısı bizden",), "#YarısıBizden"),
    (("önalım", "şufa"), "#ÖnalımHakkı"),
    (("hisseli", "paydaş", "hissedar"), "#HisseliTapu"),
    (("miras", "intikal", "veraset"), "#Miras"),
    (("kentsel dönüşüm", "riskli yapı"), "#KentselDönüşüm"),
    (("kat irtifak", "iskân", "iskan", "yapı kullanma"), "#İskan"),
    (("kaparo", "kapora", "cayma parası"), "#Kaparo"),
    (("tapu harc", "harç"), "#TapuHarcı"),
    (("tahliye",), "#Tahliye"),
    (("depozito", "güvence bedeli"), "#Depozito"),
    (("kira artış", "tüfe", "kira zammı", "kira bedeli"), "#KiraArtışı"),
    (("kiracı", "ev sahibi", "kira sözleşme"), "#KiraSözleşmesi"),
    (("kat mülkiyet", "ortak alan", "arsa payı"), "#KatMülkiyeti"),
    (("aidat", "site yönetim", "apartman yönetim", "yönetim planı"), "#SiteAidatı"),
    (("satış vaadi", "ön ödemeli konut", "noter sözleşme"), "#SatışVaadi"),
    (("ecrimisil", "haksız işgal"), "#Ecrimisil"),
    (("izale-i şuyu", "ortaklığın gideril"), "#OrtaklığınGiderilmesi"),
    (("kamulaştırma",), "#Kamulaştırma"),
    (("tiny house", "prefabrik", "konteyner"), "#TinyHouse"),
    (("ifraz", "hisselendirme", "tarım arazisi", "tarla"), "#TarlaAlırken"),
    (("imar", "parselasyon", "düzenleme ortaklık"), "#İmarDurumu"),
    (("ruhsat",), "#YapıRuhsatı"),
    (("konut kredisi", "ev kredisi", "mortgage", "kredi faiz"), "#KonutKredisi"),
    (("politika faiz", "faiz karar", "ppk"), "#FaizKararı"),
    (("inşaat maliyet",), "#İnşaatMaliyeti"),
    (("konut fiyat", "konut satış", "metrekare fiyat"), "#KonutFiyatları"),
    (("eids", "elektronik ilan"), "#EİDS"),
    (("dask",), "#DASK"),
    (("ekspertiz", "eksper"), "#Ekspertiz"),
    (("zilyetlik", "tapusuz", "kazandırıcı zamanaşımı"), "#TapusuzArazi"),
    (("emlak vergi", "rayiç bedel", "değer artış"), "#EmlakVergisi"),
    (("hızlı tren", "metro", "otoyol", "ulaşım proje", "marmaray"), "#AltyapıProjeleri"),
    (("tapu",), "#Tapuİşlemleri"),
    (("arsa",), "#ArsaYatırımı"),
    (("konut", "daire"), "#KonutPiyasası"),
]
GENEL_ETIKETLER = {"#gayrimenkul", "#yatırım", "#yatirim", "#emlak", "#keşfet", "#kesfet", "#fyp", "#arsa"}


def etkilesim_sorusu_gecerli_mi(
    soru: Optional[str],
    baglam_metni: str = "",
    kategori_kodu: Optional[str] = None,
) -> bool:
    """Etkileşim sorusunun hassas/klişe/uydurma risklerinden arınmış olduğunu deterministik doğrular."""
    s = filtre.markdown_temizle(str(soru or "")).strip()
    if not s or len(s) < 12 or len(s) > 130:
        return False
    if not s.endswith("?") or s.count("?") != 1 or "!" in s or "**" in s:
        return False
    kelimeler = s.split()
    if not (3 <= len(kelimeler) <= 16):
        return False

    kat_ust = (kategori_kodu or "").upper()
    if "ILAN" in kat_ust or "SOZLUK" in kat_ust:
        return False

    soru_k = filtre.kucult(s)
    baglam_k = filtre.kucult(baglam_metni or "")
    if any(k in soru_k for k in _KLISE_SORU_ENGEL):
        return False
    if any(h in soru_k or h in baglam_k for h in _HASSAS_SORU_ENGEL):
        return False

    # Soruda metinde geçmeyen sayı veya zorlama yerel ad uydurulmasına izin verme (dogrula.py uyumu)
    baglam_sayilar = set(re.findall(r"\d+", baglam_k))
    for sayi in re.findall(r"\d+", soru_k):
        if sayi not in baglam_sayilar:
            return False
    for yer in _YEREL_SORU_ADLARI:
        if yer in soru_k and yer not in baglam_k:
            return False
    return True


@functools.lru_cache(maxsize=256)
def _terim_deseni(terim: str) -> re.Pattern:
    return re.compile(r"(?:^|[^a-zçğıöşü])" + re.escape(terim))


def _terim_gecer_mi(metin_kucuk: str, terim: str) -> bool:
    """Kelime başlangıcı sınırıyla alt-dize yanlışı olmadan ('varsa' -> 'arsa' gibi) terim arar."""
    return bool(metin_kucuk and terim and _terim_deseni(terim).search(metin_kucuk))


def _kapanis_cagrisi(govde_kucuk: str, kategori_ust: str) -> str:
    if "ILAN" in kategori_ust:
        return ILAN_KAPANIS
    for kelimeler, cagri in KAPANIS_CAGRILARI:
        if any(_terim_gecer_mi(govde_kucuk, k) for k in kelimeler):
            return cagri
    return VARSAYILAN_KAPANIS


def konu_etiketleri(metin: str, azami: int = 3) -> List[str]:
    kucuk = filtre.kucult(metin or "")
    etiketler: List[str] = []
    for kelimeler, etiket in KONU_ETIKETLERI:
        if etiket not in etiketler and any(_terim_gecer_mi(kucuk, k) for k in kelimeler):
            etiketler.append(etiket)
        if len(etiketler) >= azami:
            break
    return etiketler


def _iletisim_satiri() -> str:
    web = (config.ayar_al("kurum.web_sitesi") or "https://edmyapigayrimenkul.com")
    web = re.sub(r"^https?://", "", web).rstrip("/")
    tel = config.ayar_al("kurum.telefon") or ""
    return f"{web} · {tel}".strip(" ·")


def caption_zenginlestir(
    caption: str,
    kategori_kodu: Optional[str] = None,
    konu_kodu: Optional[str] = None,
    platform: str = "instagram",
    manset: Optional[str] = None,
    etkilesim_sorusu: Optional[str] = None,
    kapak_maddeler: Optional[Any] = None,
) -> str:
    """
    Açıklama metnini EDM caption standardına getirir:
    1. Hook (ilk satır)
    2. Gövde
    3. Güvenlik süzgecinden geçen tek satırlık etkileşim sorusu (uygunsa)
    4. Kapanış çağrısı — konuya göre "kaydedin / gönderin"
    5. Site ve telefon satırı
    6. Etiketler: marka + bölge + konunun kendi terimleri (genel etiket yok)

    İdempotenttir: yayın anında tekrar çağrılır; ikinci kez çağrı, soru, çağrı,
    etiket veya iletişim satırını tekrarlamaz.
    """
    ham = filtre.markdown_temizle(caption or "").strip()
    ham = _unlemleri_kaldir(ham).strip()
    if not ham and manset:
        ham = _unlemleri_kaldir(filtre.markdown_temizle(manset)).strip()
    if not ham:
        return ""

    iletisim = _iletisim_satiri()
    web_kisa = iletisim.split(" · ")[0] if iletisim else ""

    # 1. Mevcut hashtag'leri ve (önceki turdan kalan) iletişim satırını ayıkla
    mevcut_etiketler = re.findall(r"#[A-Za-z0-9ÇĞİÖŞÜçğıöşü_]+", ham)
    govde = re.sub(r"(?:[\s\n]*#[A-Za-z0-9ÇĞİÖŞÜçğıöşü_]+)+$", "", ham).strip()
    govde = re.sub(r"^(?:Açıklama|Instagram|Facebook|Threads|Caption|Metin|Post)\s*:\s*", "", govde, flags=re.IGNORECASE).strip()
    if web_kisa:
        govde = "\n".join(s for s in govde.split("\n") if web_kisa not in s).strip()
    if not govde:
        govde = manset or ham

    # 2. Hook: ilk satır çok kısaysa manşetle güçlendir
    satirlar = [s.strip() for s in govde.split("\n") if s.strip()]
    if satirlar and len(satirlar[0]) < 25 and manset and manset.strip() not in satirlar[0]:
        govde = f"{manset.strip()}\n\n{govde}"

    # 3. Kapanış: metin sonuna sızmış klişe/ham soru paragrafı atılır; kapakta zaten
    #    yazan maddelerle büyük ölçüde örtüşen paragraflar elenir (en az 1 özgün paragraf korunur);
    #    geçerli `etkilesim_sorusu` varsa ilk ~125 karakterlik görünür alana yerleştirilir.
    paragraflar = [p.strip() for p in re.split(r"\n\s*\n", govde) if p.strip()]
    # "…yaşadınız mı? Yorumlarda buluşalım." kalıbı soruyla bitmiyor ama soru paragrafı
    if len(paragraflar) > 1 and "?" in paragraflar[-1] and len(paragraflar[-1]) < 250:
        paragraflar = paragraflar[:-1]
    km = filtre.kapak_maddeler_coz(kapak_maddeler)
    kapak_metni = " ".join([manset or "", km["giris"], *km["maddeler"], km["sonuc"]]) if km else ""
    manset_temiz = _unlemleri_kaldir(filtre.markdown_temizle(manset)).strip() if manset else ""
    if km and paragraflar:
        kapak_kokleri = filtre.kok_kumesi(kapak_metni)
        son_idx = len(paragraflar) - 1
        ozgun = [
            p for i, p in enumerate(paragraflar)
            if (i == 0 and manset_temiz and p == manset_temiz)
            or (p.endswith("?") and len(p) < 250)
            or (i == son_idx and any(iz in filtre.kucult(p) for iz in _CAGRI_IZLERI))
            or not filtre.kapakla_tekrar_mi(p, kapak_kokleri)
        ]
        if ozgun:
            paragraflar = ozgun
    govde = "\n\n".join(paragraflar)
    kategori_ust = (kategori_kodu or "").upper()
    govde_kucuk = filtre.kucult(govde)
    son_kisim = filtre.kucult(paragraflar[-1] if paragraflar else "")
    cagri_mevcut = any(iz in son_kisim for iz in _CAGRI_IZLERI)
    cagri = paragraflar[-1] if cagri_mevcut else _kapanis_cagrisi(govde_kucuk, kategori_ust)

    soru_ek = ""
    if etkilesim_sorusu:
        aday_soru = _unlemleri_kaldir(filtre.markdown_temizle(str(etkilesim_sorusu))).strip()
        baglam_tam = f"{manset or ''} {kapak_metni} {govde}".strip()
        zaten_sorulu = any(p.endswith("?") for p in paragraflar[:3]) or any(p.endswith("?") for p in paragraflar[-2:])
        if (
            aday_soru
            and aday_soru not in govde
            and not zaten_sorulu
            and etkilesim_sorusu_gecerli_mi(aday_soru, baglam_metni=baglam_tam, kategori_kodu=kategori_kodu)
        ):
            soru_ek = aday_soru

    # Soruyu "Daha fazlası" altında kaybolmasın diye ilk paragrafın hemen altına yerleştir;
    # IG/FB'de ilk paragraf uzunsa (>110 kr) ve kısa manşet varsa `manşet + soru`yu öne al.
    platform_key = platform.lower()
    if soru_ek and platform_key in ("instagram", "facebook") and paragraflar and len(paragraflar[0]) > 110 and manset:
        manset_temiz = _unlemleri_kaldir(filtre.markdown_temizle(manset)).strip()
        if manset_temiz and len(manset_temiz) <= 95 and filtre.kucult(manset_temiz) not in filtre.kucult(paragraflar[0]):
            paragraflar = [manset_temiz] + paragraflar
    if cagri_mevcut:
        if soru_ek:
            govde = "\n\n".join([paragraflar[0], soru_ek] + paragraflar[1:]) if paragraflar else f"{soru_ek}\n\n{cagri}"
    elif soru_ek:
        govde = "\n\n".join([paragraflar[0], soru_ek] + paragraflar[1:] + [cagri]) if paragraflar else f"{soru_ek}\n\n{cagri}"
    else:
        govde = f"{govde}\n\n{cagri}"

    # 4. Etiketler: marka + bölge (config) + modelin özgül etiketleri + konu terimleri
    sabitler_ayar = config.ayar_al(f"sosyal.sabit_hashtagler.{platform_key}") or config.ayar_al("sosyal.sabit_hashtagler.instagram")
    sabit_liste = sabitler_ayar if (sabitler_ayar and isinstance(sabitler_ayar, list)) else ["#EDMYapıGayrimenkul", "#Silivri"]
    ozgul = [t for t in mevcut_etiketler if filtre.kucult(t) not in GENEL_ETIKETLER]
    konu = konu_etiketleri(f"{manset or ''} {govde}")
    tam_kucuk = filtre.kucult(f"{manset or ''} {govde}")
    yerel_var = any(y in tam_kucuk for y in ("silivri", "trakya", "çatalca", "tekirdağ", "edirne", "kırklareli", "selimpaşa", "gümüşyaka"))
    if platform_key == "threads":
        # Threads bir gönderide tek konu etiketini bağlar; o da konunun kendisi olsun
        tum_adaylar = konu + ozgul + sabit_liste
    elif not yerel_var and konu:
        # Ulusal haberlerde aranan konu etiketleri öne geçer; #Silivri sonda yer alır
        marka = [sabit_liste[0]] if sabit_liste else ["#EDMYapıGayrimenkul"]
        bolge_ve_kalan = sabit_liste[1:]
        tum_adaylar = marka + konu + ozgul + bolge_ve_kalan
    else:
        tum_adaylar = sabit_liste[:2] + ozgul + konu + sabit_liste[2:]

    gorulen = set()
    nihai_etiketler: List[str] = []
    for tag in tum_adaylar:
        t = tag.strip()
        if not t.startswith("#"):
            t = f"#{t}"
        k = filtre.kucult(t)
        if k not in gorulen and len(t) > 2:
            gorulen.add(k)
            nihai_etiketler.append(t)

    # 5. Platform uyarlaması
    if platform_key == "tiktok":
        from . import tiktok
        kanca_baslik = satirlar[0] if satirlar else (manset or govde)
        return tiktok.baslik_kur(kanca_baslik, nihai_etiketler)

    if platform_key == "linkedin":
        b2b_sabitler = ["#EDMYapıGayrimenkul", "#GayrimenkulYatırımı", "#İmarMevzuatı", "#Silivri"]
        li_etiketler = [t for t in (b2b_sabitler + nihai_etiketler) if t.strip()]
        gorulen_li = set()
        temiz_li_etiketler = []
        for t in li_etiketler:
            k = filtre.kucult(t)
            if k not in gorulen_li:
                gorulen_li.add(k)
                temiz_li_etiketler.append(t)
        tag_str = " ".join(temiz_li_etiketler[:5])
        ek = f"\n\n{iletisim}" if iletisim else ""
        return f"{govde}{ek}\n\n{tag_str}".strip()

    if platform_key == "threads":
        azami = 480
        tag_str = " ".join(nihai_etiketler[:3])
        # Threads'te site adresi tıklanabilir; telefon yer kaplıyor, yalnız adres
        ek = f"\n\n{web_kisa}" if web_kisa else ""
        sorusuz_govde = govde.replace(f"\n\n{soru_ek}\n\n", "\n\n") if soru_ek else govde
        denemeler = (
            (govde, nihai_etiketler[:3], ek),
            (govde, nihai_etiketler[:2], ek),
            (sorusuz_govde, nihai_etiketler[:3], ek),
            (sorusuz_govde, nihai_etiketler[:2], ek),
            (sorusuz_govde, nihai_etiketler[:2], ""),
        )
        for metin_aday, etiketler, ek_satir in denemeler:
            tag_str = " ".join(etiketler)
            aday = f"{metin_aday}{ek_satir}\n\n{tag_str}".strip()
            if len(aday) <= azami:
                return aday
        # Metin çok uzunsa: kapanış çağrısını ve etiketleri koruyarak gövdeyi kısalt
        ana_metin = sorusuz_govde.rsplit(cagri, 1)[0].strip() if cagri and cagri in sorusuz_govde else sorusuz_govde
        kalan_yer = azami - len(cagri) - len(tag_str) - 10
        if kalan_yer > 40:
            kirpilmis = ana_metin[:kalan_yer]
            son_bosluk = kirpilmis.rfind(" ")
            if son_bosluk > 30:
                kirpilmis = kirpilmis[:son_bosluk]
            return f"{kirpilmis.strip()}…\n\n{cagri}\n\n{tag_str}".strip()
        return f"{sorusuz_govde[:azami - 3].strip()}…"

    if platform_key == "youtube":
        clean_tags = [t for t in nihai_etiketler if t.lower() != "#shorts"]
        tag_str = " ".join(["#Shorts"] + clean_tags[:4])
        ek = f"\n\n{iletisim}" if iletisim else ""
        return f"{govde}{ek}\n\n{tag_str}".strip()

    secilen_etiketler = nihai_etiketler[:5]
    tag_str = " ".join(secilen_etiketler)
    ek = f"\n\n{iletisim}" if iletisim else ""
    return f"{govde}{ek}\n\n{tag_str}".strip()


def _captionlari_zenginlestir(veri: Dict[str, Any]) -> Dict[str, Any]:
    """Sözlükteki caption alanlarını hook, güvenli etkileşim sorusu ve hashtag ile zenginleştirir."""
    if not isinstance(veri, dict):
        return veri
    kat = veri.get("kategori_kodu")
    man = manset_birlestir(veri)
    fmt = str(veri.get("format_turu") or veri.get("format") or "").lower()
    soru = None if fmt in ("sozluk", "sozluk_uret") else veri.get("etkilesim_sorusu")
    if "kapak_maddeler" in veri:
        veri["kapak_maddeler"] = filtre.kapak_maddeler_coz(veri.get("kapak_maddeler"))
    km_kw = {"kapak_maddeler": veri["kapak_maddeler"]} if veri.get("kapak_maddeler") else {}

    if veri.get("caption_instagram"):
        veri["caption_instagram"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="instagram", manset=man, etkilesim_sorusu=soru, **km_kw
        )

    if veri.get("caption_facebook"):
        veri["caption_facebook"] = caption_zenginlestir(
            veri["caption_facebook"], kategori_kodu=kat, platform="facebook", manset=man, etkilesim_sorusu=soru, **km_kw
        )
    elif veri.get("caption_instagram"):
        veri["caption_facebook"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="facebook", manset=man, etkilesim_sorusu=soru, **km_kw
        )

    if veri.get("caption_threads"):
        veri["caption_threads"] = caption_zenginlestir(
            veri["caption_threads"], kategori_kodu=kat, platform="threads", manset=man, etkilesim_sorusu=soru
        )
    elif veri.get("caption_instagram"):
        veri["caption_threads"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="threads", manset=man, etkilesim_sorusu=soru
        )

    if veri.get("caption_youtube"):
        veri["caption_youtube"] = caption_zenginlestir(
            veri["caption_youtube"], kategori_kodu=kat, platform="youtube", manset=man, etkilesim_sorusu=soru
        )
    elif veri.get("caption_instagram"):
        veri["caption_youtube"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="youtube", manset=man, etkilesim_sorusu=soru
        )

    if veri.get("caption_tiktok"):
        veri["caption_tiktok"] = caption_zenginlestir(
            veri["caption_tiktok"], kategori_kodu=kat, platform="tiktok", manset=man
        )
    elif veri.get("caption_instagram"):
        veri["caption_tiktok"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="tiktok", manset=man
        )

    if veri.get("caption_linkedin"):
        veri["caption_linkedin"] = caption_zenginlestir(
            veri["caption_linkedin"], kategori_kodu=kat, platform="linkedin", manset=man, etkilesim_sorusu=soru
        )
    elif veri.get("caption_instagram"):
        veri["caption_linkedin"] = caption_zenginlestir(
            veri["caption_instagram"], kategori_kodu=kat, platform="linkedin", manset=man, etkilesim_sorusu=soru
        )
    return veri


# ---------------------------------------------------------------------------
# Üretim
# ---------------------------------------------------------------------------

def _uret(girdi: str, bicim: str, sicaklik: float = 0.7) -> Optional[Dict[str, Any]]:
    """Tek üretim turu + gerekirse tek onarım turu.

    Onarım turu, kırpılmayı üretim anında çözmek için var: metni kesmek yerine
    modele "şu alanlar taştı, aynı bilgiyi daha kısa yaz" deniyor. Kesme yapılırsa
    cümle ortasında biten kart sorunu geri gelir.
    """
    sema = SEMALAR.get(bicim, _SEMA_B1)
    kurallar = HABER_KURALLARI if bicim == "B5" else ORTAK_KURALLAR
    sistem = f"{kurallar}\n\n{sema}\n\nÇıktıyı YALNIZCA geçerli JSON olarak ver."

    ham = _gemini_cagri(girdi, sistem, sicaklik)
    ayrisik = _json_coz(ham) if ham else None
    if ayrisik is None:
        # Kurtarılamadıysa bir kez daha dene: sıcaklığı düşürmek çıktıyı
        # şemaya daha sadık ve daha kısa tutuyor, kesilme ihtimali azalıyor
        log.info("JSON kurtarılamadı, düşük sıcaklıkla yeniden deneniyor")
        ham = _gemini_cagri(girdi, sistem, sicaklik=0.3)
        ayrisik = _json_coz(ham) if ham else None
    if ayrisik is None:
        return None
    kalin = haber_alanlari.KALIN_ALANLAR if bicim == "B5" else ()
    veri = _temizle(ayrisik, kalin)
    _captionlari_zenginlestir(veri)

    ihlaller = butce_ihlalleri(veri)
    if not ihlaller:
        return veri

    log.info("Bütçe aşıldı, onarım turu: %s", "; ".join(ihlaller))
    onarim = (
        girdi
        + "\n\nÖNCEKİ DENEMEN ŞU ALANLARDA KARAKTER SINIRINI AŞTI:\n"
        + "\n".join(f"- {i}" for i in ihlaller)
        + "\n\nAynı bilgiyi koruyarak bu alanları sınırın ALTINA indir. "
        "Cümleyi yarıda kesme, yeniden yaz. Diğer alanları aynen bırak.\n\n"
        "Önceki çıktın:\n" + json.dumps(veri, ensure_ascii=False)
    )
    ham2 = _gemini_cagri(onarim, sistem, sicaklik=0.4)
    ayrisik2 = _json_coz(ham2) if ham2 else None
    if ayrisik2 is None:
        log.warning("Onarım turu başarısız, taşan metinle devam ediliyor")
        return veri
    veri2 = _temizle(ayrisik2, kalin)
    _captionlari_zenginlestir(veri2)

    kalan = butce_ihlalleri(veri2)
    if kalan:
        log.warning("Onarım sonrası hâlâ taşan alan var: %s", "; ".join(kalan))
    return veri2


def _kritik_duzelt(veri: Dict[str, Any], girdi: str, bicim: str,
                   tamamla: Any, haber_kaynagi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Kritik denetim bulgusu varsa modele bulguları gösterip BİR kez daha yazdırır.

    Son söz yayın kapısında (telegram_bot.haber_onayina_sun): bu tur yalnızca
    düzeltilebilir hatayı yayından önce düzeltme şansı. Model çoğu zaman eski
    hukuku yazıyor; güncel madde metni brief'te zaten var, bulguyla birlikte
    gösterilince düzeltiyor.
    """
    from . import dogrula

    def olcut(v: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        # Haberde ölçüt kaynak metindir; yayın kapısı da öyle denetliyor. Bu tur
        # yalnız brief'e bakarsa kapıda duracak içeriği düzeltme şansı kaçar.
        return dogrula._birlesik_brief(v, haber_kaynagi) if haber_kaynagi else v.get("_brief")

    kritikler = [u for u in dogrula.denetle(veri, olcut(veri)) if u.startswith("⛔")]
    if not kritikler:
        return veri
    log.warning("Kritik denetim bulgusu, düzeltme turu: %s", "; ".join(kritikler))
    onarim = (
        girdi
        + "\n\nÖNCEKİ DENEMEN YAYIN DENETİMİNDEN KALDI:\n"
        + "\n".join(f"- {u}" for u in kritikler)
        + "\n\nBu içeriği aynı şemayla BAŞTAN yaz. Brief'teki güncel madde metninde "
        "(haberde: kaynak haber metninde) geçmeyen sayı, süre, oran, çoğunluk, yer adı, "
        "madde numarası ya da karar numarası YAZMA. "
        "Emin olmadığın bilgiyi çıkar; yerine koşulu anlat."
    )
    yeni = _uret(onarim, bicim, sicaklik=0.4)
    if not yeni:
        return veri
    tamamla(yeni)
    kalan = [u for u in dogrula.denetle(yeni, olcut(yeni)) if u.startswith("⛔")]
    if kalan:
        log.warning("Düzeltme turundan sonra hâlâ kritik bulgu var: %s", "; ".join(kalan))
    return yeni


# Sözlük tek karedir (terim, tanım, maddeler). Model yine de B1'in tüm şemasını dolduruyor; bu bloklar
# hiçbir kanala gitmiyor (tek görselli yayında Threads zinciri, video ve LinkedIn bunları kullanmıyor)
# ama denetimi yanıltıyordu: 2026-10-07 denemesinde kullanılmayan "slayt_4_cta"daki "Silivri'de" 12
# sözlüğün 5'inde "yerel bağ uydurulmuş" uyarısı, kullanılmayan bir adımdaki "1 gün" ise yanlış ⛔ verdi;
# hakem de kullanılmayan bloklardaki iddialara takıldı. Yayınlanmayan metin denetlenmez, silinir.
_SOZLUK_GOSTERILMEYEN = ("slayt_2_detay", "slayt_3_cozum", "slayt_4_cta", "soru")


def _ilk_cumle(metin: Any, azami: int = 180) -> str:
    metin = " ".join(str(metin or "").split())
    m = re.match(r"(.+?[.!?])(?:\s|$)", metin)
    ilk = m.group(1) if m else metin
    if len(ilk) <= azami:
        return ilk
    return ilk[:azami].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def sozluk_sadelestir(veri: Dict[str, Any], konu: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Sözlük kaydını gösterilen ve yayınlanan alanlara indirir.

    - Kullanılmayan B1 blokları silinir.
    - Başlık (YouTube/TikTok/Telegram `manset`) modelin serbest yazdığı cümle yerine "TERİM nedir?" olur:
      kartta görünen terimle birebir tutar, doğrulanmamış iddia taşımaz.
    - `spot` tanımın ilk cümlesidir; `yasal_dayanak` konunun DOĞRULANMIŞ atfıdır (modelin yazdığı değil).
    Captionlar (model yazar) olduğu gibi kalır; onları kapı ve hakem denetler.
    """
    if not isinstance(veri, dict):
        return veri
    for alan in _SOZLUK_GOSTERILMEYEN:
        veri.pop(alan, None)
    terim = " ".join(str(veri.get("terim") or "").split())
    if terim:
        veri["manset_parca_1"] = ""
        veri["manset_vurgu"] = terim
        veri["manset_parca_2"] = "nedir?"
    if veri.get("tanim_metni"):
        veri["spot"] = _ilk_cumle(veri["tanim_metni"])
    if isinstance(konu, dict) and konu.get("mevzuat"):
        veri["yasal_dayanak"] = konu["mevzuat"]
    return veri


def konudan_uret(konu: Dict[str, Any], format_turu: Optional[str] = None,
                 ek_talimat: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Konu bankası kaydından slayt içeriği üretir. Faz 1'in ana giriş noktası."""
    from . import konu_bankasi

    if konu.get("veri_blogu") and not konu.get("_veri_blogu"):
        # Piyasa verisine bağlı konu her yoldan (koda göre seçim, yeniden üretim…) gelebilir: blok burada,
        # üretimden hemen önce çözülür. Veri yoksa/bayatsa üretilmez; rakamsız ya da uydurma rakamlı içerik çıkmaz.
        from . import piyasa_verisi
        blok = piyasa_verisi.blok(konu["veri_blogu"])
        if not blok:
            log.warning("Konu %s için piyasa verisi yok ya da bayat; üretilmedi.", konu.get("kod"))
            return None
        konu = {**konu, "_veri_blogu": blok}

    ham_kaynak_uzun = len(str(konu.get("_makale") or konu.get("_dayanak") or konu.get("orijinal_ozet") or "").strip())
    zengin_makale_eklendi: Optional[str] = None
    if format_turu in ("dailybrief", "haber", "haber_dailybrief"):
        bicim = "B5"
        baslik_k = str(konu.get("baslik") or "").strip()
        ana_makale = str(konu.get("_makale") or "").strip()
        if baslik_k and (ana_makale or konu.get("_haber_id") is not None):
            zengin = _makaleye_teyit_ekle(
                baslik=baslik_k,
                ozet=str(konu.get("_ozet") or konu.get("ozet") or ""),
                makale=ana_makale,
                kaynak=str(konu.get("kaynak") or ""),
                haber_id=konu.get("_haber_id"),
            )
            if zengin and zengin != ana_makale:
                konu = {**konu, "_makale": zengin}
                if "[ÇOKLU AJANS" in zengin or "[GÜNCEL BASIN TEYİT" in zengin:
                    zengin_makale_eklendi = zengin
    else:
        bicim = konu.get("bicim", "B1")
    girdi = (
        f"BUGÜNÜN TARİHİ (TSİ): {_bugun_turkce()}\n\n"
        + konu_bankasi.brief_metni(konu)
        + "\n\nBu brief'i yukarıdaki biçim şemasına göre işle. "
        "AÇI alanındaki bakış açısı içeriğin merkezi olsun."
    )
    if ek_talimat:
        girdi += f"\n\nEK EDİTORYAL TALİMAT: {ek_talimat}"
    if format_turu in ("nedir_dogrusu", "dogrusu"):
        girdi += (
            "\n\nÖNEMLİ FORMAT TALEBİ: Bu içeriği 'NEDİR DOĞRUSU? (DOĞRU BİLİNEN YANLIŞLAR)' formatında üret. "
            "JSON nesnesinde 'format_turu': 'nedir_dogrusu', "
            "'yanlis_metin': (Vatandaşın veya kiracının/yatırımcının inandığı yaygın yanlış / şehir efsanesi - tek ve vurucu cümle, en fazla %(yanlis)d karakter), "
            "'dogru_metin': (Kanunen ve hukuken işin esası ve yasal dayanak maddesi - 2-3 cümle, en fazla %(dogru)d karakter. "
            "Yargıtay kararı numarası veya tarihi YAZMA: brief'te içtihat yok, uydurulmuş karar "
            "numarası gerçek bir ofisin hesabında ağır sorumluluktur), "
            "'altin_kural': (EDM kuralı: tek cümlelik somut tavsiye, en fazla %(altin_kural)d karakter) alanlarını MUTLAKA doldur. "
            "Bu format çok slaytlıdır: 'slayt_3_cozum.maddeler' içine 2-4 somut adım yaz; her adım ayrı slayt olur."
        ) % BUTCE
    elif format_turu in ("sozluk", "sozluk_uret"):
        girdi += (
            "\n\nÖNEMLİ FORMAT TALEBİ: Bu içeriği 'EDM GAYRİMENKUL SÖZLÜĞÜ' formatında üret. "
            "JSON nesnesinde 'format_turu': 'sozluk', "
            "'terim': (SADECE 1-3 KELİMELİK TEKNİK EMLAK/İMAR/TAPU TERİMİ - Örn: 'İMAR ÇAPI', 'GABARİ', 'TAKS / KAKS', 'İFRAZ VE TEVHİD', 'TAPUDA ŞERH', 'İNTİFA HAKKI'. KESİNLİKLE vaka, haber başlığı, olay veya şehir ismi içeren cümle YAZMA; burası bir sözlüktür!), "
            "'tanim_metni': (Terimin gayrimenkul ve tapu pratiğinde ne anlama geldiğini ve taraflara etkisini 2-3 cümleyle açıklayan metin, en fazla %(tanim)d karakter), "
            "'puf_maddeleri': [(Bilinmesi gereken 2-3 somut kural; her biri tek cümle, en fazla %(puf_madde)d karakter)] alanlarını MUTLAKA doldur. "
            "Sözlük tek karedir; başka bir slayt veya alan ekleme."
        ) % BUTCE
    elif format_turu in ("vaka", "emsal_karar"):
        girdi += (
            "\n\nÖNEMLİ FORMAT TALEBİ: Bu içeriği 'ÖRNEK OLAY' formatında üret. "
            "JSON nesnesinde 'format_turu': 'vaka', 'vaka_kodu': (konunun 2-3 kelimelik kısa etiketi, örn: 'HİSSELİ TAPU' veya 'KİRA TAHLİYESİ'; 'ÖRNEK OLAY' yazma), "
            "'yargitay_kaynak': (Yalnızca brief'teki mevzuat maddesi; Yargıtay esas/karar numarası UYDURMA), "
            "'manset': (Çarpıcı başlık, cümle düzeninde, en fazla %(vaka_manset)d karakter), "
            "'olay_detay': (Tipik bir olay örneği — gerçek bir dava gibi sunma; en fazla %(olay)d karakter), "
            "'yargitay_hukmu': (Güncel kanun metnine göre sonuç; belirli bir mahkeme kararına atıf yapma; en fazla %(hukum)d karakter), "
            "'cikarilacak_ders': (Okuyanın çıkarması gereken ders, en fazla %(ders)d karakter) alanlarını MUTLAKA doldur. "
            "Bu format çok slaytlıdır: 'slayt_3_cozum.maddeler' içine 2-4 somut adım yaz."
        ) % BUTCE
    elif format_turu in ("net_cevap", "soru", "kim_hakli"):
        girdi += (
            "\n\nÖNEMLİ FORMAT TALEBİ: Bu içeriği 'NET CEVAP' formatında üret. "
            "JSON nesnesinde 'format_turu': 'net_cevap', 'soru': (okuyanın kafasındaki soru, en fazla %(kart_baslik)d karakter), "
            "'net_cevap': (kapakta EN BÜYÜK yazı olacak cevap: 'Hayır.', 'Evet, ama …' gibi başlayan, cümle "
            "düzeninde TEK kısa cümle, en fazla %(net_cevap)d karakter; 'CEVAP:' yazma), "
            "'aciklama': (gerekçe, 1-2 cümle, güncel madde metnine dayalı, en fazla %(net_gerekce)d karakter), "
            "'tavsiye_metin': (resmi adım, en fazla %(tavsiye)d karakter) alanlarını "
            "MUTLAKA doldur. Bu format çok slaytlıdır: 'slayt_3_cozum.maddeler' içine 2-4 somut adım yaz."
        ) % BUTCE
    elif format_turu in ("dailybrief", "haber", "haber_dailybrief"):
        # Şema ve kurallar sistem metninde (HABER_KURALLARI + _SEMA_B5). Burada
        # eskiden dört sabit açı dayatılıyordu; bkz. HABER_KURALLARI üstündeki not.
        girdi += (
            "\n\nBu bir HABER. Yalnızca KAYNAK HABERİN TAM METNİndeki bilgiyle B5 şemasını doldur. "
            "Kaynakta olmayan açı için paragraf açma; kanca, vurgu, alıntı ve sana_etkisi için somut "
            "dayanak yoksa boş bırak."
        )
        kaynak_uzun = len(str(konu.get("_makale") or konu.get("_dayanak") or konu.get("orijinal_ozet") or "").strip())
        if ham_kaynak_uzun < 400:
            # Instabot `AZ_BILGI_UYARISI`: ince kaynakta model boşluğu genel cümlelerle dolduruyor (#171)
            girdi += (
                "\n\n⚠️ KAYNAK ÇOK KISA (yalnızca birkaç cümle). detay_yazisi EN FAZLA 2 kısa paragraf "
                "olsun ve yalnızca bu cümlelerdeki bilgiyi tekrar etsin; neden_onemli, sana_etkisi, "
                "vurgu_sayi, alinti alanlarını \"\" bırak. Genel geçer cümleyle doldurma: kısa ve net "
                "olsun, uydurmaktansa eksik yazmak iyidir."
            )

    def tamamla(v: Dict[str, Any]) -> None:
        v.setdefault("bicim", bicim)
        if format_turu:
            v["format_turu"] = format_turu
        v["konu_kodu"] = konu["kod"]
        if format_turu in ("sozluk", "sozluk_uret"):
            sozluk_sadelestir(v, konu)
        if bicim == "B5":
            # Kaynakta dayanağı olmayan alıntı, vurgu rakamı, boş övgü ve boş kanca atılır
            from . import dogrula
            dogrula.haber_alanlarini_sadelestir(v, konu.get("_makale") or konu.get("_dayanak") or "")
        # Brief'i sakla: dogrula.py metindeki mevzuat ve yerel bağ iddialarını
        # bununla karşılaştırıyor.
        v["_brief"] = {
            "mevzuat": konu.get("mevzuat"),
            "yerel": konu.get("yerel"),
            "veri_kaynagi": konu.get("veri_kaynagi"),
        }
        if konu.get("_veri_blogu"):
            # Ölçüt veri bloğunun kendisi: her birimli rakam, süre ve kaynak atfı ona karşı denetlenir
            from . import piyasa_verisi
            v["_brief"] = piyasa_verisi.brief_olustur(konu["_veri_blogu"])
        # Güncel madde metni DB'ye yazılmaz (git'e gidiyor, şişer); dogrula.py
        # denetim anında "mevzuat" atfından önbellekli olarak çeker.

    haber_kaynagi = None
    if konu.get("_makale"):
        haber_kaynagi = {"orijinal_baslik": konu.get("baslik"), "makale_metni": konu["_makale"],
                         "kaynak": konu.get("kaynak") or "haber"}
    veri = _uret(girdi, bicim)
    if veri:
        tamamla(veri)
        veri = _kritik_duzelt(veri, girdi, bicim, tamamla, haber_kaynagi)
    return veri


def otorite_icerigi_uret(
    konu_veya_haber: Any,
    kategori_kodu: Optional[str] = None,
    bicim: str = "B1",
    ek_talimat: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Serbest konu veya RSS haber kaydından içerik üretir.

    Konu bankası tercih edilir; bu fonksiyon elle tetiklenen konular ve
    B5 haber yorumu için kalıyor.
    """
    if isinstance(konu_veya_haber, dict):
        kaynak = konu_veya_haber.get("kaynak", "EDM")
        baslik = konu_veya_haber.get("orijinal_baslik") or konu_veya_haber.get("baslik", "")
        from . import fetch_article
        ham_govde = (
            fetch_article.kuyrugu_kes(konu_veya_haber.get("makale_metni"))
            or konu_veya_haber.get("orijinal_ozet")
            or konu_veya_haber.get("ozet", "")
        )
        ozet_zengin = _makaleye_teyit_ekle(
            baslik=baslik,
            ozet=str(konu_veya_haber.get("orijinal_ozet") or konu_veya_haber.get("ozet") or ""),
            makale=ham_govde,
            kaynak=kaynak,
            haber_id=konu_veya_haber.get("id"),
        )
        ozet = ozet_zengin or ham_govde
        girdi = (
            f"BUGÜNÜN TARİHİ (TSİ): {_bugun_turkce()}\n"
            f"KAYNAK: {kaynak}\nKAYNAK BAŞLIĞI: {baslik}\n"
            f"KAYNAK HABERİN TAM METNİ:\n{ozet}\n"
        )
        if len((ham_govde or "").strip()) < 200:
            girdi += (
                "\n⚠️ DİKKAT: Kaynakta bu haber hakkında çok az bilgi var. "
                "Bilgiyi genişletme, olmayan detay/olay/sebep UYDURMA, yalnızca verilen "
                "somut olguları yaz. Bilgi yetersizse genel geçer cümlelerle doldurma, "
                "kısa ve net bırak.\n"
            )
        bicim = "B5"
    else:
        girdi = f"BUGÜNÜN TARİHİ (TSİ): {_bugun_turkce()}\nİŞLENECEK KONU: {konu_veya_haber}\n"

    if kategori_kodu:
        girdi += f"HEDEF KATEGORİ: {kategori_kodu}\n"
    if ek_talimat:
        girdi += f"\nEK EDİTORYAL TALİMAT: {ek_talimat}\n"
    if bicim == "B5":
        # Haberde ölçüt kaynak metindir; kaynakta geçen kanun atfı yazılabilir.
        girdi += ("\nMEVZUAT: Kanun ya da madde atfını YALNIZCA kaynak metinde geçiyorsa, aynen yaz.\n"
                  "Bu içeriği yukarıdaki biçim şemasına göre işle.")
    else:
        girdi += (
            "\nDOĞRULANMIŞ MEVZUAT: yok. Kanun maddesi numarası YAZMA.\n"
            "Bu içeriği yukarıdaki biçim şemasına göre işle."
        )

    veri = _uret(girdi, bicim)
    if not veri:
        return None
    veri.setdefault("bicim", bicim)
    if bicim == "B5" and isinstance(konu_veya_haber, dict):
        from . import dogrula
        dogrula.haber_alanlarini_sadelestir(veri, ozet)

    if isinstance(konu_veya_haber, dict) and konu_veya_haber.get("id"):
        guncelle_kw = dict(
            kategori=veri.get("kategori_kodu"),
            manset=manset_birlestir(veri),
            detay_metni=json.dumps(veri, ensure_ascii=False),
            ig_caption=veri.get("caption_instagram"),
            threads_metin=veri.get("caption_threads"),
            onem_puani=veri.get("onem_puani", 8),
        )
        if bicim == "B5" and ozet and ozet != (konu_veya_haber.get("makale_metni") or ""):
            if "[ÇOKLU AJANS" in ozet or "[GÜNCEL BASIN TEYİT" in ozet:
                guncelle_kw["makale_metni"] = ozet
        db.haber_guncelle(konu_veya_haber["id"], **guncelle_kw)
    return veri


_TR_AYLAR = (
    "", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)


def _bugun_turkce() -> str:
    """Türkiye yerel saatiyle (UTC+3) bugünün tarihini 'DD Ay YYYY' döndürür."""
    now_tr = datetime.now(timezone.utc) + timedelta(hours=3)
    return f"{now_tr.day} {_TR_AYLAR[now_tr.month]} {now_tr.year}"


def _baslik_disi_anahtarlar(ozet: str, govde: str, baslik: str) -> List[str]:
    """Başlıkta geçmeyen ancak giriş cümlesinde/özette sık geçen en ayırt edici 1-2 özel adı çıkarır."""
    baslik_k = filtre.kucult(baslik or "")
    kaynak_metin = f"{ozet or ''} {(govde or '')[:450]}"
    sayac: Dict[str, int] = {}
    ilk_gorunum: Dict[str, str] = {}
    durak = {
        "türkiye", "türk", "aralık", "kasım", "ekim", "eylül", "ocak", "şubat",
        "mart", "nisan", "mayıs", "haziran", "temmuz", "ağustos", "pazartesi",
        "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar",
    }
    for m in re.finditer(r"(?<![.!?:]\s)\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]{3,})\b", kaynak_metin):
        kelime = m.group(1)
        kl = filtre.kucult(kelime)
        if kl in durak or kl in baslik_k:
            continue
        sayac[kl] = sayac.get(kl, 0) + 1
        ilk_gorunum.setdefault(kl, kelime)
    sirali = sorted(sayac.items(), key=lambda x: -x[1])
    return [ilk_gorunum[kl] for kl, _ in sirali[:2]]


def _coklu_kaynak_teyidi_topla(
    baslik: str,
    ozet: str = "",
    ana_govde: str = "",
    kendi_kaynak: str = "",
    haber_id: Any = None,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Veritabanındaki kardeş kaynakları ve gerekirse Google News TR RSS teyit
    başlıklarını toplar. Test modunda ağa çıkmaz (haber_id varsa yalnız DB'ye bakar).
    """
    teyit_parcalari: List[str] = []
    farkli_kaynak_sayisi = 0

    if haber_id is not None:
        try:
            from . import fetch_article
            from .cizim import kardes

            haber_sozluk = {
                "id": haber_id,
                "orijinal_baslik": baslik,
                "orijinal_ozet": ozet,
                "kaynak": kendi_kaynak,
            }
            kardesler = kardes.kardes_kayitlar(None, haber_sozluk, azami=4, ozet_dahil=True)
            kazinan = 0
            gorulen_kaynak = {kendi_kaynak} if kendi_kaynak else set()
            for k in kardesler:
                k_ad = (k.get("kaynak") or "").strip()
                k_agirlik = int(k.get("agirlik") or 7)
                k_link = (k.get("link") or "").strip()
                k_metin = (k.get("makale_metni") or "").strip()
                if not k_metin and k_link and not config.test_modu() and kazinan < 2:
                    try:
                        kazinan += 1
                        scraped = fetch_article.makale_metni_cek(k_link, baslik, zaman_asimi=12)
                        if scraped and len(scraped) > 100:
                            k_metin = scraped
                    except Exception:
                        pass
                if not k_metin:
                    k_metin = f"{k.get('orijinal_baslik') or ''}. {k.get('orijinal_ozet') or ''}".strip(". ")
                if not k_metin or len(k_metin) < 35:
                    continue
                teyit_parcalari.append(f"--- KAYNAK: {k_ad or 'Ajans'} (ağırlık {k_agirlik}) ---\n{k_metin[:1600]}")
                if k_ad and k_ad not in gorulen_kaynak:
                    gorulen_kaynak.add(k_ad)
                    farkli_kaynak_sayisi += 1
                if len(teyit_parcalari) >= 3:
                    break
        except Exception as e:
            log.debug("kardeş teyit sorgusu hatası: %s", e)

    teyit_blok = (
        "[ÇOKLU AJANS / KARDEŞ KAYNAK TEYİDİ]:\n" + "\n\n".join(teyit_parcalari)
        if teyit_parcalari else None
    )

    basin_blok = None
    ihtiyac_web = (not ana_govde or len(ana_govde.strip()) < 650)
    if ihtiyac_web and baslik:
        try:
            from . import fetch_article
            ek_anahtarlar = _baslik_disi_anahtarlar(ozet, ana_govde, baslik)
            ek_baglam = fetch_article.basindan_teyit_basliklari(baslik, ek_anahtarlar=ek_anahtarlar)
            if ek_baglam:
                basin_blok = f"[GÜNCEL BASIN TEYİT BAŞLIKLARI]:\n{ek_baglam}"
        except Exception as e:
            log.debug("basın teyit hatası: %s", e)

    return teyit_blok, basin_blok


def _makaleye_teyit_ekle(
    baslik: str,
    ozet: str = "",
    makale: str = "",
    kaynak: str = "",
    haber_id: Any = None,
) -> str:
    """Mevcut gövdeye çoklu ajans/basın teyit bloklarını kesilmeden ekler."""
    ham = (makale or "").strip()
    if "[ÇOKLU AJANS" in ham or "[GÜNCEL BASIN TEYİT" in ham:
        return ham
    teyit_blok, basin_blok = _coklu_kaynak_teyidi_topla(
        baslik=baslik, ozet=ozet, ana_govde=ham, kendi_kaynak=kaynak, haber_id=haber_id,
    )
    ekler = [b for b in (teyit_blok, basin_blok) if b]
    if not ekler:
        return ham
    if ham:
        return f"{ham[:7500]}\n\n" + "\n\n".join(ekler)
    return "\n\n".join(ekler)


def _bankadaki_konu(haber: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kayıt konu bankasından üretildiyse o konuyu döner."""
    from . import konu_bankasi
    kod = None
    try:
        kod = (json.loads(haber.get("detay_metni") or "{}") or {}).get("konu_kodu")
    except (TypeError, ValueError):
        kod = None
    if not kod:
        m = re.search(r"//\s*(S\d-\d{3})", str(haber.get("kaynak") or ""))
        kod = m.group(1) if m else None
    if not kod:
        return None
    return next((k for k in konu_bankasi.havuzu_yukle() if k.get("kod") == kod), None)


def haber_metinleri_uret(haber: Dict[str, Any], ek_talimat: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Kaydın metnini yeniden üretir ("Yenile", "Özetle", "Detaylandır").

    Konu bankası içeriği KENDİ brief'iyle yeniden üretilir. Önceden her kayıt
    B5 haber yorumuna düşüyordu: brief ve güncel madde metni kayboluyor, model
    "DOĞRULANMIŞ MEVZUAT: yok" talimatıyla ve açısız yazıyordu.
    """
    konu = _bankadaki_konu(haber)
    if not konu:
        return otorite_icerigi_uret(haber, bicim="B5", ek_talimat=ek_talimat)
    try:
        onceki = json.loads(haber.get("detay_metni") or "{}") or {}
    except (TypeError, ValueError):
        onceki = {}
    veri = konudan_uret(konu, format_turu=onceki.get("format_turu"), ek_talimat=ek_talimat)
    if not veri:
        return None
    for k in ("foto_kaynak", "saf_editoryal", "foto_degistir", "kapanis_stili"):
        if k in onceki:
            veri[k] = onceki[k]
    if haber.get("id"):
        db.haber_guncelle(
            haber["id"],
            manset=manset_birlestir(veri),
            detay_metni=json.dumps(veri, ensure_ascii=False),
            ig_caption=veri.get("caption_instagram"),
            threads_metin=veri.get("caption_threads"),
        )
    return veri


def ilan_metinleri_uret(ilan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Portföy ilanından slayt metinleri ve caption üretir (Faz 2/3)."""
    prompt = (
        f"İLAN BAŞLIĞI: {ilan.get('baslik')}\n"
        f"İŞLEM: {ilan.get('islem')}\n"
        f"TİP: {ilan.get('tip')}\n"
        f"LOKASYON: {ilan.get('ilce')} / {ilan.get('mahalle')}\n"
        f"FİYAT: {ilan.get('fiyat')} {ilan.get('paraBirimi', 'TRY')}\n"
        f"M²: {ilan.get('m2')}\n"
        f"ODA: {ilan.get('oda')}\n"
        f"DANIŞMAN: {ilan.get('danisman')}\n"
    )
    ham = _gemini_cagri(prompt, SİSTEM_TALİMATI_ILAN, sicaklik=0.5)
    if not ham:
        return None
    try:
        sonuc = _temizle(json.loads(ham))
        baslik = ilan.get("baslik")
        if "ig_caption" in sonuc and sonuc["ig_caption"]:
            sonuc["ig_caption"] = caption_zenginlestir(sonuc["ig_caption"], kategori_kodu="ILAN", platform="instagram", manset=baslik)
        if "fb_caption" in sonuc and sonuc["fb_caption"]:
            sonuc["fb_caption"] = caption_zenginlestir(sonuc["fb_caption"], kategori_kodu="ILAN", platform="facebook", manset=baslik)
        if "threads_metin" in sonuc and sonuc["threads_metin"]:
            sonuc["threads_metin"] = caption_zenginlestir(sonuc["threads_metin"], kategori_kodu="ILAN", platform="threads", manset=baslik)
        return sonuc
    except Exception as e:
        log.error("İlan JSON ayrıştırma hatası: %s", e)
        return None


# ---------------------------------------------------------------------------
# Instabot Toplu Başlık & Popülerlik Puanlama (Önem + Paylaşım, 2026-12-05)
# ---------------------------------------------------------------------------

TOPLU_PUAN_SEMASI = {
    "type": "object",
    "properties": {
        "puanlar": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "no": {"type": "integer"},
                    "puan": {"type": "integer"},
                    "paylasim": {"type": "integer"},
                },
                "required": ["no", "puan", "paylasim"],
            },
        },
    },
    "required": ["puanlar"],
}

TOPLU_PUAN_PROMPT = """Sen EDM Yapı & Gayrimenkul'ün (Türkiye gayrimenkul, emlak hukuku, konut finansmanı ve makro ekonomi masası) Kıdemli Yayın Yönetmenisin.
Aşağıda numaralı haber başlıkları var. Her birine 1-10 arası ÖNEM PUANI (puan) ve 1-10 arası PAYLAŞILABİLİRLİK PUANI (paylasim) ver.

⚠️ HER HABERİ KENDİ BAŞINA DEĞERLENDİR — listedeki diğerleriyle KIYASLAMA.

1) puan (1-10) — Gayrimenkul, kiracı/ev sahibi, tapu/imar, konut kredisi, TOKİ, kentsel dönüşüm ve kesinleşmiş PPK faiz/vergi kararlarının emlak takipçisi için önemi:
  9-10 — ÇOK NADİR (günde en fazla 1-2 haber hak eder) · YALNIZCA KESİNLEŞMİŞ / RESMİ / YÜRÜRLÜĞE GİRMİŞ büyük karar: Resmi Gazete'de yayımlanan tapu/kira/imar değişikliği · AÇIKLANMIŞ TCMB PPK politika faizi kararı (oran belli) · Yargıtay/AYM emsal kararı · Türkiye, İstanbul veya yerel düzeyde askıya çıkan/onaylanan somut imar veya TOKİ başvuru açılışı · RESMEN AÇIKLANMIŞ kesin emlak vergisi/tapu harcı/kira artışı kararı.
  7-8  — Yüksek somut gayrimenkul faydası: bankaların kesin konut kredisi faiz indirimi · askıya çıkan parsel/imar duyurusu · kesinleşen TOKİ/Emlak Konut projesi veya son başvuru günü yaklaşan resmi destek · TÜİK konut satış / inşaat maliyet istatistiği · piyasa gerçeğiyle uçurum yaratan kamu lojman kirası / kira tarifesi / arsa rayiç / aidat kıyasları (ör. "100 m² kamu lojman kirası 2.681 ₺" -> okuyucunun kendi kirasıyla kıyaslayıp yorum yağdırdığı haber -> 8-9!) · şaşırtıcı gayrimenkul/yapı olayı (hatalı yıkım, bina çökmesi, tapu dolandırıcılığı, icra/haciz şoku, çarpıcı emlak cezası -> 7-8).
  5-6  — HENÜZ KARAR YOKSA 6'YI GEÇME: toplantı/görüşme başlangıcı ("görüşmeler yarın başlıyor", "ilk toplantı"), uzman/ekonomist tahmini, anket/beklenti/senaryo ("5 senaryo", "gözler kararda"), rutin belediye meclis gündemi veya bakım/yıkım/yapım ihale ilanı!
  1-4  — DOĞRUDAN GAYRİMENKULLE ALAKASIZ GENEL MAKRO/SEKTÖR HABERLERİ (cari denge, Fitch/Moody's büyüme tahmini, yabancı menkul kıymet/tahvil satışı, TCMB TL payı/zorunlu karşılık, mevduat reel getiri, pert araç/kasko/trafik sigortası, Rekabet Kurumu cezası, dış ticaret, genel bütçe sunumu) ile rutin demeç/özel proje reklamına DAİMA 1-4 VER!

2) paylasim (1-10) — "CÜZDAN & HAK KAYBI ŞOKU: Okuyan bunu KAYDEDER ya da bir yakınına DM'den GÖNDERİR mi?"
  9-10 — Kesinleşmiş kira, tahliye, tapu, 2B, TOKİ, Yarısı Bizden, konut kredisi, imar veya emlak vergisi kararı; son başvuru tarihli destek; piyasa gerçeğiyle uçurum yaratan kamu lojman kirası / tarife kıyası.
  7-8  — TÜİK/TCMB konut satış ve fiyat verisi, EİDS/aidat/kat mülkiyeti kuralı, geniş kitleye dokunan mülkiyet/Yargıtay emsal kararı; hatalı yıkım, bina çökmesi, tapu dolandırıcılığı veya icra/haciz şoku gibi yüksek yorum çeken gayrimenkul olayı.
  4-6  — Tek uzak ilçe istatistiği, OSB elektrik tarifesi, mutabakat zaptı, rutin belediye gündemi veya ihale duyurusu.
  1-3  — Gayrimenkul dışı genel ekonomi/kredi kartı/ticari taksi/evlilik kredisi/makine yatırımı/genel çevre cezası, demeç veya özel proje reklamı (ÖZEL FİRMA SATIŞ/KAMPANYA REKLAMINA DAİMA 1 VER!).

HABERLER
{liste}
"""

TOPLU_POPULERLIK_PROMPT = """Aşağıda numaralı haber başlıkları var. Her birine 1-10 arası SOSYAL MEDYA ETKİLEŞİM & MERAK PUANI ver.

ÖLÇÜT: Gayrimenkul sahipleri, kiracılar, yatırımcılar ve bölge halkı görünce TIKLAYACAK, KAYDEDECEK veya ARKADAŞINA GÖNDERECEK mi?
  8-10 — Çok yüksek etkileşim: kira/tapu/kredi/TOKİ/imar kararı, vergi/asgari ücret/faiz adımı, somut başvuru veya kritik uyarı.
  6-7  — Güçlü ilgi: konut piyasası verisi, belediye altyapı projesi, önemli yargı kararı.
  1-5  — Rutin protokol, genel demeç veya dar kapsamlı içerik.

HABERLER
{liste}
"""


def _toplu_gemini_puan_cagir(prompt: str, ayarlar: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    if config.test_modu():
        return None
    anahtarlar = _anahtarlari_al()
    if not anahtarlar:
        return None
    g = (ayarlar or config.AYARLAR).get("gemini", {}) or {}
    # Başlık/popülerlik puanlaması basit JSON sınıflandırmasıdır: önce hızlı/lite
    # zincirini dene ki kıt `gemini-3.8-flash` (20 RPD) kotası üretim ve görsele kalsın.
    modeller = [m for m in dict.fromkeys([*MODELLER_HIZLI, g.get("yedek_model"), g.get("model"), *MODELLER]) if m]
    zaman_asimi = int(g.get("zaman_asimi", 35) or 35)
    for anahtar_adi, anahtar in anahtarlar:
        for model in modeller:
            if (model, anahtar_adi) in _TUKENMIS:
                continue
            try:
                cevap = requests.post(
                    GEMINI_API_URL.format(model=model),
                    headers={"x-goog-api-key": anahtar},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "responseMimeType": "application/json",
                            "responseSchema": TOPLU_PUAN_SEMASI,
                            "temperature": 0.2,
                        },
                    },
                    timeout=zaman_asimi,
                )
            except requests.RequestException as e:
                log.warning("toplu puanlama ağ hatası (%s): %s", model, e)
                continue
            if cevap.status_code == 429:
                try:
                    if _gunluk_kota_hatasi(cevap.json()):
                        _TUKENMIS.add((model, anahtar_adi))
                except Exception:
                    pass
                continue
            if cevap.status_code in (400, 403):
                log.warning("toplu puanlama anahtar/yetki hatası HTTP %s (%s/%s)", cevap.status_code, anahtar_adi, model)
                break
            if cevap.status_code != 200:
                log.warning("toplu puanlama HTTP %s (%s)", cevap.status_code, model)
                continue
            try:
                ham = cevap.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(ham)
            except Exception as e:
                log.warning("toplu puanlama çözümlenemedi (%s): %s", model, e)
                continue
    return None


def _satir_okuma(h: Any, *adlar: str) -> str:
    keys = h.keys() if hasattr(h, "keys") else ()
    for ad in adlar:
        if ad in keys and h[ad]:
            return str(h[ad])
    return ""


_BEKLENTI_TAHMIN_DESEN = re.compile(
    r"(?:görüşme(?:si|leri)\s+(?:yarın\s+|bugün\s+)?başl[ıi]yor|maratonu\s+(?:yarın\s+)?başl[ıi]yor|"
    r"ilk\s+toplant[ıi]\s+(?:yarın|bugün|tarihi)|toplant[ıi]\s+saati\s+değişti|"
    r"(?:ücret|faiz)\s+tahmin(?:i|leri)|farkl[ıi]\s+(?:zam\s+)?senaryo(?:su|lar[ıi])|"
    r"beklentiler\s+ne\s+yönde|gözler\s+.*kararında|ortak\s+sinyal|"
    r"ekonomistlerin\s+beklentisi|faiz\s+karar[ıi]\s+öncesi|beklenti\s+anketi|"
    r"meclis(?:i|inde)\s+.*gündemi|(?:yıkılması|yapım|bakım|onarım)\s+işi\b|ihale(?:si)?\s+ilan[ıi])",
    re.IGNORECASE,
)
_ALAKASIZ_MAKRO_DESEN = re.compile(
    r"(?:pert\s+araç|ağır\s+hasarlı\s+araç|sovtaj|kasko|trafik\s+sigorta|"
    r"rekabet\s+(?:kurumu|cezalar[ıi]|cezas[ıi])|cari\s+(?:işlemler|denge|açık|fazla)|"
    r"menkul\s+kıymet|devlet\s+iç\s+borçlanma|\bfitch\b|moody'?s|"
    r"tl\s+payı\s+hedef|zorunlu\s+karşılık|"
    r"kredi\s+kart[ıi]|aidsiz|aidats[ıi]z\s+kart|evlilik\s+kredisi|"
    r"ticari\s+taksi|taksi\s+kdv|makine\s+ve\s+teçhizat|kalkınma\s+yolu|izinsiz\s+fotoğraf)",
    re.IGNORECASE,
)
_KURU_BULTEN_DESEN = re.compile(
    r"(?:elektrik\s+dağıtım\s+tarife|mutabakat\s+zapt[ıi]|finansman\s+mekanizmas[ıi]|"
    r"protokol\s+imzaland[ıi]|çalıştay|sempozyum|faaliyet\s+raporu|yatırım\s+harcamalar[ıi]|"
    r"çevre\s+cezalar[ıi]|çevre\s+kanunu\s+uyarınca)",
    re.IGNORECASE,
)
_KESIN_KARAR_DESEN = re.compile(
    r"(?:resm[iî]\s+gazete(?:'de|\s+de)\s+yayımland[ıi]|yürürlüğe\s+girdi|belli\s+oldu|"
    r"resmen\s+açıklandı|askıya\s+çık(?:tı|arıldı)|%[\d.,]+\s*(?:oldu|indirildi|artırıldı|sabit)|"
    r"\b[\d.,]+\s*(?:tl|bin\s*tl)\s+oldu\b)",
    re.IGNORECASE,
)


def _kalibre_onem_puani(baslik: str, ozet: str, puan: int) -> int:
    """Sert gayrimenkul çıpası + alakasız makro / kuru bülten / beklenti-ihale tavanı."""
    from . import haber_puanlama

    birlesik = f"{baslik} {ozet}".strip()
    if _ALAKASIZ_MAKRO_DESEN.search(birlesik):
        return min(puan, 4)
    degerlendirme = haber_puanlama.degerlendir(baslik, ozet)
    if not degerlendirme.gecti:
        return min(puan, 3)
    if not haber_puanlama.dogrudan_gayrimenkul_mu(baslik, ozet) and not haber_puanlama.kesin_ppk_karari_mi(baslik, ozet):
        return min(puan, 5)
    if puan <= 6:
        return puan
    if _KURU_BULTEN_DESEN.search(birlesik) and not _KESIN_KARAR_DESEN.search(baslik):
        return 6
    if _BEKLENTI_TAHMIN_DESEN.search(birlesik) and not _KESIN_KARAR_DESEN.search(baslik):
        return 6
    return puan


def basliklari_puanla(haberler: list, ayarlar: Optional[Dict[str, Any]] = None) -> Dict[int, Tuple[int, int]]:
    """Birden çok haber başlığına TEK Gemini isteğiyle (onem_puani, paylasim_puani) verir."""
    if not haberler:
        return {}
    satirlar, sira_id, baslik_ozet = [], {}, {}
    for i, h in enumerate(haberler, 1):
        sira_id[i] = int(h["id"])
        baslik = _satir_okuma(h, "orijinal_baslik", "baslik_orj", "manset")
        ozet = _satir_okuma(h, "orijinal_ozet", "ozet_orj")[:200].replace("\n", " ")
        baslik_ozet[int(h["id"])] = (baslik, ozet)
        kaynak = _satir_okuma(h, "kaynak") or "Haber"
        satirlar.append(f"{i}. [{kaynak}] {baslik}\n   {ozet}")

    veri = _toplu_gemini_puan_cagir(TOPLU_PUAN_PROMPT.format(liste="\n".join(satirlar)), ayarlar=ayarlar)
    if not isinstance(veri, dict):
        return {}
    sonuc: Dict[int, Tuple[int, int]] = {}
    for kayit in veri.get("puanlar", []):
        no, puan = kayit.get("no"), kayit.get("puan")
        if no in sira_id and isinstance(puan, int) and 1 <= puan <= 10:
            hid = sira_id[no]
            b_str, o_str = baslik_ozet.get(hid, ("", ""))
            kalibre_puan = _kalibre_onem_puani(b_str, o_str, puan)
            pay = kayit.get("paylasim")
            sonuc[hid] = (kalibre_puan, pay if (isinstance(pay, int) and 1 <= pay <= 10) else 0)
    log.info("toplu puanlama: %d başlığın %d tanesi puanlandı", len(haberler), len(sonuc))
    return sonuc


def basliklari_populerlik_puanla(haberler: list, ayarlar: Optional[Dict[str, Any]] = None) -> Dict[int, int]:
    """Birden çok haber başlığına TEK Gemini isteğiyle popülerlik & etkileşim puanı verir."""
    if not haberler:
        return {}
    satirlar, sira_id = [], {}
    for i, h in enumerate(haberler, 1):
        sira_id[i] = int(h["id"])
        baslik = _satir_okuma(h, "orijinal_baslik", "baslik_orj", "manset")
        ozet = _satir_okuma(h, "orijinal_ozet", "ozet_orj")[:200].replace("\n", " ")
        kaynak = _satir_okuma(h, "kaynak") or "Haber"
        satirlar.append(f"{i}. [{kaynak}] {baslik}\n   {ozet}")

    veri = _toplu_gemini_puan_cagir(TOPLU_POPULERLIK_PROMPT.format(liste="\n".join(satirlar)), ayarlar=ayarlar)
    if not isinstance(veri, dict):
        return {}
    sonuc: Dict[int, int] = {}
    for kayit in veri.get("puanlar", []):
        no, puan = kayit.get("no"), kayit.get("puan")
        if no in sira_id and isinstance(puan, int) and 1 <= puan <= 10:
            sonuc[sira_id[no]] = puan
    log.info("popülerlik puanlama: %d başlığın %d tanesi puanlandı", len(haberler), len(sonuc))
    return sonuc
