#!/usr/bin/env python3
"""
scripts/haber_saatlik.py — Instabot Mimarisinde Saatlik Haber Tarama, Skorlama ve 7/24 Akıllı Oto-Yayın

Günde en az 1, en fazla 5 haber olacak şekilde saatlik çalışır:
  - Taze RSS kaynaklarını tarar ve Gemini ile önem + paylaşım puanlaması yapar.
  - 9+ puanlı ve K0-K5 denetimlerinden temiz geçen haberleri anında yayınlar.
  - 8+ puanlı (gizli öncelik kazananı) haberleri 30 dk müdahale süresiyle planlar.
  - Gün sonunda hiç haber yayınlanmamışsa (2+ boş tur veya 18:00 sonrası) havuzdaki
    en iyi 7+ haberle taban garantisini işletir.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from src import db, fetch_news, haber_oneri, hata_bildir, telegram_bot  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EDM Saatlik Haber Tarama & 7/24 Akıllı Oto-Yayın")
    parser.add_argument("--populer", action="store_true", help="/populer: Sosyal medya etkileşimi yüksek haberleri sunar")
    parser.add_argument("--guncelle", action="store_true", help="/guncelle: RSS kaynaklarını tarar, özet bildirir (post üretmez)")
    parser.add_argument("--bulten", action="store_true", help="/bulten: Taze haberlerden Kahve Bülteni derler")
    parser.add_argument("--sondakika", action="store_true", help="Manuel son dakika / saatlik haber turunu zorla çalıştırır")
    parser.add_argument("--offset", type=int, default=0, help="Öneri havuzu ofseti")
    parser.add_argument("--oto-yok", action="store_true", help="Otomatik yayın denemeden yalnızca öneri sunar")
    parser.add_argument("--zorla", action="store_true", help="15 dk cooldown beklemesini atlar")
    args = parser.parse_args(argv)

    durak, kalan = telegram_bot.bot_duraklatildi_mi()
    if durak and not (args.populer or args.guncelle or args.bulten or args.sondakika or args.zorla):
        log.info("Bot duraklatılmış (%s); saatlik haber turu atlanıyor.", kalan)
        return 0

    db.eski_kayitlari_temizle(gun=14)
    db.bayat_haberleri_ayikla(saat=36)

    if args.guncelle:
        telegram_bot.durum_adimi("RSS Kaynakları Taranıyor", 2, 3, "Güncel emlak ve ekonomi akışları çekiliyor…")
        yeni = fetch_news.rss_tara()
        telegram_bot.durum_mesajini_temizle()
        telegram_bot.mesaj_gonder(f"🔄 <b>RSS Havuzu Güncellendi:</b> {len(yeni)} yeni haber adayı eklendi.")
        return 0

    if args.bulten:
        haber_oneri.kahve_bulteni_derle(tara=True)
        return 0

    if args.populer:
        haber_oneri.populer_onerileri_gonder(tara=True)
        return 0

    zorla = bool(args.sondakika or args.zorla or args.offset > 0)
    haber_oneri.saatlik_haber_dongusu(
        tara=True,
        offset=args.offset,
        oto_yayin=not args.oto_yok,
        zorla=zorla,
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        log.exception("Saatlik haber turunda hata: %s", e)
        hata_bildir.telegrama_hata_bildir("Saatlik Haber Turu", istisna=e)
        raise SystemExit(1)
