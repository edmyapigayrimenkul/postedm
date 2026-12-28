#!/usr/bin/env python3
"""
scripts/metrik_topla.py — EDM Sessiz Analitik Veri Toplayıcı (Analytics Harvester)

Paylaşılan gönderilerin 24 saat ile 7 gün arasındaki performans verilerini
(erişim, kaydedilme, paylaşım, beğeni, yorum) Instagram Graph API'den sessizce
çeker ve veritabanına kaydeder.

Kullanım:
    python scripts/metrik_topla.py
    python scripts/metrik_topla.py --rapor
    python scripts/metrik_topla.py --haber-id 123
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Proje kökünü sys.path'e ekle
KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

from src import db, instagram, youtube

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("metrik_topla")


def metrikleri_topla(haber_id_filtre: int | None = None) -> int:
    """Yayınlanmış içeriklerin Instagram ve YouTube Shorts metriklerini çekip veritabanına yazar."""
    if haber_id_filtre:
        haber = db.haber_getir(haber_id_filtre)
        if not haber or not (haber.get("instagram_post_id") or haber.get("youtube_video_id")):
            log.warning("Haber #%s bulunamadı veya Instagram/YouTube ID'si yok.", haber_id_filtre)
            return 0
        adaylar = [haber]
    else:
        adaylar = db.yayinlanmis_ve_metrik_bekleyenler(min_yas_saat=12.0, max_yas_saat=168.0)

    if not adaylar:
        log.info("Metrik toplanacak taze yayınlanmış içerik bulunamadı (12-168 saat arası).")
        return 0

    log.info("%d adet yayınlanmış içerik için metrik toplama başlatılıyor...", len(adaylar))
    toplanan_adet = 0
    insights_hatalari: list[str] = []

    for h in adaylar:
        hid = h.get("id")
        post_id = h.get("instagram_post_id")
        if not post_id:
            continue

        try:
            metrikler = instagram.medya_metrikleri_al(post_id)
            if not metrikler:
                log.warning("Haber #%d için Instagram metrikleri alınamadı (Post ID: %s)", hid, post_id)
                continue
            if metrikler.get("insights_hata"):
                insights_hatalari.append(metrikler["insights_hata"])

            # None = ölçülemedi. 0 yazmak "hiç erişim yok" demek olur — yanlış veri.
            reach = metrikler.get("reach")
            saved = metrikler.get("saved")
            shares = metrikler.get("shares")
            comments = metrikler.get("comments")
            likes = metrikler.get("likes")
            # `impressions` Meta'da kaldırıldı, yerine `views` geldi; DB sütun adı eski kaldı (şema değişmesin diye).
            # İkisi de ham_veri'de ayrı ayrı durur.
            impressions = metrikler.get("impressions")
            if impressions is None:
                impressions = metrikler.get("views")

            # Monotonik koruma: Meta Insights geçici API aksaklığında kümülatif reach/views değerini 0
            # döndürebilir (örn. 14 Aralık olayı). Daha önce pozitif ölçülmüş bir medyanın kümülatif
            # erişim/görüntülenmesi 0'a düşemeyeceği için önceki tepe değer korunur ve ham_veri işaretlenir.
            oncekiler = [
                k for k in (db.haber_metrikleri_getir(hid) or [])
                if k.get("platform") == "instagram" and str(k.get("medya_id") or "") == str(post_id)
            ]
            if oncekiler:
                eski_reach_vals = [int(k["reach"]) for k in oncekiler if k.get("reach") is not None and int(k["reach"]) > 0]
                eski_imp_vals = [int(k["impressions"]) for k in oncekiler if k.get("impressions") is not None and int(k["impressions"]) > 0]
                korunan: list[str] = []
                if eski_reach_vals and (reach is None or int(reach) == 0):
                    metrikler["ham_reach_sifir"] = reach
                    reach = max(eski_reach_vals)
                    korunan.append(f"reach={reach}")
                if eski_imp_vals and (impressions is None or int(impressions) == 0):
                    metrikler["ham_views_sifir"] = impressions
                    impressions = max(eski_imp_vals)
                    korunan.append(f"views={impressions}")
                if korunan:
                    metrikler["gecici_sifir_korundu"] = True
                    log.warning(
                        "İçerik #%d Meta Insights geçici 0 döndü; önceki kümülatif değer korundu (%s)",
                        hid, ", ".join(korunan),
                    )

            db.metrik_kaydet(
                haber_id=hid,
                platform="instagram",
                medya_id=post_id,
                reach=reach,
                impressions=impressions,
                saved=saved,
                shares=shares,
                comments=comments,
                likes=likes,
                ham_veri=metrikler,
            )
            toplanan_adet += 1
            g = lambda v: "?" if v is None else v  # noqa: E731
            log.info(
                "İçerik #%d metrikleri kaydedildi: Erişim=%s, Kaydetme=%s, Paylaşım=%s, Beğeni=%s, Yorum=%s",
                hid, g(reach), g(saved), g(shares), g(likes), g(comments)
            )
        except Exception as e:
            log.warning("İçerik #%d için metrik toplama hatası: %s", hid, e)

    # YouTube Shorts toplu istatistikleri (50 video = 1 kota birimi)
    yt_adaylar = [h for h in adaylar if h.get("youtube_video_id")]
    if yt_adaylar:
        try:
            yt_harita = youtube.video_metrikleri_al([str(h["youtube_video_id"]) for h in yt_adaylar])
        except Exception as e:
            log.warning("YouTube metrik toplama hatası: %s", e)
            yt_harita = {}
        for h in yt_adaylar:
            hid = h.get("id")
            yt_id = str(h["youtube_video_id"])
            yt_m = yt_harita.get(yt_id)
            if not yt_m:
                continue
            try:
                views = yt_m.get("views")
                likes = yt_m.get("likes")
                comments = yt_m.get("comments")
                onceki_yt = [
                    k for k in (db.haber_metrikleri_getir(hid) or [])
                    if k.get("platform") == "youtube" and str(k.get("medya_id") or "") == yt_id
                ]
                if onceki_yt:
                    eski_views = [int(k["reach"]) for k in onceki_yt if k.get("reach") is not None and int(k["reach"]) > 0]
                    if eski_views and (views is None or int(views) == 0):
                        yt_m = dict(yt_m, ham_views_sifir=views, gecici_sifir_korundu=True)
                        views = max(eski_views)
                db.metrik_kaydet(
                    haber_id=hid,
                    platform="youtube",
                    medya_id=yt_id,
                    reach=views,
                    impressions=views,
                    saved=None,
                    shares=None,
                    comments=comments,
                    likes=likes,
                    ham_veri=yt_m,
                )
                toplanan_adet += 1
                g = lambda v: "?" if v is None else v  # noqa: E731
                log.info(
                    "İçerik #%d YouTube metrikleri kaydedildi: İzlenme=%s, Beğeni=%s, Yorum=%s",
                    hid, g(views), g(likes), g(comments),
                )
            except Exception as e:
                log.warning("İçerik #%d için YouTube metrik kayıt hatası: %s", hid, e)

    db.wal_bosalt()
    if "izin_yok" in insights_hatalari:
        _izin_uyarisi_gonder(insights_hatalari.count("izin_yok"))
    return toplanan_adet


def _izin_uyarisi_gonder(adet: int) -> None:
    """Ölçüm körlüğü sessiz kalmasın — bu sorun 12 gün fark edilmedi."""
    try:
        from src import telegram_bot
        telegram_bot.mesaj_gonder(
            "⚠️ <b>Instagram ölçümü çalışmıyor</b>\n"
            f"{adet} postun erişim/kayıt/paylaşım verisi alınamadı: jetonda "
            "<code>instagram_manage_insights</code> izni yok (#10).\n"
            "<i>Meta geliştirici panelinden bu izinle yeni jeton alınmalı; o zamana kadar "
            "hangi içeriğin işe yaradığı ölçülemez.</i>"
        )
    except Exception as e:
        log.warning("İzin uyarısı gönderilemedi: %s", e)


def metrik_raporu_bas():
    """Veritabanında toplanan son metrikleri listeler."""
    with db._baglanti_al() as conn:
        rows = conn.execute(
            """SELECT m.haber_id, m.platform, m.reach, m.saved, m.shares, m.likes, m.comments, m.kayit_tarihi,
                      h.manset, h.kategori
               FROM icerik_metrikleri m
               LEFT JOIN haberler h ON m.haber_id = h.id
               ORDER BY m.id DESC LIMIT 30"""
        ).fetchall()

    if not rows:
        print("Henüz kaydedilmiş metrik bulunmuyor.")
        return

    print("\n" + "=" * 80)
    print("  EDM SOSYAL MEDYA İÇERİK PERFORMANS RAPORU")
    print("=" * 80)
    for r in rows:
        baslik = (r["manset"] or "Başlıksız")[:40]
        g = lambda v: "?" if v is None else v  # noqa: E731 — None = ölçülemedi
        print(
            f"ID #{r['haber_id']} | {r['platform'].upper():9} | Erişim: {g(r['reach']):>4} | "
            f"Kaydetme: {g(r['saved']):>3} | Beğeni: {g(r['likes']):>3} | {baslik}"
        )
    print("=" * 80 + "\n")


def main():
    parser = argparse.ArgumentParser(description="EDM Sessiz Analitik Veri Toplayıcı")
    parser.add_argument("--rapor", action="store_true", help="Toplanan metrikleri listele")
    parser.add_argument("--haber-id", type=int, default=None, help="Belirli bir haberin metriğini topla")
    args = parser.parse_args()

    if args.rapor:
        metrik_raporu_bas()
        return

    adet = metrikleri_topla(haber_id_filtre=args.haber_id)
    log.info("İşlem tamamlandı. Toplam %d içerik metriği kaydedildi.", adet)

    if not args.haber_id:
        # Günlük takipçi sayısı: gönderi metrikleri vardı, büyüme hiç ölçülmüyordu
        from src import takipci
        takipci.kaydet()


if __name__ == "__main__":
    main()
