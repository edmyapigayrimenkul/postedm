/**
 * worker/index.js — EDM Telegram Webhook & GitHub Dispatcher
 * Cloudflare Worker üzerinde çalışır.
 * Telegram buton tıklamalarını yakalar, hızlı arayüz güncellemelerini anında yapar,
 * yayın ve içerik üretim aksiyonları için GitHub Actions'ı tetikler.
 */

export default {
  async fetch(request, env) {
    const reqUrl = new URL(request.url);

    // TikTok OAuth Callback Yakalayıcı (PKCE Yetkilendirme)
    if (reqUrl.pathname === "/tiktok-callback") {
      // Parametreler kullanıcı kontrolünde: kaçışsız basılırsa yansıtmalı XSS olur.
      const code = htmlKacis(reqUrl.searchParams.get("code") || "");
      const error = htmlKacis(reqUrl.searchParams.get("error_description") || reqUrl.searchParams.get("error") || "");
      const icerik = code
        ? `<div style="background:#161b22;border:1px solid #30363d;padding:15px;font-size:20px;font-family:monospace;color:#7ee787;display:inline-block;border-radius:6px;margin:20px 0;user-select:all;">${code}</div><p style="color:#8b949e;">Yukarıdaki kodu kopyalayıp terminaldeki sihirbaza yapıştırın.</p>`
        : `<div style="color:#f85149;margin:20px 0;">Hata: ${error || "Yetkilendirme kodu alınamadı"}</div>`;

      const html = `<!DOCTYPE html>
<html lang="tr">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>TikTok EDM Yetkilendirme</title></head>
<body style="font-family:system-ui,-apple-system,sans-serif;text-align:center;padding:50px 20px;background:#0d1117;color:#c9d1d9;">
  <h2 style="color:#58a6ff;">🎵 TikTok EDM Yetkilendirme</h2>
  ${icerik}
</body>
</html>`;
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }

    // Gizlilik Politikası (Privacy Policy) — TikTok & Meta API Onayı ve KVKK İçin
    if (reqUrl.pathname === "/privacy") {
      const html = `<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="tiktok-developers-site-verification" content="S7Gxo9q0MKvPpjQ4AqK9qZZ8zPJI7ETq">
  <title>Gizlilik Politikası (Privacy Policy) | EDM Yapı Gayrimenkul</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; background: #0b132b; color: #e0e1dd; margin: 0; padding: 40px 20px; }
    .container { max-width: 800px; margin: 0 auto; background: #1c2541; padding: 40px; border-radius: 12px; border: 1px solid #3a506b; box-shadow: 0 10px 30px rgba(0,0,0,0.4); }
    h1 { color: #64dfdf; margin-top: 0; font-size: 26px; border-bottom: 2px solid #3a506b; padding-bottom: 12px; }
    h2 { color: #48cae4; font-size: 19px; margin-top: 24px; }
    p, li { color: #cbd5e1; font-size: 15px; }
    a { color: #64dfdf; text-decoration: none; }
    a:hover { text-decoration: underline; }
    .footer { margin-top: 40px; pt-20; border-top: 1px solid #3a506b; font-size: 13px; color: #8d99ae; text-align: center; }
    .badge { background: #3a506b; color: #e0e1dd; padding: 3px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; }
  </style>
</head>
<body>
  <div class="container">
    <h1>EDM Yapı Gayrimenkul — Gizlilik Politikası (Privacy Policy)</h1>
    <p><strong>Son Güncelleme:</strong> 15 Eylül 2026 | <span class="badge">KVKK & GDPR Uyumlu</span></p>

    <h2>1. Genel Bilgiler ve Veri Sorumlusu</h2>
    <p>İşbu Gizlilik Politikası, <strong>EDM Yapı Gayrimenkul</strong> (Web: <a href="https://edmyapigayrimenkul.com">edmyapigayrimenkul.com</a>, İletişim: <a href="mailto:edmyapigayrimenkul@gmail.com">edmyapigayrimenkul@gmail.com</a>) tarafından yürütülen dijital yayıncılık, gayrimenkul danışmanlığı ve otomatik sosyal medya entegrasyonu hizmetleri için geçerlidir.</p>

    <h2>2. Toplanan Veriler ve Kullanım Amacı</h2>
    <p>EDM Yapı sistemleri ve bağlı sosyal medya otomasyon uygulamaları (TikTok for Developers, Meta Graph API vb.);</p>
    <ul>
      <li>Yalnızca şirketimizin resmi sosyal medya profillerine içerik ve kısa eğitim videoları yayınlamak amacıyla yetkilendirilmiş API erişim anahtarlarını (OAuth token) kullanır.</li>
      <li>Son kullanıcılara veya üçüncü taraflara ait hiçbir kişisel kimlik verisi, mesaj, telefon veya kredi kartı bilgisi toplanmaz, kaydedilmez veya üçüncü şahıslara satılmaz.</li>
    </ul>

    <h2>3. TikTok ve Üçüncü Taraf API Entegrasyonları</h2>
    <p>Uygulamamız TikTok Developer Platformu üzerinden <code>video.upload</code>, <code>video.publish</code> ve <code>user.info.basic</code> izinlerini kullanır. Bu izinler münhasıran şirketimizin yetkilendirdiği gayrimenkul ve tapu bilgilendirme videolarının TikTok hesabımızda yayınlanması için kullanılır. TikTok Topluluk Kuralları ve Veri Politikasına tam uyum gösterilir.</p>

    <h2>4. Veri Güvenliği ve Saklama</h2>
    <p>Yetkilendirme anahtarları yüksek güvenlikli şifrelenmiş sunucu ortamlarında (Cloudflare Worker & GitHub Secrets) saklanır. İlgili yetkilendirmeler istendiği anda kullanıcı veya platform tarafından tek tıkla iptal edilebilir.</p>

    <h2>5. Haklarınız ve İletişim</h2>
    <p>6698 sayılı KVKK ve ilgili mevzuat uyarınca verilerinizin durumunu öğrenmek veya silinmesini talep etmek için <a href="mailto:edmyapigayrimenkul@gmail.com">edmyapigayrimenkul@gmail.com</a> adresi üzerinden bizimle dilediğiniz an iletişime geçebilirsiniz.</p>

    <div class="footer">
      &copy; 2026 EDM Yapı Gayrimenkul. Tüm hakları saklıdır. &bull; <a href="/terms">Kullanım Şartları (Terms of Service)</a>
    </div>
  </div>
</body>
</html>`;
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }

    // Kullanım Şartları (Terms of Service) — TikTok & Meta API Onayı İçin
    if (reqUrl.pathname === "/terms") {
      const html = `<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="tiktok-developers-site-verification" content="S7Gxo9q0MKvPpjQ4AqK9qZZ8zPJI7ETq">
  <title>Kullanım Şartları (Terms of Service) | EDM Yapı Gayrimenkul</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; background: #0b132b; color: #e0e1dd; margin: 0; padding: 40px 20px; }
    .container { max-width: 800px; margin: 0 auto; background: #1c2541; padding: 40px; border-radius: 12px; border: 1px solid #3a506b; box-shadow: 0 10px 30px rgba(0,0,0,0.4); }
    h1 { color: #64dfdf; margin-top: 0; font-size: 26px; border-bottom: 2px solid #3a506b; padding-bottom: 12px; }
    h2 { color: #48cae4; font-size: 19px; margin-top: 24px; }
    p, li { color: #cbd5e1; font-size: 15px; }
    a { color: #64dfdf; text-decoration: none; }
    a:hover { text-decoration: underline; }
    .footer { margin-top: 40px; pt-20; border-top: 1px solid #3a506b; font-size: 13px; color: #8d99ae; text-align: center; }
  </style>
</head>
<body>
  <div class="container">
    <h1>EDM Yapı Gayrimenkul — Kullanım Şartları (Terms of Service)</h1>
    <p><strong>Son Güncelleme:</strong> 15 Eylül 2026</p>

    <h2>1. Şartların Kabulü</h2>
    <p><strong>EDM Yapı Gayrimenkul</strong> ("edmyapigayrimenkul.com") web sitesini ve bağlı içerik otomasyon servislerini kullanan tüm yetkili kullanıcılar bu kullanım koşullarını kabul etmiş sayılır.</p>

    <h2>2. Hizmetin Kapsamı ve Amacı</h2>
    <p>Uygulamamız, EDM Yapı Gayrimenkul kurumsal ekibi tarafından gayrimenkul piyasası, tapu mevzuatı, arsa ve konut projelerine ilişkin özgün bilgilendirici grafik ve video içeriklerinin üretilmesi ve sosyal medya mecralarına (Instagram, TikTok, YouTube vb.) planlı şekilde iletilmesi amacıyla geliştirilmiştir.</p>

    <h2>3. Fikri Mülkiyet ve Telif Hakları</h2>
    <p>Platformda üretilen ve paylaşılan tüm görsel tasarımlar, metinler, logolar ve video kurguları EDM Yapı Gayrimenkul'e aittir. İzinsiz kopyalanamaz veya ticari amaçla çoğaltılamaz.</p>

    <h2>4. Platform Kurallarına Uyum</h2>
    <p>Uygulama, entegre olduğu TikTok for Developers ve Meta for Developers platformlarının geliştirici sözleşmelerine ve topluluk kurallarına mutlak surette riayet eder. Spam, manipülasyon veya yanıltıcı içerik yayını kesinlikle yasaktır.</p>

    <h2>5. İletişim ve Destek</h2>
    <p>Kullanım koşulları veya servislerimiz hakkında tüm sorularınız için resmi e-posta adresimiz: <a href="mailto:edmyapigayrimenkul@gmail.com">edmyapigayrimenkul@gmail.com</a></p>

    <div class="footer">
      &copy; 2026 EDM Yapı Gayrimenkul. Tüm hakları saklıdır. &bull; <a href="/privacy">Gizlilik Politikası (Privacy Policy)</a>
    </div>
  </div>
</body>
</html>`;
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }

    // Ana Sayfa (Landing Page)
    if (reqUrl.pathname === "/" && (request.method === "GET" || request.method === "HEAD")) {
      const html = `<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="tiktok-developers-site-verification" content="S7Gxo9q0MKvPpjQ4AqK9qZZ8zPJI7ETq">
  <title>EDM Yapı Gayrimenkul | Resmi Web Portalı</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; background: #0b132b; color: #e0e1dd; margin: 0; padding: 50px 20px; text-align: center; }
    .container { max-width: 700px; margin: 0 auto; background: #1c2541; padding: 50px 30px; border-radius: 16px; border: 1px solid #3a506b; box-shadow: 0 15px 35px rgba(0,0,0,0.5); }
    h1 { color: #ffffff; font-size: 30px; margin-bottom: 8px; font-weight: 800; letter-spacing: -0.5px; }
    p.lead { color: #64dfdf; font-size: 18px; margin-top: 0; margin-bottom: 25px; }
    p.desc { color: #cbd5e1; font-size: 15px; max-width: 550px; margin: 0 auto 30px; }
    .links { display: flex; justify-content: center; gap: 20px; flex-wrap: wrap; margin-top: 30px; }
    .btn { background: #3a506b; color: #ffffff; padding: 12px 24px; border-radius: 8px; text-decoration: none; font-weight: 600; font-size: 14px; transition: background 0.2s; border: 1px solid #48cae4; }
    .btn:hover { background: #48cae4; color: #0b132b; }
    .footer { margin-top: 40px; font-size: 13px; color: #8d99ae; }
  </style>
</head>
<body>
  <div class="container">
    <h1>EDM YAPI GAYRİMENKUL</h1>
    <p class="lead">Güvenilir Gayrimenkul Danışmanlığı & Dijital İçerik Portalı</p>
    <p class="desc">EDM Yapı Gayrimenkul, modern gayrimenkul çözümleri, tapu-imar danışmanlığı ve dijital medya otomasyonlarıyla sektöre değer katmaktadır.</p>
    <div class="links">
      <a href="/privacy" class="btn">Gizlilik Politikası (Privacy Policy)</a>
      <a href="/terms" class="btn">Kullanım Şartları (Terms of Service)</a>
    </div>
    <div class="footer">
      İletişim: edmyapigayrimenkul@gmail.com &bull; &copy; 2026 EDM Yapı
    </div>
  </div>
</body>
</html>`;
      return new Response(html, { headers: { "Content-Type": "text/html; charset=utf-8" } });
    }

    // Site Paylaşım Kuyruğu API'si (/api/postedm/kuyruk)
    if (request.method !== "POST") {
      return new Response("EDM Telegram Webhook Aktif", { status: 200 });
    }

    // GÜVENLİK: secret_token doğrulaması
    const gelenGizli = request.headers.get("X-Telegram-Bot-Api-Secret-Token");
    if (!env.WEBHOOK_SECRET || gelenGizli !== env.WEBHOOK_SECRET) {
      return new Response("Yetkisiz", { status: 401 });
    }

    try {
      const update = await request.json();

      // GÜVENLİK: yalnızca izinli sohbetler komut verebilir.
      // secret_token isteğin Telegram'dan geldiğini kanıtlar, KİMİN yazdığını değil.
      // Bu kontrol yokken bota özelden yazan herhangi biri /finans ile onaysız
      // yayın, /sil ile geri alınamaz silme tetikleyebiliyordu.
      // Liste boşsa hiçbir komut çalışmaz (fail-closed).
      const gelenSohbet = update.callback_query?.message?.chat?.id ?? update.message?.chat?.id;
      if (!sohbetIzinliMi(env, gelenSohbet)) {
        if (update.callback_query) await callbackYanitla(env, update.callback_query.id, "Yetkisiz");
        // 200 dönülür: 4xx/5xx'te Telegram aynı güncellemeyi tekrar tekrar yollar.
        return new Response("OK");
      }

      // Mesaj silme yardımcısı (Telegram deleteMessage)
      const mesajiSil = async (cId, mId) => {
        try {
          await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/deleteMessage`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ chat_id: cId, message_id: mId }),
          });
        } catch (e) {
          // sessizce yoksay
        }
      };

      // =====================================================================
      // 1. BUTON TIKLAMALARI (CALLBACK QUERY)
      // =====================================================================
      if (update.callback_query) {
        const cb = update.callback_query;

        const data = cb.data || "";
        const chatId = cb.message?.chat?.id;
        const messageId = cb.message?.message_id;
        const callbackId = cb.id;

        // Mesaj metni veya fotoğraf/video caption'ından içerik ID'sini (#123) çıkaran yardımcı
        const icerikIdBul = () => {
          const metin = cb.message?.text || cb.message?.caption || "";
          const m = metin.match(/#(\d+)/);
          return m ? m[1] : "";
        };

        // Telegram'a bekleme simgesini kaldırması için hızlı yanıt ver
        const cevapVer = async (metin = "İşlem alınıyor...") => {
          await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/answerCallbackQuery`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ callback_query_id: callbackId, text: metin }),
          });
        };

        // Mesajı güncelleme yardımcısı (Telegram parse hatalarına karşı dayanıklı)
        const mesajiGuncelle = async (metin, replyMarkup = null) => {
          const body = {
            chat_id: chatId,
            message_id: messageId,
            text: metin,
            parse_mode: "HTML",
            disable_web_page_preview: true,
          };
          if (replyMarkup) body.reply_markup = replyMarkup;
          try {
            const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/editMessageText`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            });
            if (!r.ok) {
              // Parse hatası veya Telegram entity hatası olursa düz metne dönüştürerek kurtar
              delete body.parse_mode;
              body.text = metin.replace(/<[^>]+>/g, "");
              await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/editMessageText`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(body),
              });
            }
          } catch (_) {}
        };

        // Butonları güncelleme yardımcısı
        const butonlariGuncelle = async (inlineKeyboard) => {
          const markup = Array.isArray(inlineKeyboard)
            ? { inline_keyboard: inlineKeyboard }
            : (inlineKeyboard && inlineKeyboard.inline_keyboard ? inlineKeyboard : { inline_keyboard: inlineKeyboard });
          try {
            await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/editMessageReplyMarkup`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                chat_id: chatId,
                message_id: messageId,
                reply_markup: markup,
              }),
            });
          } catch (_) {}
        };

        // A. KANAL TOGGLE BUTONLARI (ANINDA ARAYÜZ GÜNCELLEMESİ)
        if (data.startsWith("kanal:") || data.startsWith("kanal_toggle:")) {
          const hedefKanal = data.replace(/^(kanal:|kanal_toggle:)/, "");
          const keyboard = cb.message?.reply_markup?.inline_keyboard || [];
          let hedefSuAnSecili = false;
          for (let row of keyboard) {
            for (let btn of row) {
              if (btn.callback_data === `kanal:${hedefKanal}` || btn.callback_data === `kanal_toggle:${hedefKanal}`) {
                hedefSuAnSecili = btn.text.startsWith("✅");
              }
            }
          }
          const hedefYeniSecili = !hedefSuAnSecili;

          for (let row of keyboard) {
            for (let btn of row) {
              const buKanal = (btn.callback_data || "").replace(/^(kanal:|kanal_toggle:)/, "");
              if (btn.callback_data?.startsWith("kanal:") || btn.callback_data?.startsWith("kanal_toggle:")) {
                if (buKanal === hedefKanal) {
                  const label = btn.text.replace(/^[✅⬜]\s*/, "");
                  btn.text = `${hedefYeniSecili ? "✅" : "⬜"} ${label}`;
                } else if (hedefYeniSecili && hedefKanal === "reels" && buKanal === "ig") {
                  // Kural: Ya gönderi ya da Reels. Reels seçilince IG gönderi deaktif edilir.
                  const label = btn.text.replace(/^[✅⬜]\s*/, "");
                  btn.text = `⬜ ${label}`;
                } else if (hedefYeniSecili && hedefKanal === "ig" && buKanal === "reels") {
                  // Kural: IG gönderi seçilince Reels deaktif edilir.
                  const label = btn.text.replace(/^[✅⬜]\s*/, "");
                  btn.text = `⬜ ${label}`;
                }
              }
            }
          }

          // Güncel seçili kanallara göre klavyedeki diğer navigasyon butonlarının callback_data'sını senkronize et
          const guncelKanallar = seciliKanallariCikar(keyboard);
          const guncelKStr = kanallariKodla(guncelKanallar);

          for (const satir of keyboard) {
            for (const btn of satir) {
              const cd = btn.callback_data || "";
              if (cd.startsWith("kanal:") || cd.startsWith("kanal_toggle:")) continue;

              const szMatch = /^ses_zaman:(muzikli|muziksiz):(\d{1,2})(?::[a-z0-9_,]*)?$/.exec(cd);
              if (szMatch) {
                btn.callback_data = guncelKStr
                  ? `ses_zaman:${szMatch[1]}:${szMatch[2]}:${guncelKStr}`
                  : `ses_zaman:${szMatch[1]}:${szMatch[2]}`;
                continue;
              }

              const slMatch = /^slayt:([1-9]|10):(\d{1,2})(?::[a-z0-9_,]*)?$/.exec(cd);
              if (slMatch) {
                btn.callback_data = guncelKStr
                  ? `slayt:${slMatch[1]}:${slMatch[2]}:${guncelKStr}`
                  : `slayt:${slMatch[1]}:${slMatch[2]}`;
                continue;
              }

              const mMatch = /^(slayt_menu|yayin_menu|ses_menu|foto_menu|metin_menu|geri|yayin_geri|foto_geri|metin_geri):(\d{1,2})(?::[a-z0-9_,]*)?$/.exec(cd);
              if (mMatch) {
                btn.callback_data = guncelKStr
                  ? `${mMatch[1]}:${mMatch[2]}:${guncelKStr}`
                  : `${mMatch[1]}:${mMatch[2]}`;
                continue;
              }
            }
          }

          await butonlariGuncelle(keyboard);
          const kanalAdi = hedefKanalEtiketleri(hedefKanal);
          await cevapVer(hedefYeniSecili ? `✅ ${kanalAdi} seçildi` : `⬜ ${kanalAdi} kaldırıldı`);
          return new Response("OK");
        }

        // B. KONTROL PANELİ VE DURAKLATMA MENÜLERİ
        if (data === "panel" || data === "menu") {
          await cevapVer("🎛 Kontrol Paneli");
          await mesajiGuncelle(
            "🏢 <b>EDM YAPI & GAYRİMENKUL // KONTROL MERKEZİ</b>\n\n" +
            "Aşağıdaki butonları kullanarak tek tıkla yeni içerik üretebilir, " +
            "yayın akışını yönetebilir veya sistem durumunu denetleyebilirsiniz.",
            kontrolMerkeziMenusu()
          );
          return new Response("OK");
        }

        if (data === "panel_sistem") {
          await cevapVer("🔧 Sistem & Diğer");
          await mesajiGuncelle(
            "🔧 <b>EDM YAPI & GAYRİMENKUL // SİSTEM & DİĞER</b>\n\n" +
            "Daha seyrek kullanılan formatları buradan üretebilir, " +
            "mod, duraklatma, sağlık, kota ve havuz kontrollerini yönetebilirsiniz.",
            kontrolSistemMenusu()
          );
          return new Response("OK");
        }

        if (data === "duraklat_menu") {
          await cevapVer();
          await mesajiGuncelle(
            "⏸️ <b>OTOMATİK AKIŞI DURAKLAT</b>\n\n" +
            "Lütfen duraklatmak istediğiniz süreyi seçin:",
            duraklatmaMenusu()
          );
          return new Response("OK");
        }

        if (data.startsWith("duraklat:")) {
          const saat = data.split(":")[1];
          await cevapVer("Bot duraklatıldı");
          const sureMetni = saat === "0" ? "Süresiz" : `${saat} saat boyunca`;
          await mesajiGuncelle(
            `⏸️ <b>BOT DURAKLATILDI (${sureMetni})</b>\n\n` +
            "Otomatik paylaşımlar durduruldu. İstediğiniz zaman 'Devam Ettir' ile başlatabilirsiniz.",
            { inline_keyboard: [[{ text: "▶️ Devam Ettir", callback_data: "devam_et" }, { text: "← Kontrol Paneli", callback_data: "panel" }]] }
          );
          await tetikle(env, chatId, "bot_yonetim", { eylem: "duraklat", saat: parseInt(saat, 10) });
          return new Response("OK");
        }

        if (data === "devam_et") {
          await cevapVer("Bot tekrar aktif");
          await mesajiGuncelle(
            "🟢 <b>OTOMATİK AKIŞ AKTİF EDİLDİ</b>\n\n" +
            "Otomatik paylaşımlar belirlenen günlerde sabah 10:00'da onaya sunulacaktır.",
            kontrolMerkeziMenusu()
          );
          await tetikle(env, chatId, "bot_yonetim", { eylem: "devam_et" });
          return new Response("OK");
        }

        if (data === "hatirlat_tetikle") {
          await cevapVer("Onaylar taranıyor");
          await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ chat_id: chatId, text: "⏰ Bekleyen onaylar taranıyor, onay bekleyen varsa hatırlatılacak..." }),
          });
          await tetikle(env, chatId, "hatirlat", { zorla: true });
          return new Response("OK");
        }

        // Önceki sürüm burada sabit "%100 sağlıklı çalışıyor" metni basıyordu —
        // metrikler sıfır yazarken ve CI kırmızıyken bile. Durum mesajı takvimi
        // anlatır; sağlık ve havuz gerçek veriden, Actions üzerinden gelir.
        if (data === "durum") {
          await cevapVer();
          await mesajiGuncelle(durumMetni(), {
            inline_keyboard: [[
              { text: "🩺 Canlı Sağlık Raporu", callback_data: "saglik_testi" },
              { text: "← Kontrol Paneli", callback_data: "panel" },
            ]],
          });
          return new Response("OK");
        }

        if (data === "saglik_testi") {
          await cevapVer("Rapor hazırlanıyor");
          await sohbeteGonder(env, chatId, SAGLIK_BEKLEME_METNI);
          await tetikle(env, chatId, "rapor", { kategori: "menu" });
          return new Response("OK");
        }

        if (data === "havuz_durum") {
          await cevapVer("Havuz sayılıyor");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "havuz" });
          return new Response("OK");
        }

        if (data === "planlar" || data === "planlar_tazele") {
          await cevapVer("Planlar taranıyor...");
          const res = await planlariListele(env);
          await mesajiGuncelle(res.metin, { inline_keyboard: res.klavye });
          return new Response("OK");
        }

        if (data === "komut_guncelle" || data === "komutlar_menu") {
          await cevapVer("Komutlar kaydediliyor...");
          const ok = await telegramKomutlariniKaydet(env, chatId);
          if (ok) {
            await mesajiGuncelle(
              "✅ <b>Telegram Komut Menüsü Başarıyla Güncellendi!</b>\n\n" +
              "Telegram'da mesaj yazma çubuğundaki <b>[/]</b> butonuna bastığınızda tüm güncel EDM komutları açıklamalarıyla listelenecektir.",
              { inline_keyboard: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]] }
            );
          } else {
            await mesajiGuncelle(
              "⚠️ <b>Telegram komut menüsü güncellenemedi.</b> Lütfen bot token'ını ve bağlantıyı kontrol edin.",
              { inline_keyboard: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]] }
            );
          }
          return new Response("OK");
        }

        if (data === "ayar" || data === "ayar_menu") {
          await cevapVer();
          const mevcutAyarlar = await ayarlariOku(env);
          await mesajiGuncelle(
            "⚙️ <b>EDM ÇALIŞMA VE YAYIN AYARLARI</b>\n\n" +
            "Aşağıdaki ayarları tek tıkla canlı olarak açıp kapatabilirsiniz:",
            ayarMenusu(mevcutAyarlar)
          );
          return new Response("OK");
        }

        if (data === "mod_degistir") {
          const mevcutAyarlar = await ayarlariOku(env);
          const yeniOto = !mevcutAyarlar.oto_yayin;
          await ayariYaz(env, "oto_yayin", yeniOto);
          await cevapVer(yeniOto ? "🤖 Tam Otomatik moda geçildi" : "👤 Yarı Otomatik (Onaylı) moda geçildi");
          const modAciklama = yeniOto
            ? "🤖 <b>Çalışma Modu: TAM OTOMATİK</b>\nZamanlanmış içerikler (10:00 Gönderi · 19:00 Reels [3 günde bir] · 20:30 Sözlük [6 günde bir]) denetimden temiz geçerse doğrudan yayınlanır; görseller, açıklama ve MP4 video gruba da düşer."
            : "👤 <b>Çalışma Modu: YARI OTOMATİK (ONAYLI)</b>\nZamanlanmış içerikler doğrudan yayınlanmaz; albüm ve butonlu onay kartı olarak gruba düşer, sizin onayınızla yayınlanır.";
          await mesajiGuncelle(
            `🏢 <b>EDM YAPI & GAYRİMENKUL // KONTROL MERKEZİ</b>\n\n${modAciklama}`,
            kontrolMerkeziMenusu()
          );
          await tetikle(env, chatId, "bot_yonetim", { eylem: "ayar_degistir", anahtar: "oto_yayin", deger: String(yeniOto) });
          return new Response("OK");
        }

        if (data.startsWith("ayarsec:")) {
          const [_, key, val] = data.split(":");
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          let yeniAcik = val === "true";
          for (let row of klavye) {
            for (let btn of row) {
              if (btn.callback_data?.startsWith(`ayarsec:${key}:`)) {
                yeniAcik = !btn.text.includes("✅");
              }
            }
          }
          const guncelAyarlar = await ayariYaz(env, key, yeniAcik);
          await cevapVer(key === "oto_yayin"
            ? (yeniAcik ? "🤖 Tam Otomatik moda geçildi" : "👤 Yarı Otomatik moda geçildi")
            : "Ayar güncellendi");
          await butonlariGuncelle(ayarMenusu(guncelAyarlar));
          await tetikle(env, chatId, "bot_yonetim", { eylem: "ayar_degistir", anahtar: key, deger: String(yeniAcik) });
          return new Response("OK");
        }

        if (data === "sonpostlar") {
          await cevapVer("Son postlar getiriliyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "sonpostlar", mesaj_id: messageId });
          return new Response("OK");
        }

        if (data.startsWith("incele:")) {
          const refId = data.split(":")[1];
          await cevapVer("İçerik inceleniyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "incele", id: refId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data.startsWith("yayin_kontrol:")) {
          const refId = data.split(":")[1];
          await cevapVer("Yayın kontrol ediliyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "yayin_kontrol", id: refId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data.startsWith("kurtar:")) {
          const refId = data.split(":")[1];
          await cevapVer("Aktif kanallar için kurtarılıyor...");
          await mesajiGuncelle(`🚀 <b>İçerik #${refId}</b> aktif kanallar için kurtarılıyor ve yayınlanıyor...`);
          await tetikle(env, chatId, "yayinla", { hedef: "kurtar", id: refId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data.startsWith("retry_kanal:")) {
          const [_, kanal, refId] = data.split(":");
          await cevapVer(`${kanal.toUpperCase()} için tekrar deneniyor...`);
          await mesajiGuncelle(`🔄 <b>İçerik #${refId}</b> için <b>${kanal.toUpperCase()}</b> yayını tekrarlanıyor...`);
          await tetikle(env, chatId, "yayinla", { hedef: kanal, id: refId, mesaj_id: messageId });
          return new Response("OK");
        }

        // Ham hata metni artık repodaki dosyadan değil DB'den (hata_kayitlari) okunur: eski yol data/son_hata.txt'yi
        // GitHub'dan çekiyordu, dosya .gitignore'da olduğu için HİÇ bulunamıyordu (2026-10-12). DB'ye Actions erişir,
        // Worker erişmez; bu yüzden diğer yönetim düğmeleri gibi bot_yonetim üzerinden gider (birkaç sn gecikir).
        if (data === "hata_ayrinti" || data === "hata:ayrinti") {
          await cevapVer("Hata detayı getiriliyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "hata_ayrinti" });
          return new Response("OK");
        }

        // C. HIZLI İÇERİK ÜRETİMİ
        if (data.startsWith("hizli_uret:")) {
          const format = data.split(":")[1];
          await cevapVer("İçerik üretimi başlatıldı");
          const panelGeri = { inline_keyboard: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]] };
          if (format === "reels") {
            await mesajiGuncelle(`🎬 <b>EDM Reels Videosu</b> hazırlanıyor, videonuz ve metniniz birazdan gruba iletilecek...`, panelGeri);
            await tetikle(env, chatId, "sabah_hazirla", { format_turu: "reels", kaynak: "hizli_uret_reels" });
            return new Response("OK");
          }
          if (format === "rotasyon") {
            await mesajiGuncelle(`⏳ <b>Günün Gönderisi (Bilgilendirici Rotasyon)</b> hazırlanıyor, onayınıza sunulacak...`, panelGeri);
            await tetikle(env, chatId, "sabah_hazirla", { slot: "bilgilendirici", kaynak: "hizli_uret_rotasyon" });
            return new Response("OK");
          }
          if (format === "haber") {
            // Haber artık içerik üretmez, ÖNERİ düşürür (2026-09-24): içerik günde bir,
            // haber ondan bağımsız; hangisinin içeriğe çevrileceğine insan karar verir.
            await mesajiGuncelle(`🌐 <b>Taze emlak haberleri</b> taranıyor; öneriler tarihleriyle birazdan düşecek...`, panelGeri);
            await tetikle(env, chatId, "haber_oneri", { kaynak: "hizli_uret_haber" });
            return new Response("OK");
          }
          await mesajiGuncelle(`⏳ <b>${format.toUpperCase()}</b> formatında içerik hazırlanıyor, onayınıza sunulacak...`, panelGeri);
          await tetikle(env, chatId, "sabah_hazirla", { format_turu: format, kaynak: "hizli_uret_butonu" });
          return new Response("OK");
        }

        if (data === "populer_tara") {
          await cevapVer("Popüler haberler taranıyor...");
          await mesajiGuncelle("🔥 <b>Sosyal Medya Etkileşimi Yüksek Popüler Haberler Taranıyor...</b>", { inline_keyboard: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]] });
          await tetikle(env, chatId, "haber_saatlik", { populer: true, kaynak: "panel_populer" });
          return new Response("OK");
        }

        if (data === "bulten_derle") {
          await cevapVer("Kahve bülteni derleniyor...");
          await mesajiGuncelle("☕ <b>Taze Haberlerden Kahve Bülteni Derleniyor...</b>", { inline_keyboard: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]] });
          await tetikle(env, chatId, "haber_saatlik", { bulten: true, kaynak: "panel_bulten" });
          return new Response("OK");
        }

        if (data === "altmenu_ac") {
          await cevapVer("Alt hızlı menü açıldı");
          await sohbeteGonder(
            env,
            chatId,
            "⌨️ <b>EDM Hızlı Erişim Menüsü Açıldı</b>\n<i>Alttaki kutucuklarla tek tıkla Son Dakika, Popüler Haberler, Sözlük ve Panel'e ulaşabilirsiniz.</i>",
            KALICI_ALT_MENU,
          );
          return new Response("OK");
        }

        if (data === "oto_link_uret") {
          const msgTxt = cb.message?.text || "";
          const m = msgTxt.match(/https?:\/\/[^\s<>"]+/i);
          if (!m) {
            await cevapVer("Link okunamadı");
            return new Response("OK");
          }
          await cevapVer("Linkten içerik hazırlanıyor...");
          await mesajiGuncelle(`🌐 <b>Linkten İçerik Hazırlanıyor...</b>\n<code>${htmlKacis(m[0].slice(0, 80))}</code>`);
          await tetikle(env, chatId, "ozel_uret", { tur: "link", url: m[0] });
          return new Response("OK");
        }

        if (data.startsWith("oto_foto_uret:")) {
          const srcMsgId = data.split(":")[1] || "";
          let fileId = "";
          let cap = "";
          if (env.PLANLAR && srcMsgId) {
            try {
              const ham = await env.PLANLAR.get(`foto:${chatId}:${srcMsgId}`);
              if (ham) {
                const parsed = JSON.parse(ham);
                fileId = parsed.file_id || "";
                cap = parsed.caption || "";
                await env.PLANLAR.delete(`foto:${chatId}:${srcMsgId}`);
              }
            } catch (_) {}
          }
          if (!cap) {
            const raw = cb.message?.text || "";
            const parca = raw.split("\n\n").slice(1, -1).join("\n\n").trim();
            cap = parca || raw;
          }
          await cevapVer("Fotoğraflı içerik hazırlanıyor...");
          await mesajiGuncelle(`📸 <b>Fotoğraflı İçerik Hazırlanıyor...</b>\n<i>${htmlKacis(cap.slice(0, 100))}</i>`);
          await tetikle(env, chatId, "ozel_uret", { tur: "foto", file_id: fileId, metin: cap });
          return new Response("OK");
        }

        // C2. HABER ÖNERİSİ DÜĞMELERİ
        if (data === "noop") {
          await cevapVer("");
          return new Response("OK");
        }
        if (data.startsWith("haber_uret:")) {
          const haberId = data.split(":")[1];
          if (!/^\d+$/.test(haberId)) {
            await cevapVer("Geçersiz haber");
            return new Response("OK");
          }
          await cevapVer("İçerik hazırlanıyor");
          await butonlariGuncelle([[{ text: "⏳ İçeriğe çevriliyor…", callback_data: "noop" }]]);
          await tetikle(env, chatId, "haber_uret", { haber_id: haberId });
          return new Response("OK");
        }
        if (data.startsWith("haber_gec:")) {
          // Yalnızca düğmeler kalkar: kayıt zaten 'onerildi', bir daha önerilmez.
          // Bunun için bir Actions koşusu harcamaya gerek yok.
          await cevapVer("Geçildi");
          await butonlariGuncelle([[{ text: "✖ Geçildi", callback_data: "noop" }]]);
          return new Response("OK");
        }

        // C3. ÇOKLU HABER ÖNERİSİ — Instabot'un öneri taslağı (2026-09-26)
        // "sec:ID" bir başlığı işaretler/işareti kaldırır: GitHub'a GİTMEZ, Worker
        // düğmeleri doğrudan düzenler. Her seçimde Actions uyandırmak dakikalar sürerdi.
        // "hazirla_secilenler" işaretlilerin hepsini TEK dispatch ile gönderir; id'ler
        // düğmelerin callback_data'sından okunur, metinden değil.
        if (/^sec:\d{1,8}$/.test(data)) {
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          let secili = 0;
          const yeni = klavye.map((satir) => satir.map((btn) => {
            const kopya = { ...btn };
            if (kopya.callback_data === data) {
              kopya.text = kopya.text.startsWith("✅") ? kopya.text.slice(1) : "✅" + kopya.text;
            }
            if (/^sec:\d{1,8}$/.test(String(kopya.callback_data || "")) && String(kopya.text || "").startsWith("✅")) {
              secili += 1;
            }
            return kopya;
          }));
          for (const satir of yeni) {
            for (const btn of satir) {
              if (btn.callback_data === "hazirla_secilenler") btn.text = `▶️ Hazırla (${secili})`;
            }
          }
          await butonlariGuncelle(yeni);
          await cevapVer("");
          return new Response("OK");
        }
        if (data === "hazirla_secilenler") {
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          const idler = klavye.flat()
            .filter((b) => /^sec:\d{1,8}$/.test(String(b.callback_data || "")) && String(b.text || "").startsWith("✅"))
            .map((b) => b.callback_data.slice(4));
          if (idler.length === 0) {
            await cevapVer("Önce en az bir haber seç");
            return new Response("OK");
          }
          await cevapVer(`${idler.length} haber içeriğe çevriliyor`);
          await butonlariGuncelle([[{ text: `⏳ ${idler.length} haber sırayla içeriğe çevriliyor…`, callback_data: "noop" }]]);
          await tetikle(env, chatId, "haber_uret", { haber_id: idler.join(",") });
          return new Response("OK");
        }
        if (data === "oneri_gec") {
          // Kayıtlar zaten 'onerildi': bir daha önerilmez, Actions koşusu gerekmez
          await cevapVer("Geçildi");
          await butonlariGuncelle([[{ text: "✖ Bu turda haber seçilmedi", callback_data: "noop" }]]);
          return new Response("OK");
        }
        if (data === "oneri_baska" || data.startsWith("oneri_baska:")) {
          const parts = data.split(":");
          const offset = parseInt(parts[1] || "5", 10) || 5;
          await cevapVer("Yeni haber adayları taranıyor…");
          await butonlariGuncelle([[{ text: "🔄 Yeni adaylar yükleniyor…", callback_data: "noop" }]]);
          await tetikle(env, chatId, "haber_oneri", { offset: offset, elle: true });
          return new Response("OK");
        }

        // D. MENÜ GEZİNMELERİ (ANINDA WORKER TARAFINDAN YÖNETİLİR)
        if (
          data.startsWith("yayin_menu:") || data.startsWith("yayin_geri:") ||
          data.startsWith("foto_menu:") || data.startsWith("foto_geri:") ||
          data.startsWith("metin_menu:") || data.startsWith("metin_geri:") ||
          data.startsWith("slayt_menu:") || data.startsWith("geri:") ||
          data.startsWith("format_menu:") || data.startsWith("onay_menu_don:") ||
          data.startsWith("slayt:") || data.startsWith("ses_menu:") || data.startsWith("ses_zaman:") ||
          data.startsWith("cope_menu:")
        ) {
          const parts = data.split(":");
          const kok = parts[0];
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          let adet = 2;
          let kStr = "";
          if (kok === "ses_zaman") {
            adet = parseInt(parts[2] || "2", 10) || 2;
            kStr = parts[3] || "";
          } else if (kok === "slayt") {
            adet = parseInt(parts[2] || "2", 10) || 2;
            kStr = parts[3] || "";
          } else {
            const rawAdet = parseInt(parts[1] || "2", 10) || 2;
            // Eski mesajlarda onay_menu_don:<ref_id> geliyordu; >10 ise içerik ID'sidir, güvenli 2'ye düşür
            adet = (kok === "onay_menu_don" && rawAdet > 10) ? 2 : Math.min(Math.max(rawAdet, 1), 10);
            kStr = parts[2] || "";
          }
          const seciliKanallar = kStr ? kanallariCoz(kStr) : seciliKanallariCikar(klavye);

          let yeniMenu;
          if (kok === "slayt") {
            const sira = parseInt(parts[1] || "1", 10) || 1;
            yeniMenu = slaytIslemMenusu(sira, adet, seciliKanallar);
          } else if (kok === "yayin_menu") {
            yeniMenu = yayinZamaniMenusu(adet, seciliKanallar);
          } else if (kok === "cope_menu") {
            yeniMenu = copeSebepMenusu(adet, seciliKanallar);
          } else if (kok === "ses_menu") {
            yeniMenu = sesMenusu(adet, seciliKanallar);
          } else if (kok === "ses_zaman") {
            yeniMenu = sesliYayinZamaniMenusu(parts[1] === "muziksiz" ? "muziksiz" : "muzikli", adet, seciliKanallar);
          } else if (kok === "foto_menu") {
            yeniMenu = fotoMenusu(adet, seciliKanallar);
          } else if (kok === "metin_menu") {
            yeniMenu = metinMenusu(adet, seciliKanallar);
          } else if (kok === "slayt_menu" || kok === "format_menu") {
            yeniMenu = slaytSecimMenusu(adet, seciliKanallar);
          } else {
            yeniMenu = anaMenu(adet, seciliKanallar);
          }
          await butonlariGuncelle(yeniMenu);
          await cevapVer();
          return new Response("OK");
        }

        // E. YAYINLA AKSİYONU
        if (data === "yayinla" || data.startsWith("yayinla_sonra:") || data.startsWith("onayla:") ||
            data.startsWith("yayinla_ses:") || data.startsWith("yayinla_ses_sonra:")) {
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          const secili = seciliKanallariCikar(klavye);
          const sesli = data.startsWith("yayinla_ses");
          const sesModu = sesli ? data.split(":")[1] : null;

          // Sıfır kanal seçimi koruması
          if (secili && secili.length === 0 && !data.startsWith("onayla:")) {
            await cevapVer("⚠️ En az bir yayın kanalı seçmelisin!");
            return new Response("OK");
          }
          if (sesli && !["muzikli", "muziksiz"].includes(sesModu)) {
            await cevapVer("Geçersiz seçim");
            return new Response("OK");
          }
          // Seslendirme yalnızca videoya uygulanır: video kanalı yoksa sesli yayın anlamsız
          if (sesli && !secili.some((k) => ["reels", "facebook", "youtube", "tiktok"].includes(k))) {
            await cevapVer("🎙️ Sesli yayın için en az bir video kanalı seç (Reels, FB, YT, TT)");
            return new Response("OK");
          }

          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const isStandaloneReels = /GÜNCEL REELS/i.test(msgMetin) || (/REELS/i.test(msgMetin) && !/HABER/i.test(msgMetin));
          let tur = isIlan ? "ilan" : (isStandaloneReels ? "reels" : "haber");
          let hedef = secili.join(",") + (sesli ? `,ses_${sesModu}` : "");
          let icerikId = "";

          if (data.startsWith("onayla:")) {
            // Örn: onayla:ilan:hepsi:123 veya onayla:123
            const parts = data.split(":");
            if (parts.length >= 4) {
              tur = parts[1];
              hedef = parts[2] === "hepsi" ? "hepsi" : parts[2];
              icerikId = parts[3];
            } else if (parts.length === 2 && parts[1]) {
              icerikId = parts[1];
            }
          }

          if (!icerikId) {
            icerikId = icerikIdBul();
          }

          const gecikme = data.startsWith("yayinla_sonra:") ? data.split(":")[1]
            : (data.startsWith("yayinla_ses_sonra:") ? data.split(":")[2] : null);

          const baslikEtiketi = tur === "reels" ? "Reels Videosu" : (tur === "ilan" ? "İlan Postu" : "İçerik");
          const kanallarStr = hedefKanalEtiketleri(hedef);
          const sesSatiri = sesli
            ? `\n\n🎙️ <b>Seslendirme:</b> ${sesModu === "muzikli" ? "fon müzikli" : "fon müziksiz"} (video kanallarında)`
            : "";

          // PLANLI YAYIN (2026-09-26). Eskiden gecikme GitHub'a HİÇ iletilmiyordu: mesaj
          // "30 dakika sonra" deyip yayını hemen yapıyordu. GitHub'da "N dakika sonra çalış"
          // yok; plan KV'ye yazılır ve 10 dakikalık Cloudflare cron'u (scheduled) vakti
          // gelince yayını tetikler. GitHub şimdi uyandırılmaz. Instabot'un deseni.
          if (gecikme) {
            const dakika = parseInt(gecikme, 10);
            // Tam kalıp: "yayinla_sonra:30:30" gibi bozuk girdi ikinci parçası yok sayılarak planlanmasın
            const kalip = sesli ? /^yayinla_ses_sonra:(?:muzikli|muziksiz):\d{1,3}$/ : /^yayinla_sonra:\d{1,3}$/;
            if (!kalip.test(data) || !PLAN_SURELERI.includes(dakika)) {
              await cevapVer("Geçersiz süre");
              return new Response("OK");
            }
            if (!env.PLANLAR) {
              await cevapVer("⚠️ Planlama şu an kullanılamıyor; '▶️ Şimdi' ile yayınlayın");
              return new Response("OK");
            }
            const an = new Date(Date.now() + dakika * 60000);
            const plan = {
              an: an.toISOString(),
              sohbet: chatId,
              adet: menuAdedi(klavye),
              secili,
              metin: cb.message?.text || "",
              payload: { tur, hedef, id: icerikId, mesaj_id: messageId },
            };
            try {
              await env.PLANLAR.put(`plan:${messageId}`, JSON.stringify(plan),
                { expirationTtl: dakika * 60 + PLAN_AZAMI_GECIKME_SN + 3600 });
            } catch (e) {
              await cevapVer("⚠️ Plan kaydedilemedi; '▶️ Şimdi' ile yayınlayın");
              return new Response("OK");
            }
            // Zaman içeriğe de yazılır: hatırlatıcı plan bekleyene "onay bekliyor" kartı atıp
            // bu mesajı (ve "Planı iptal et" düğmesini) silmesin. Yayını bu dispatch YAPMAZ.
            await tetikle(env, chatId, "yayinla", { tur, id: icerikId, hedef: "planla", an: an.toISOString() });
            await cevapVer(`⏰ TR ${trSaati(an)} için planlandı`);
            await mesajiGuncelle(
              `⏰ <b>${baslikEtiketi} Planlandı — TR ${trSaati(an)}</b>\n\n` +
              `İçerik <b>${dakika < 60 ? `${dakika} dakika` : `${dakika / 60} saat`} sonra</b> yayına alınacak ` +
              `(kontrol 10 dakikada bir: en geç TR ${trSaati(new Date(an.getTime() + 10 * 60000))}).\n\n` +
              `📡 <b>Hedef Kanallar:</b>\n${kanallarStr}${sesSatiri}`,
              { inline_keyboard: [[{ text: "⏹ Planı iptal et", callback_data: "plan_iptal" }]] },
            );
            return new Response("OK");
          }

          if (env.PLANLAR) {
            try {
              await env.PLANLAR.delete(`plan:${messageId}`);
            } catch (_) {}
          }

          await cevapVer("Yayın süreci başlatıldı");
          await mesajiGuncelle(`🚀 <b>${baslikEtiketi} Yayına Alınıyor...</b>\n\nİçerik dağıtım motoru çalıştırıldı, yayın durumu birazdan güncellenecek.\n\n📡 <b>Hedef Kanallar:</b>\n${kanallarStr}${sesSatiri}`);
          await tetikle(env, chatId, "yayinla", {
            tur,
            hedef,
            id: icerikId,
            mesaj_id: messageId,
          });
          return new Response("OK");
        }

        // E2. PLANI İPTAL ET — plan KV'den silinir, onay menüsü seçilen kanallarla geri gelir
        if (data === "plan_iptal" || data.startsWith("plan_iptal:")) {
          const hedefMsgId = data.startsWith("plan_iptal:") ? data.split(":")[1] : messageId;
          const ham = env.PLANLAR ? await env.PLANLAR.get(`plan:${hedefMsgId}`) : null;
          if (!ham) {
            await cevapVer("Bekleyen plan yok — yayınlanmış ya da iptal edilmiş olabilir");
            if (data === "plan_iptal") await butonlariGuncelle([]);
            return new Response("OK");
          }
          await env.PLANLAR.delete(`plan:${hedefMsgId}`);
          let plan = {};
          try { plan = JSON.parse(ham); } catch (_) {}
          await cevapVer("Plan iptal edildi");
          if (plan.payload?.id) {
            await tetikle(env, chatId, "yayinla", { tur: plan.payload.tur, id: plan.payload.id, hedef: "plan_iptal" });
          }
          if (data.startsWith("plan_iptal:")) {
            await mesajiGuncelle(`⏹ <b>#${plan.payload?.id || hedefMsgId} Nolu İçeriğin Planı İptal Edildi</b>\n\nİçerik onay bekliyor durumuna alındı.`);
          } else {
            await mesajiGuncelle(
              `⏹ <b>Yayın planı iptal edildi</b> — içerik onay bekliyor.\n\n${htmlKacis(plan.metin || "")}`.trim(),
              anaMenu(plan.adet || 2, Array.isArray(plan.secili) ? plan.secili : undefined),
            );
          }
          return new Response("OK");
        }

        // E2b. SAATLİK OTO-PLANLI HABER YAYININI İPTAL ET (SQLite planlanan_yayin temizlenir)
        if (data.startsWith("oto_plan_iptal:")) {
          const hid = data.split(":")[1];
          if (!/^\d{1,8}$/.test(hid || "")) {
            await cevapVer("Geçersiz haber numarası");
            return new Response("OK");
          }
          await cevapVer("Oto yayın planı iptal edildi");
          await tetikle(env, chatId, "yayinla", { tur: "haber", id: hid, hedef: "plan_iptal", mesaj_id: messageId });
          await mesajiGuncelle(`⏹ <b>#${hid} Nolu Otomatik Yayın İptal Edildi</b>\n\nİçerik onay bekliyor durumuna alındı.`);
          return new Response("OK");
        }

        // E3. PLANLANAN İÇERİĞİ BEKLETMEDEN HEMEN YAYINLA
        if (data.startsWith("plan_hemen:")) {
          const hedefMsgId = data.split(":")[1];
          const ham = env.PLANLAR ? await env.PLANLAR.get(`plan:${hedefMsgId}`) : null;
          if (!ham) {
            await cevapVer("Bekleyen plan bulunamadı");
            return new Response("OK");
          }
          let plan = {};
          try { plan = JSON.parse(ham); } catch (_) {}
          await env.PLANLAR.delete(`plan:${hedefMsgId}`);
          await cevapVer("Plan hemen yayına alındı");
          await mesajiGuncelle(`🚀 <b>İçerik #${plan.payload?.id || hedefMsgId} Plan Bekletilmeden Yayına Alınıyor...</b>\n\nİçerik dağıtım motoru çalıştırıldı.`);
          if (plan.payload) {
            await tetikle(env, chatId, "yayinla", { ...plan.payload, planli: "1" });
          }
          return new Response("OK");
        }

        // F. MANUEL PAYLAŞIM PAKETİ (orijinal onay kartını bozmadan yeni mesajla teslim)
        if (data === "manuel_paket" || data.startsWith("manuel_paket:")) {
          const mId = (data.includes(":") ? data.split(":")[1] : "") || icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const tur = isIlan ? "ilan" : "haber";
          await cevapVer("📲 Manuel paket (müzikli video + açıklama) hazırlanıyor...");
          await sohbeteGonder(
            env,
            chatId,
            "📲 <b>Manuel Paylaşım Paketi Hazırlanıyor...</b>\n<i>Fon müzikli 9:16 Reels videosu ve kopyalanabilir açıklama birazdan gruba iletilecek.</i>",
          );
          await tetikle(env, chatId, "yayinla", { tur: tur, id: mId, hedef: "manuel_paket", mesaj_id: messageId });
          return new Response("OK");
        }

        // F2. METİNLERİ GÖR / KANCA ÖNİZLEMESİ
        if (data === "metin_onizle" || data.startsWith("metin_onizle:")) {
          const mId = (data.includes(":") ? data.split(":")[1] : "") || icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const tur = isIlan ? "ilan" : "haber";
          await cevapVer("Platform metinleri hazırlanıyor...");
          await tetikle(env, chatId, "yayinla", { tur: tur, id: mId, hedef: "metin_onizle", mesaj_id: messageId });
          return new Response("OK");
        }

        // --- "İşleniyor" butonuna basılırsa kullanıcıyı bilgilendir ---
        if (data === "isleniyor") {
          await cevapVer("⏳ İşlem devam ediyor, lütfen bekleyin…");
          return new Response("OK");
        }

        // --- Kurtar: Worker onay menüsünü ve butonları (seçili kanallarla) anında geri yükler ---
        if (data.startsWith("kurtar_menu:") || data.startsWith("menu_kurtar:")) {
          const parts = data.split(":");
          const adet = parseInt(parts[1] || "2", 10) || 2;
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          const secili = parts[2] ? kanallariCoz(parts[2]) : seciliKanallariCikar(klavye);
          let temizMetin = (cb.message?.text || cb.message?.caption || "").replace(/^⏳[^\n]*\n\n/, "");
          await mesajiGuncelle(temizMetin || "EDM Günlük Onay Menüsü", anaMenu(adet, secili));
          await cevapVer("✅ Menü geri yüklendi");
          return new Response("OK");
        }

        // G. METİN DÜZENLEME EYLEMLERİ
        if (data === "metin_ozetle" || data === "metin_detaylandir" || data === "metin_yenile" || data.startsWith("metin_eylem:") || data.startsWith("yenile:")) {
          const eylem = data.startsWith("metin_eylem:") ? data.split(":")[1] : (data.startsWith("yenile:") ? "yenile" : data);
          const mId = (data.startsWith("yenile:") && data.split(":").length > 2 ? data.split(":")[2] : "") || icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const tur = isIlan ? "ilan" : "haber";
          const etiket = eylemEtiketi(eylem);
          await cevapVer(`${etiket} hazırlanıyor...`);
          await mesajiGuncelle(
            `✍️ <b>Metin Düzenleniyor: ${etiket}</b>\n\nYapay zeka metni yeniden işliyor, lütfen bekleyin...`,
            islemKlavyesi(`⏳ ${etiket} İşleniyor…`, cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "yayinla", { tur: tur, hedef: eylem, id: mId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data === "metin_sablon") {
          await cevapVer();
          const sablonMetni = (
            "✍️ <b>ELLE METİN & BAŞLIK DÜZENLEME REHBERİ</b>\n\n" +
            "İçerik metnini veya slayt başlıklarını elle değiştirmek için, <b>onay kartı mesajını yanıtlayarak (Reply)</b> aşağıdaki kalıplardan birini gönderebilirsiniz:\n\n" +
            "<b>1. Yalnızca Manşeti Değiştirmek:</b>\n" +
            "<code>başlık: Yeni Çarpıcı Manşet Metniniz</code>\n\n" +
            "<b>2. Belirli Bir Slaytın Başlığını Değiştirmek:</b>\n" +
            "<code>1: Yeni Slayt Başlığı</code>\n" +
            "<code>2: İkinci Slayt İçin Yeni Başlık</code>\n\n" +
            "<b>3. Başlık ve Açıklamayı Birlikte Değiştirmek:</b>\n" +
            "<code>1: Yeni Başlık | Yeni detay veya açıklama metni</code>\n\n" +
            "<i>💡 İpucu: Yukarıdaki kod bloklarına dokunarak kopyalayabilir ve onay kartını yanıtlayarak yapıştırabilirsiniz. Slaytlar otomatik yeniden çizilir.</i>"
          );
          await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              chat_id: chatId,
              text: sablonMetni,
              parse_mode: "HTML",
            }),
          });
          return new Response("OK");
        }

        // H. FOTOĞRAF EYLEMLERİ
        if (data.startsWith("gorsel_sec:")) {
          const parts = data.split(":");
          const adayNo = parts[1];
          const fId = parts.length > 3 ? parts[3] : (parts.length > 2 ? parts[2] : icerikIdBul());
          await cevapVer(`${adayNo}. aday uygulanıyor...`);
          await mesajiGuncelle(
            `🎨 <b>${adayNo}. Görsel Adayı Seçildi</b>\n\nİçeriğe uygulanıyor ve slaytlar yeniden çiziliyor...`,
            islemKlavyesi("⏳ Görsel Uygulanıyor…", cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "yayinla", { hedef: `gorsel_sec:${adayNo}`, id: fId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data === "foto_adaylar" || data.startsWith("foto_adaylar:")) {
          const fId = (data.includes(":") ? data.split(":")[1] : "") || icerikIdBul();
          await cevapVer("3 aday hazırlanıyor...");
          await mesajiGuncelle(
            `✨ <b>3 Alternatif Görsel Adayı Hazırlanıyor...</b>\n\nBirazdan albüm olarak sunulacak, dilediğinizi tek tıkla seçebileceksiniz.`,
            islemKlavyesi("⏳ Adaylar Hazırlanıyor…", cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "yayinla", { hedef: "foto_adaylar", id: fId, mesaj_id: messageId });
          return new Response("OK");
        }

        if (data === "foto_gercek" || data === "foto_stok" || data === "foto_ai" || data === "foto_editoryal" || data === "foto_ilk" || data.startsWith("foto_odak:") || data.startsWith("foto_eylem:")) {
          const eylem = data.startsWith("foto_eylem:") ? data.split(":")[1] : data;
          const fId = icerikIdBul();
          const etiket = eylemEtiketi(eylem);
          await cevapVer(`${etiket} uygulanıyor...`);
          await mesajiGuncelle(
            `🖼️ <b>Görsel Güncelleniyor: ${etiket}</b>\n\nSeçilen görsel stiline göre slaytlar yeniden çiziliyor...`,
            islemKlavyesi("⏳ Görsel Hazırlanıyor…", cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "yayinla", { hedef: eylem, id: fId, mesaj_id: messageId });
          return new Response("OK");
        }

        // I. FORMAT DÖNÜŞTÜRME
        if (data.startsWith("format_uygula:")) {
          const parts = data.split(":");
          const format = parts[1];
          const fmtId = (parts.length > 2 ? parts[2] : "") || icerikIdBul();
          const fEtiket = formatEtiketi(format);
          await cevapVer(`${fEtiket} formatına dönüştürülüyor...`);
          await mesajiGuncelle(
            `🎨 <b>Format Dönüştürülüyor: ${fEtiket}</b>\n\nİçerik yeni şablon ve tasarım kurallarına göre yeniden derleniyor...`,
            islemKlavyesi("⏳ Format Çiziliyor…", cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "format_donustur", { format_turu: format, id: fmtId, haber_id: fmtId, mesaj_id: messageId });
          return new Response("OK");
        }

        // J. ERTELEME (eski akış kalıntısı; kurtar_menu seçili kanalları korur)
        if (data === "ertele" || data.startsWith("ertele:")) {
          const ertId = icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const tur = isIlan ? "ilan" : "haber";
          const klavye = cb.message?.reply_markup?.inline_keyboard || [];
          const kurtarAdet = menuAdedi(klavye);
          const kurtarK = kanallariKodla(seciliKanallariCikar(klavye));
          const kurtarCb = kurtarK ? `kurtar_menu:${kurtarAdet}:${kurtarK}` : `kurtar_menu:${kurtarAdet}`;
          await cevapVer("Yayın 1 saat ertelendi");
          await mesajiGuncelle(
            `⏰ <b>Yayın 1 Saat Ertelendi</b>\n\n` +
            `İçerik onay kuyruğunda korunmaktadır; yayınlanmazsa 1 gün sonunda havuza döner.`,
            {
              inline_keyboard: [
                [{ text: "↩️ Onay Menüsünü Göster", callback_data: kurtarCb }],
              ],
            }
          );
          await tetikle(env, chatId, "yayinla", { tur: tur, hedef: "ertele", id: ertId, mesaj_id: messageId });
          return new Response("OK");
        }

        // K. İPTAL / ATLA (HAVUZA DÖNER)
        if (data === "iptal" || data.startsWith("reddet:")) {
          await cevapVer("İçerik atlandı");
          await mesajiGuncelle(
            `❌ <b>Bu İçerik Atlandı</b>\n\n<i>Taslak kapatıldı. Konu bankasından gelen bir içerikse havuza iade edilip sıradaki hazırlanır.</i>`,
            { inline_keyboard: [[{ text: "🎛 Kontrol Paneli", callback_data: "panel" }]] }
          );
          let tur = "haber";
          let refId = "";
          if (data.startsWith("reddet:")) {
            const parts = data.split(":");
            if (parts.length >= 3) {
              tur = parts[1];
              refId = parts[2];
            } else if (parts.length === 2) {
              refId = parts[1];
            }
          }
          if (!refId) refId = icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          if (/PORTFÖY|İLAN/i.test(msgMetin)) tur = "ilan";
          await tetikle(env, chatId, "yayinla", { tur, id: refId, hedef: "iptal", mesaj_id: messageId });
          return new Response("OK");
        }

        // L. ÇÖPE AT (TASLAK ÇÖPE ATILIR, KULLANICI İSTEĞİYLE KONU KİLİTLENMEZ; SEBEP VARSA RED GÜNLÜĞÜNE YAZILIR)
        if (data === "cope_at" || data.startsWith("cope_at:") || data.startsWith("cope_neden:")) {
          const neden = data.startsWith("cope_neden:") ? data.split(":")[1] : "";
          const copId = (!data.startsWith("cope_neden:") && data.includes(":") ? data.split(":")[1] : "") || icerikIdBul();
          const msgMetin = cb.message?.text || cb.message?.caption || "";
          const isIlan = /PORTFÖY|İLAN/i.test(msgMetin);
          const tur = isIlan ? "ilan" : "haber";
          const hedef = neden ? `cope_neden:${neden}` : "cope_at";
          await cevapVer(neden ? `Taslak çöpe atıldı (${neden})` : "Taslak çöpe atıldı");
          await mesajiGuncelle(
            `🗑️ <b>Taslak Çöpe Atıldı</b>${neden ? ` <i>(${htmlKacis(neden)})</i>` : ""}\n\n<i>İçerik silindi, konu havuza iade edildi.</i>`,
            { inline_keyboard: [[{ text: "🎛 Kontrol Paneli", callback_data: "panel" }]] }
          );
          await tetikle(env, chatId, "yayinla", { tur: tur, hedef: hedef, id: copId, mesaj_id: messageId });
          return new Response("OK");
        }

        // L1. MESAJI SİL (TEKLİ UYARI VEYA DB TAKİPLİ ONAY KARTI/ALBÜMÜ)
        if (data === "uyari_sil") {
          await cevapVer("İptal edildi");
          await mesajiSil(chatId, messageId);
          return new Response("OK");
        }

        if (data === "mesaji_sil" || data.startsWith("mesaji_sil:")) {
          await cevapVer("🗑️ Mesaj ve bağlı slaytlar siliniyor...");
          await mesajiSil(chatId, messageId);
          await tetikle(env, chatId, "bot_yonetim", { eylem: "mesaj_sil", mesaj_id: messageId });
          return new Response("OK");
        }

        // L2. YAYINDAN KALDIR (SOSYAL MEDYA YAYINLARINI GERİ ALMA)

        if (data === "kaldir" || data.startsWith("kaldir:")) {
          let tur = "haber";
          let refId = "";
          const parts = data.split(":");
          if (parts.length === 3) {
            tur = parts[1];
            refId = parts[2];
          } else if (parts.length === 2) {
            if (/^\d+$/.test(parts[1])) {
              refId = parts[1];
            } else {
              tur = parts[1];
            }
          }
          if (!refId) refId = icerikIdBul();
          if (!/^\d+$/.test(refId)) {
            await cevapVer("İçerik numarası bulunamadı");
            return new Response("OK");
          }
          // Geri alınamaz işlem: tek dokunuşla değil, ayrı bir onay mesajıyla yürür.
          // Orijinal rapor mesajı ve butonları olduğu gibi kalır.
          await cevapVer("Onay gerekiyor");
          await sohbeteGonder(env, chatId, kaldirmaOnayMetni(refId), kaldirmaOnayMenusu(tur, refId));
          return new Response("OK");
        }

        // L3. KALDIRMA ONAYI — yalnızca onay mesajındaki "Evet" butonu siler
        if (data.startsWith("kaldir_onay:")) {
          const [, tur, refId] = data.split(":");
          if (!/^(haber|reels|ilan)$/.test(tur || "") || !/^\d+$/.test(refId || "")) {
            await cevapVer("Geçersiz istek");
            return new Response("OK");
          }
          await cevapVer("Yayından kaldırma başlatıldı");
          await mesajiGuncelle(`🗑️ <b>İçerik #${refId} yayından kaldırılıyor...</b>\n<i>Facebook ve Threads'ten siliniyor; Instagram için ayrı talimat gelecek.</i>`);
          await tetikle(env, chatId, "yayinla", { tur, id: refId, hedef: "kaldir", mesaj_id: messageId });
          return new Response("OK");
        }

        if (data === "kaldir_vazgec") {
          await cevapVer("Vazgeçildi");
          await mesajiGuncelle("↩️ <b>Kaldırma iptal edildi.</b> İçerik yayında kalmaya devam ediyor.");
          return new Response("OK");
        }

        // M. İLAN İŞLEMLERİ
        if (data.startsWith("ilan_sec:")) {
          const ilanId = data.split(":")[1];
          await cevapVer("İlan içeriği hazırlanıyor...");
          await mesajiGuncelle(`🏡 <b>İlan #${ilanId} Seçildi</b>\n\nÖzel carousel ve açıklama metni derleniyor, birazdan sunulacak...`);
          await tetikle(env, chatId, "hazirla_ilan", { ilan_id: ilanId });
          return new Response("OK");
        }
        if (data === "ilan_menu_yenile") {
          await cevapVer("İlan listesi güncelleniyor...");
          await tetikle(env, chatId, "ilan_menusu", {});
          return new Response("OK");
        }

        // N. SLAYT DETAY VE SIRALAMA EYLEMLERİ
        if (
          data.startsWith("slayt_basa:") || data.startsWith("slayt_yukari:") ||
          data.startsWith("slayt_asagi:") || data.startsWith("slayt_sil:") ||
          data.startsWith("slayt_carpici:") || data.startsWith("slayt_uzat:") ||
          data.startsWith("slayt_kisalt:")
        ) {
          const [eylem, sira] = data.split(":");
          const etiket = eylemEtiketi(eylem);
          await cevapVer(`${sira}. Slayt: ${etiket}`);
          await mesajiGuncelle(
            `⏳ <b>${sira}. Slayt Güncelleniyor: ${etiket}</b>\n\nLütfen bekleyin, slayt parametreleri işleniyor...`,
            islemKlavyesi(`⏳ ${sira}. Slayt: ${etiket}…`, cb.message?.reply_markup?.inline_keyboard || [])
          );
          await tetikle(env, chatId, "slayt_islem", {
            eylem,
            sira: parseInt(sira, 10),
            mesaj_id: messageId,
          });
          return new Response("OK");
        }

        if (data.startsWith("slayt_elle:")) {
          const sira = data.split(":")[1];
          const refId = icerikIdBul();
          const idEk = refId ? ` (#${refId})` : "";
          await cevapVer();
          await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              chat_id: chatId,
              text: `✍️ <b>${sira}. slaytın başlığını düzenlemek için${idEk}</b> bu mesaja yanıt (reply) vererek yeni başlığı yazın:\n\n<code>${sira}: Yeni Başlık Metni</code>\n\n<i>Başlık ve açıklamayı birlikte girmek için:</i>\n<code>${sira}: Yeni Başlık | Yeni Açıklama</code>`,
              parse_mode: "HTML",
            }),
          });
          return new Response("OK");
        }

        // O. YÖNETİM AKSİYONLARI (TEMİZLEME VE KOTA)
        if (data === "tur_temizle") {
          await cevapVer("Onaylar temizleniyor...");
          let durumId = null;
          try {
            const dRes = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ chat_id: chatId, text: "🧹 Askıda bekleyen onaylar taranıp temizleniyor...", parse_mode: "HTML" }),
            });
            const dJson = await dRes.json();
            durumId = dJson?.result?.message_id ?? null;
          } catch (_) {}
          await tetikle(env, chatId, "bot_yonetim", durumId ? { eylem: "tur_temizle", durum_mesaj_id: durumId } : { eylem: "tur_temizle" });
          return new Response("OK");
        }

        if (
          data === "kota_raporu" || data === "kota_goster" || data === "kota_tazele" ||
          data === "rapor_goster" || data === "rapor_tazele" || data === "kota_menu" ||
          data.startsWith("kota_kat:")
        ) {
          let kategori = "menu";
          if (data.startsWith("kota_kat:")) {
            kategori = data.split(":")[1];
          }
          await cevapVer("Kota bilgisi hazırlanıyor...");
          if (messageId) {
            await mesajiGuncelle("🔄 <b>Kota güncelleniyor...</b>\n<i>Bulut, yapay zeka ve sosyal medya kotaları taranıyor...</i>");
          }
          await tetikle(env, chatId, "rapor", { mesaj_id: messageId, kategori: kategori });
          return new Response("OK");
        }
      }

      // =====================================================================
      // 2. YAZILI SLASH KOMUTLARI
      // =====================================================================
      if (update.message?.text) {
        const rawText = update.message.text.trim();
        // Komut = ilk kelime ("@botadi" eki atılmış). Eşleşme HER ZAMAN tam kelimeyle:
        // eski startsWith("sil") kontrolü "Silivri 220 m2 arsa var" mesajını
        // #220'yi silme komutu sayıyordu.
        const kelimeler = rawText.split(/\s+/);
        const komut = (kelimeler[0] || "").split("@")[0].toLowerCase();
        const arguman = kelimeler.slice(1);
        const argumanMetni = rawText.replace(/^\S+\s*/, "");  // satır sonlarını korur
        const text = [komut, ...arguman.map((a) => a.toLowerCase())].join(" ");
        const chatId = update.message.chat?.id;

        const mesajGonder = async (metin, replyMarkup = null) => {
          const body = {
            chat_id: chatId,
            text: metin,
            parse_mode: "HTML",
            disable_web_page_preview: true,
          };
          if (replyMarkup) body.reply_markup = replyMarkup;
          try {
            const res = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(body),
            });
            const veri = await res.json();
            return veri?.result?.message_id ?? null;
          } catch (_) {
            return null;
          }
        };

        const durumlaTetikle = async (olay, metin, payload = {}) => {
          const durumId = await mesajGonder(metin);
          const ek = durumId ? { ...payload, durum_mesaj_id: durumId } : payload;
          await tetikle(env, chatId, olay, ek);
        };

        // --- Kalıcı Alt Hızlı Menü Butonları ---
        if (rawText === "⚡ Son Dakika") {
          await durumlaTetikle(
            "haber_saatlik",
            "⚡ <b>Saatlik akıllı haber taraması başlatıldı...</b>\n<code>[▰▱▱▱] %25 (1/4)</code>",
            { sondakika: true, kaynak: "alt_menu" },
          );
          return new Response("OK");
        }
        if (rawText === "🔥 Popüler Haberler") {
          await durumlaTetikle(
            "haber_saatlik",
            "🔥 <b>Sosyal medya etkileşimi yüksek popüler haberler taranıyor...</b>",
            { populer: true, kaynak: "alt_menu" },
          );
          return new Response("OK");
        }
        if (rawText === "📖 Sözlük") {
          await durumlaTetikle(
            "sabah_hazirla",
            "⏳ <b>EDM Gayrimenkul Sözlüğü</b> içeriği hazırlanıyor...",
            { format_turu: "sozluk", kaynak: "alt_menu" },
          );
          return new Response("OK");
        }
        if (rawText === "✍️ Günün Gönderisi") {
          await durumlaTetikle(
            "sabah_hazirla",
            "⏳ Günün konusu hazırlanıyor ve onayınıza sunulacak...",
            { slot: "bilgilendirici", kaynak: "alt_menu" },
          );
          return new Response("OK");
        }
        if (rawText === "🎛 Kontrol Paneli") {
          await mesajGonder(
            "🏢 <b>EDM YAPI & GAYRİMENKUL // KONTROL MERKEZİ</b>\n\n" +
            "Aşağıdaki butonları kullanarak tek tıkla yeni içerik üretebilir, " +
            "yayın akışını yönetebilir veya sistem durumunu denetleyebilirsiniz.",
            kontrolMerkeziMenusu()
          );
          return new Response("OK");
        }
        if (rawText === "📊 Durum") {
          await mesajGonder(durumMetni(), {
            inline_keyboard: [[
              { text: "🩺 Canlı Sağlık Raporu", callback_data: "saglik_testi" },
              { text: "🎛 Kontrol Paneli", callback_data: "panel" },
            ]],
          });
          return new Response("OK");
        }

        // --- Yanıtlanan Mesajlar (Reply) ---
        if (update.message.reply_to_message) {
          const replyId = update.message.reply_to_message.message_id;
          const userMsgId = update.message.message_id;
          const replyText = rawText.toLowerCase().trim();

          // Reply ile mesaj / onay silme (yalnızca yanıtlanan kart + bağlı albüm DB'den silinir)
          if (replyText === "sil" || replyText === "/sil" || replyText === "iptal" || replyText === "/iptal") {
            await mesajiSil(chatId, userMsgId);
            await mesajiSil(chatId, replyId);
            await tetikle(env, chatId, "bot_yonetim", { eylem: "mesaj_sil", mesaj_id: replyId });
            return new Response("OK");
          }

          // Reply ile sıfırdan yeniden üretme
          if (replyText === "yenile" || replyText === "/yenile" || replyText === "tekrar" || replyText === "/tekrar") {
            await mesajiSil(chatId, userMsgId);
            await mesajGonder("🔄 İçerik sıfırdan yeniden hazırlanıyor, lütfen bekleyin...");
            await tetikle(env, chatId, "yayinla", { hedef: "yenile", mesaj_id: replyId });
            return new Response("OK");
          }

          // Reply ile başlık/metin düzenleme
          if (update.message.reply_to_message?.from?.is_bot && duzenlemeSozdizimiMi(rawText)) {
            const replyMetin = rawText;
            const gonderen = update.message.from ? `${update.message.from.first_name || ""} ${update.message.from.username ? "@" + update.message.from.username : ""}`.trim() : "";
            const replyKaynak = update.message.reply_to_message.text || update.message.reply_to_message.caption || "";
            const idEslesme = replyKaynak.match(/#(\d+)/);
            const replyRefId = idEslesme ? idEslesme[1] : "";

            await durumlaTetikle("metin_duzenle", "✍️ Yeni metin işleniyor, slaytlar yeniden çiziliyor...", {
              mesaj_id: replyId,
              ...(replyRefId ? { id: replyRefId } : {}),
              metin: replyMetin,
              gonderen: gonderen,
            });
            return new Response("OK");
          }
        }


        if (text === "/panel" || text === "/menu" || text === "panel" || text === "menu") {
          await mesajGonder(
            "🏢 <b>EDM YAPI & GAYRİMENKUL // KONTROL MERKEZİ</b>\n\n" +
            "Aşağıdaki butonları kullanarak tek tıkla yeni içerik üretebilir, " +
            "yayın akışını yönetebilir veya sistem durumunu denetleyebilirsiniz.",
            kontrolMerkeziMenusu()
          );
          return new Response("OK");
        }

        if (text === "/durum" || text === "durum") {
          await mesajGonder(durumMetni(), {
            inline_keyboard: [[
              { text: "🩺 Canlı Sağlık Raporu", callback_data: "saglik_testi" },
              { text: "🎛 Kontrol Paneli", callback_data: "panel" },
            ]],
          });
          return new Response("OK");
        }

        if (text === "/hatirlat" || text === "hatirlat") {
          await mesajGonder("⏰ Bekleyen onaylar taranıyor, onay bekleyen varsa hatırlatılacak...");
          await tetikle(env, chatId, "hatirlat", { zorla: true });
          return new Response("OK");
        }

        if (text === "/planlar" || text === "/plan" || text === "planlar" || text === "plan") {
          const res = await planlariListele(env);
          await mesajGonder(res.metin, { inline_keyboard: res.klavye });
          return new Response("OK");
        }

        if (text === "/komutlar" || text === "/komut_guncelle" || text === "/menuguncelle") {
          const ok = await telegramKomutlariniKaydet(env, chatId);
          if (ok) {
            await mesajGonder("✅ <b>Telegram Komut Menüsü Başarıyla Güncellendi!</b>\n\nTelegram'da mesaj yazma kutusundaki <b>[/]</b> butonuna bastığınızda tüm güncel EDM komutları açıklamalarıyla listelenecektir.");
          } else {
            await mesajGonder("⚠️ <b>Telegram komut menüsü güncellenemedi.</b> Lütfen bot token'ını ve bağlantıyı kontrol edin.");
          }
          return new Response("OK");
        }

        // /link <URL> — Web linkinden otorite postu üretir
        if (komut === "/link") {
          const url = argumanMetni.trim();
          if (!url.startsWith("http")) {
            await mesajGonder("⚠️ Lütfen geçerli bir web linki girin:\n<code>/link https://...</code>");
            return new Response("OK");
          }
          await durumlaTetikle("ozel_uret", `🌐 <b>Link taranıyor ve özel içerik hazırlanıyor...</b>\n<code>${url.slice(0, 70)}...</code>`, { tur: "link", url });
          return new Response("OK");
        }

        // /ozel <metin> veya /konu <metin> — Serbest konudan içerik üretir
        if (komut === "/ozel" || komut === "/konu") {
          const metin = argumanMetni.trim();
          if (metin.length < 5) {
            await mesajGonder("⚠️ Lütfen üretmek istediğiniz konuyu yazın:\n<code>/ozel Hisseli tapuda şufa hakkı...</code>");
            return new Response("OK");
          }
          await durumlaTetikle("ozel_uret", `✍️ <b>Özel konu için içerik hazırlanıyor...</b>\n<i>"${metin.slice(0, 100)}..."</i>`, { tur: "ozel", metin });
          return new Response("OK");
        }

        // /temizle — Askıda bekleyen onayları temizler
        if (text === "/temizle") {
          await durumlaTetikle("bot_yonetim", "🧹 Askıda bekleyen onaylar taranıp temizleniyor...", { eylem: "tur_temizle" });
          return new Response("OK");
        }

        // /mesaj_sil [sayi] — Son Telegram onay kartını ve albüm slaytlarını (DB'den) siler
        if (komut === "/mesaj_sil" || komut === "/sil_mesaj") {
          const userMsgId = update.message.message_id;
          await mesajiSil(chatId, userMsgId);
          const sayi = /^\d+$/.test(arguman[0]) ? parseInt(arguman[0], 10) : 1;
          const adet = Math.min(Math.max(sayi, 1), 15);
          await tetikle(env, chatId, "bot_yonetim", { eylem: "son_mesaji_sil", adet: adet });
          return new Response("OK");
        }

        // /yenile, /tekrar — Son onay bekleyen içeriği sıfırdan yeniden üretir
        if (komut === "/yenile" || komut === "yenile" || komut === "/tekrar" || komut === "tekrar") {
          await mesajGonder("🔄 Son içerik sıfırdan yeniden hazırlanıyor, lütfen bekleyin...");
          await tetikle(env, chatId, "yayinla", { hedef: "yenile" });
          return new Response("OK");
        }

        // /kaldir ve /sil — Yayındaki içeriği sosyal medyadan geri alır (yalnızca / ile ve tek ID ile)
        if (komut === "/kaldir" || komut === "/sil") {
          const refId = arguman.length === 1 ? arguman[0] : "";
          if (/^\d+$/.test(refId)) {
            await mesajGonder(kaldirmaOnayMetni(refId), kaldirmaOnayMenusu("haber", refId));
          } else if (komut === "/kaldir") {
            await mesajGonder("⚠️ Lütfen kaldırılacak içerik ID'sini belirtin:\n<code>/kaldir 104</code>");
          }
          return new Response("OK");
        }


        // /rapor, /kullanim, /kota — Detaylı sistem, GitHub Actions ve yapay zeka kota tablosu
        if (["/rapor", "rapor", "/kullanim", "kullanim", "/kota", "kota"].includes(komut)) {
          const parcalar = text.split(/\s+/);
          let kategori = "menu";
          if (parcalar.length > 1) {
            const p = parcalar[1];
            if (p === "1" || p === "bulut" || p === "api") kategori = "1";
            else if (p === "2" || p === "sosyal" || p === "yayin") kategori = "2";
          }
          await mesajGonder("📈 <b>Kota ve Sistem Durumu taranıyor...</b>\nBulut altyapısı, yapay zeka tokenları ve yayın limitleri alınıyor...");
          await tetikle(env, chatId, "rapor", { kategori: kategori });
          return new Response("OK");
        }

        if (text === "/gonderi" || text === "/yeni" || text === "/uret" || text === "/hazirla") {
          await durumlaTetikle("sabah_hazirla", "⏳ Günün konusu hazırlanıyor ve onayınıza sunulacak...", { slot: "bilgilendirici", kaynak: "telegram_komut" });
          return new Response("OK");
        }

        const haberUretMatch = text.match(/^\/(?:haber|haber_uret|haberden)(?:\s+|_)#?(\d+)$/i);
        if (haberUretMatch) {
          const haberId = haberUretMatch[1];
          await durumlaTetikle("haber_uret", `⏳ <b>Haber #${haberId}</b> içeriğe çevriliyor, onay kartı birazdan hazırlanacak...`, { haber_id: haberId });
          return new Response("OK");
        }

        if (komut === "/haber") {
          const aranan = argumanMetni.trim();
          if (aranan.length >= 2) {
            await durumlaTetikle(
              "haber_oneri",
              `🔎 <b>“${htmlKacis(aranan.slice(0, 60))}”</b> havuzda aranıyor...`,
              { aranan: aranan.slice(0, 100) },
            );
          } else {
            await durumlaTetikle(
              "haber_oneri",
              "🌐 Taze emlak haberleri taranıyor; öneriler tarihleriyle birazdan düşecek...",
              { kaynak: "telegram_komut" },
            );
          }
          return new Response("OK");
        }

        if (text === "/sondakika") {
          await durumlaTetikle("haber_saatlik", "⚡ <b>Saatlik akıllı haber taraması başlatıldı...</b>\n<i>Yeni haberler puanlanıp 9+ otomatik yayın ya da öneri olarak gelecek.</i>", { sondakika: true, kaynak: "telegram_sondakika" });
          return new Response("OK");
        }

        if (text === "/populer" || text === "/popüler" || text === "populer") {
          await durumlaTetikle("haber_saatlik", "🔥 <b>Sosyal medyada merak uyandıran popüler haberler taranıyor...</b>", { populer: true, kaynak: "telegram_populer" });
          return new Response("OK");
        }

        if (text === "/guncelle") {
          await durumlaTetikle("haber_saatlik", "🔄 <b>RSS haber kaynakları şimdi taranıyor...</b>\n<i>Yalnızca yeni haberler havuza alınır, otomatik içerik üretilmez.</i>", { guncelle: true, kaynak: "telegram_guncelle" });
          return new Response("OK");
        }

        if (text === "/bulten" || text === "/kahve") {
          await durumlaTetikle("haber_saatlik", "☕ <b>Taze emlak & ekonomi haberlerinden Kahve Bülteni derleniyor...</b>", { bulten: true, kaynak: "telegram_bulten" });
          return new Response("OK");
        }

        if (text === "/altmenu" || text === "/klavye") {
          await mesajGonder(
            "⌨️ <b>EDM Hızlı Erişim Menüsü Açıldı</b>\n<i>Alttaki kutucukları kullanarak tek dokunuşla içerik ve haber akışlarını yönetebilirsiniz.</i>",
            KALICI_ALT_MENU
          );
          return new Response("OK");
        }

        if (text === "/sozluk") {
          await durumlaTetikle("sabah_hazirla", "⏳ <b>EDM Gayrimenkul Sözlüğü</b> içeriği hazırlanıyor...", { format_turu: "sozluk", kaynak: "slash_sozluk" });
          return new Response("OK");
        }

        if (text === "/dogrusu") {
          await durumlaTetikle("sabah_hazirla", "⏳ <b>Nedir Doğrusu?</b> içeriği hazırlanıyor...", { format_turu: "nedir_dogrusu", kaynak: "slash_dogrusu" });
          return new Response("OK");
        }

        if (text === "/vaka") {
          await durumlaTetikle("sabah_hazirla", "⏳ <b>Hukuki Vaka Analizi</b> içeriği hazırlanıyor...", { format_turu: "vaka", kaynak: "slash_vaka" });
          return new Response("OK");
        }

        if (text === "/soru") {
          await durumlaTetikle("sabah_hazirla", "⏳ <b>Net Cevap Rehberi</b> içeriği hazırlanıyor...", { format_turu: "net_cevap", kaynak: "slash_soru" });
          return new Response("OK");
        }

        if (text === "/reels" || text === "/video") {
          await durumlaTetikle("sabah_hazirla", "🎬 <b>EDM Reels Videosu (9:16 Dikey)</b> hazırlanıyor, birazdan video ve metin gruba iletilecek...", { format_turu: "reels", kaynak: "slash_reels" });
          return new Response("OK");
        }

        if (text === "/ilanlar" || text === "/ilan" || text === "ilanlar" || text === "ilan") {
          await mesajGonder("🏡 <b>Portföy İlan Menüsü</b> hazırlanıyor, birazdan gruba sunulacak...");
          await tetikle(env, chatId, "ilan_menusu", {});
          return new Response("OK");
        }

        if (text === "/saglik" || text === "/saglik_testi" || text === "saglik") {
          await mesajGonder(SAGLIK_BEKLEME_METNI);
          await tetikle(env, chatId, "rapor", { kategori: "menu" });
          return new Response("OK");
        }

        if (text === "/havuz" || text === "/havuz_durum" || text === "havuz") {
          await mesajGonder("📚 <b>Konu havuzu sayılıyor...</b>");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "havuz" });
          return new Response("OK");
        }

        if (text === "/durdur" || text === "/duraklat") {
          await mesajGonder("⏸️ <b>Akışı Duraklat:</b> Lütfen süreyi seçin:", duraklatmaMenusu());
          return new Response("OK");
        }

        if (text === "/devam") {
          await mesajGonder("🟢 <b>Otomatik akış tekrar aktif edildi.</b> Paylaşımlar takvime göre devam edecek.");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "devam_et" });
          return new Response("OK");
        }

        if (komut === "/arastir") {
          const metin = argumanMetni.trim();
          if (metin.length < 3) {
            await mesajGonder("⚠️ Lütfen araştırmak istediğiniz konuyu yazın:\n<code>/arastir 2026 tapu harcı muafiyeti şartları</code>");
            return new Response("OK");
          }
          await durumlaTetikle("ozel_uret", `🔍 <b>Derin araştırma başlatıldı...</b>\n<i>"${metin.slice(0, 100)}..."</i>`, { tur: "arastir", metin });
          return new Response("OK");
        }

        if (komut === "/dosya" || komut === "/kronoloji") {
          const metin = argumanMetni.trim();
          if (metin.length < 3) {
            await mesajGonder("⚠️ Lütfen dosya konusunu yazın:\n<code>/dosya Kentsel Dönüşüm Hukuki Süreci</code>");
            return new Response("OK");
          }
          await durumlaTetikle("ozel_uret", `📂 <b>Özel dosya ve süreç analizi hazırlanıyor...</b>\n<i>"${metin.slice(0, 100)}..."</i>`, { tur: "dosya", metin });
          return new Response("OK");
        }

        if (komut === "/incele" || komut === "incele" || komut.startsWith("/incele_")) {
          // Öneri listesindeki "/incele_272" dokunulabilir komut; haber önerisi mi içerik mi
          // ayrımını Python yapar (telegram_bot.icerik_incele_karti)
          const parcalar = komut.startsWith("/incele_") ? ["/incele", komut.slice("/incele_".length)] : text.split(/\s+/);
          if (parcalar.length > 1 && /^\d{1,8}$/.test(parcalar[1])) {
            await mesajGonder(`🔎 <b>#${parcalar[1]}</b> inceleniyor...`);
            await tetikle(env, chatId, "bot_yonetim", { eylem: "incele", id: parcalar[1] });
            return new Response("OK");
          }
          await mesajGonder("⚠️ Lütfen incelenecek ID'yi belirtin: <code>/incele 104</code>");
          return new Response("OK");
        }

        if (text === "/sonpostlar" || text === "/son_postlar" || text === "sonpostlar") {
          await mesajGonder("📰 <b>Son yayınlanan postlar</b> taranıyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "sonpostlar" });
          return new Response("OK");
        }

        if (komut === "/kurtar") {
          const parcalar = text.split(/\s+/);
          if (parcalar.length > 1 && /^\d+$/.test(parcalar[1])) {
            await mesajGonder(`🚀 <b>İçerik #${parcalar[1]}</b> aktif kanallar için kurtarılıyor ve yayınlanıyor...`);
            await tetikle(env, chatId, "yayinla", { hedef: "kurtar", id: parcalar[1] });
            return new Response("OK");
          }
          await mesajGonder("⚠️ Lütfen kurtarılacak ID'yi belirtin: <code>/kurtar 104</code>");
          return new Response("OK");
        }

        if (komut === "/yayin_kontrol") {
          const parcalar = text.split(/\s+/);
          if (parcalar.length > 1 && /^\d+$/.test(parcalar[1])) {
            await mesajGonder(`📡 <b>İçerik #${parcalar[1]}</b> için yayın durumu kontrol ediliyor...`);
            await tetikle(env, chatId, "bot_yonetim", { eylem: "yayin_kontrol", id: parcalar[1] });
            return new Response("OK");
          }
          await mesajGonder("⚠️ Lütfen kontrol edilecek ID'yi belirtin: <code>/yayin_kontrol 104</code>");
          return new Response("OK");
        }

        if (text === "/ayar" || text === "/ayarlar" || text === "ayar") {
          const mevcutAyarlar = await ayarlariOku(env);
          await mesajGonder(
            "⚙️ <b>EDM ÇALIŞMA VE YAYIN AYARLARI</b>\n\n" +
            "Aşağıdaki ayarları tek tıkla canlı olarak açıp kapatabilirsiniz:",
            ayarMenusu(mevcutAyarlar)
          );
          return new Response("OK");
        }

        if (text === "/otomatik" || text === "otomatik") {
          await ayariYaz(env, "oto_yayin", true);
          await mesajGonder("🤖 <b>Tam Otomatik Mod</b> etkinleştiriliyor; ayar veritabanına kaydediliyor...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "ayar_degistir", anahtar: "oto_yayin", deger: "true" });
          return new Response("OK");
        }

        if (text === "/onayli" || text === "/yariotomatik" || text === "/yari_otomatik" || text === "onayli") {
          await ayariYaz(env, "oto_yayin", false);
          await mesajGonder("👤 <b>Yarı Otomatik (Onaylı) Mod</b> etkinleştiriliyor; zamanlanmış içerikler onay kartıyla düşecek...");
          await tetikle(env, chatId, "bot_yonetim", { eylem: "ayar_degistir", anahtar: "oto_yayin", deger: "false" });
          return new Response("OK");
        }

        if (text === "/mod" || text === "mod") {
          const mevcutAyarlar = await ayarlariOku(env);
          const oto = mevcutAyarlar.oto_yayin;
          await mesajGonder(
            oto
              ? "🤖 <b>Aktif Mod: TAM OTOMATİK</b>\nZamanlanmış içerikler denetimden temiz geçerse doğrudan yayınlanır; görsel, açıklama ve video gruba da iletilir."
              : "👤 <b>Aktif Mod: YARI OTOMATİK (ONAYLI)</b>\nZamanlanmış içerikler onay kartıyla gruba düşer; siz onayladığınızda yayınlanır.",
            {
              inline_keyboard: [
                [{ text: oto ? "👤 Yarı Otomatik (Onaylı) Moda Geç" : "🤖 Tam Otomatik Moda Geç", callback_data: "mod_degistir" }],
                [{ text: "🎛 Kontrol Paneli", callback_data: "panel" }],
              ],
            }
          );
          return new Response("OK");
        }

        if (text === "/start" || text === "/yardim") {
          const yardim = (
            "🏢 <b>EDM Yapı & Gayrimenkul Sosyal Medya Botu</b>\n\n" +
            "<b>✍️ İÇERİK FORMATLARI & ÜRETİM:</b>\n" +
            "• <b>/gonderi</b> — Günün konusundan onaylı post üretir (Rotasyon).\n" +
            "• <b>/reels</b> — 9:16 Dikey video & metin üretir (Sesli yayın destekli).\n" +
            "• <b>/sozluk</b> — Emlak sözlüğü formatında içerik üretir (Mevzuat/TBK/TMK/İmar).\n" +
            "• <b>/dogrusu</b> — Nedir Doğrusu ikili karşılaştırma kartı üretir.\n" +
            "• <b>/vaka</b> — 2 slaytlık vaka/örnek olay analizi carousel üretir.\n" +
            "• <b>/soru</b> — Soru & Net Cevap rehberi kartı üretir.\n" +
            "• <b>/haber</b> — Taze sektörel haber önerilerini listeler.\n" +
            "• <b>/sondakika</b> — Saatlik akıllı haber turunu şimdi çalıştırır.\n" +
            "• <b>/populer</b> — Sosyal medya etkileşimi yüksek popüler haberleri getirir.\n" +
            "• <b>/bulten</b> — Taze haberlerden Kahve Bülteni derler.\n" +
            "• <b>/guncelle</b> — RSS kaynaklarını tarar (metin üretmez).\n" +
            "• <b>/ilanlar</b> — Portföyden ilan seçip yayınlama menüsünü açar.\n" +
            "• <b>/arastir &lt;konu&gt;</b> — Derin mevzuat araştırması ve post üretir.\n" +
            "• <b>/dosya &lt;konu&gt;</b> — Kronolojik dosya ve süreç analizi üretir.\n" +
            "• <b>/link &lt;url&gt;</b> veya doğrudan URL yapıştırma — Web linkinden otorite postu üretir.\n" +
            "• <b>/ozel &lt;metin&gt;</b> veya fotoğraf+açıklama gönderme — Serbest içerik üretir.\n\n" +
            "<b>📢 DAĞITIM KANALLARI & MEDYA:</b>\n" +
            "• <b>Kanallar:</b> Instagram (Post/Carousel/Story/Reels), Threads, Facebook, LinkedIn, YouTube Shorts, TikTok.\n" +
            "• <b>🎙️ Sesli Yayın:</b> Gemini 3.8 Flash TTS & Fish Audio (Türkçe doğal TTS) ile Reels/Shorts/TikTok/FB Reels seslendirmesi.\n" +
            "• <b>✍️ Reply Düzenleme:</b> Onay kartını <code>1: Başlık | Açıklama</code> veya <code>başlık: ...</code> şeklinde yanıtlayarak düzenleyebilirsiniz.\n\n" +
            "<b>📊 AKIŞ, İNCELEME & RAPOR:</b>\n" +
            "• <b>/sonpostlar</b> — Son 5 içeriği listeler.\n" +
            "• <b>/incele &lt;id&gt;</b> — Post detaylarını ve slayt durumunu inceler.\n" +
            "• <b>/yayin_kontrol &lt;id&gt;</b> — Paylaşım ID'sinin kanal yayın durumunu denetler.\n" +
            "• <b>/kurtar &lt;id&gt;</b> — Aksayan yayını tüm kanallara kurtarır.\n" +
            "• <b>/yenile</b> — Son onay bekleyen içeriği sıfırdan yeniden üretir.\n" +
            "• <b>/sil &lt;id&gt;</b> veya <b>/kaldir &lt;id&gt;</b> — Yayındaki içeriği sosyal medyadan geri alır.\n" +
            "• <b>/mesaj_sil [adet]</b> — Son onay kartını ve albüm mesajlarını siler.\n" +
            "• <b>/durum</b> — Yayın takvimi ve bot durumunu raporlar.\n" +
            "• <b>/rapor</b> — GitHub Actions, yapay zeka ve sistem kota tablosu.\n" +
            "• <b>/havuz</b> — Konu bankası havuz durumunu gösterir.\n\n" +
            "<b>🎛 YÖNETİM & AYARLAR:</b>\n" +
            "• <b>/panel</b> — İnteraktif kontrol merkezini açar.\n" +
            "• <b>/mod</b>, <b>/otomatik</b>, <b>/onayli</b> — Çalışma modunu görüntüler/değiştirir.\n" +
            "• <b>/planlar</b> — Bekleyen planlı yayınları yönetir.\n" +
            "• <b>/ayar</b> — Çalışma ve kanal ayarlarını canlı düzenler.\n" +
            "• <b>/hatirlat</b> — Onay bekleyen paylaşımları anında tarar.\n" +
            "• <b>/temizle</b> — Askıda bekleyen onayları temizler.\n" +
            "• <b>/saglik</b> — API ve sistem bağlantı sağlık testi.\n" +
            "• <b>/altmenu</b> — Altta sabit hızlı erişim klavyesini açar.\n" +
            "• <b>/durdur</b> · <b>/devam</b> — Otomatik akışı duraklatır/devam ettirir."
          );
          await mesajGonder(yardim);
          return new Response("OK");
        }

        // --- Akıllı Ham Link Yakalayıcı (/link yazmadan URL yapıştırılınca) ---
        if (!rawText.startsWith("/") && !(update.message.reply_to_message?.from?.is_bot && duzenlemeSozdizimiMi(rawText))) {
          const urlMatch = rawText.match(/https?:\/\/[^\s<>"]+/i);
          if (urlMatch) {
            const url = urlMatch[0];
            await mesajGonder(
              `🌐 <b>Haber Linki Algılandı!</b>\n\n` +
              `Bu linkten EDM formatında post hazırlamak ister misin?\n\n` +
              `🔗 <code>${htmlKacis(url.slice(0, 120))}</code>`,
              {
                inline_keyboard: [
                  [{ text: "🚀 Bu Linkten Post Üret", callback_data: "oto_link_uret" }],
                  [{ text: "❌ İptal", callback_data: "uyari_sil" }],
                ],
              }
            );
            return new Response("OK");
          }
        }
      }

      // --- Akıllı Fotoğraf + Açıklama Yakalayıcı ---
      if (update.message?.photo && typeof update.message.caption === "string" && update.message.caption.trim().length > 5) {
        const chatId = update.message.chat?.id;
        const userMsgId = update.message.message_id;
        const photos = update.message.photo;
        const bestPhoto = photos[photos.length - 1];
        const cap = update.message.caption.trim();
        if (env.PLANLAR && chatId && userMsgId && bestPhoto?.file_id) {
          try {
            await env.PLANLAR.put(
              `foto:${chatId}:${userMsgId}`,
              JSON.stringify({ file_id: bestPhoto.file_id, caption: cap }),
              { expirationTtl: 1800 },
            );
          } catch (_) {}
        }
        await sohbeteGonder(
          env,
          chatId,
          `📸 <b>Fotoğraflı İçerik Algılandı!</b>\n\n` +
          `${htmlKacis(cap.slice(0, 180))}\n\n` +
          `<i>Bu fotoğraf ve açıklamayla EDM postu hazırlamak ister misin?</i>`,
          {
            inline_keyboard: [
              [{ text: "🚀 Bu Fotoğrafla Post Üret", callback_data: `oto_foto_uret:${userMsgId}` }],
              [{ text: "❌ İptal", callback_data: "uyari_sil" }],
            ],
          }
        );
        return new Response("OK");
      }

      return new Response("OK");
    } catch (err) {
      // 200 dönülür: 5xx'te Telegram güncellemeyi yeniden yollar ve aynı
      // dispatch (ör. yayınla) ikinci kez tetiklenir. Hata log'a ve gruba gider.
      console.error("Webhook hatası:", err?.stack || err);
      await bildirimGonder(env, `⚠️ <b>Worker hatası:</b> <code>${htmlKacis(String(err?.message || err)).slice(0, 300)}</code>`);
      return new Response("OK");
    }
  },

  // Zamanlanmış cron'lar (wrangler.toml › triggers):
  //  • */10 * * * *   planlı yayın çalar saati
  //  • ZAMANLI_ISLER tablosundaki her cron: günlük içerik turları, onay hatırlatıcı, haber önerisi, günlük rapor
  // Bu işler ASIL olarak buradan tetiklenir (2026-10-12/13): GitHub `schedule` koşuları 6-10 saat gecikiyordu.
  // İlgili workflow'lardaki aynı saatli cron'lar gecikmeli YEDEKTİR; `zamanli: true` yükü workflow'a "zamanlanmış koşu"
  // der (duraklatma uyulur) ve aynı slot aynı günde ikinci kez çalışmaz (bkz. test_tek_tetikleyici_kurali).
  async scheduled(event, env, ctx) {
    if (event.cron === PLAN_CRON) {
      if (env.PLANLAR) await planlariIsle(env);
      return;
    }
    if (event.cron === SAATLIK_HABER_CRON) {
      await tetikleGitHub(env, "haber_saatlik", { saatlik: true, kaynak: "cloudflare_cron", cron: event.cron });
      return;
    }
    const is = ZAMANLI_ISLER[event.cron];
    if (is) await zamanliIsiTetikle(env, is, event.cron);
  },
};

const VARSAYILAN_AYARLAR = {
  oto_yayin: true,
  kanal_threads: true,
  kanal_fb: true,
  kanal_tiktok: false,
  kanal_youtube: true,
  kanal_linkedin: true,
};

async function ayarlariOku(env) {
  const sonuc = { ...VARSAYILAN_AYARLAR };
  if (!env || !env.PLANLAR) return sonuc;
  try {
    const ham = await env.PLANLAR.get("ayar:durum");
    if (ham) {
      const kayitli = JSON.parse(ham);
      if (kayitli && typeof kayitli === "object") {
        for (const k of Object.keys(VARSAYILAN_AYARLAR)) {
          if (typeof kayitli[k] === "boolean") sonuc[k] = kayitli[k];
        }
      }
    }
  } catch (_) {}
  return sonuc;
}

async function ayariYaz(env, anahtar, acik) {
  const guncel = await ayarlariOku(env);
  if (anahtar in guncel) guncel[anahtar] = Boolean(acik);
  if (env && env.PLANLAR) {
    try {
      await env.PLANLAR.put("ayar:durum", JSON.stringify(guncel));
    } catch (_) {}
  }
  return guncel;
}

function ayarMenusu(ayarlar = {}) {
  const v = (k, d = true) => (ayarlar[k] !== undefined ? ayarlar[k] : d);
  const otoAcik = v("oto_yayin", true);
  const modEtiketi = otoAcik
    ? "🤖 Otomatik Yayın Modu (Tıkla → Yarı Otomatik)"
    : "👤 Yarı Otomatik / Onaylı Mod (Tıkla → Otomatik)";
  return {
    inline_keyboard: [
      [{ text: `${otoAcik ? "✅ AÇIK" : "⬜ KAPALI"} ${modEtiketi}`, callback_data: `ayarsec:oto_yayin:${!otoAcik}` }],
      [{ text: `${v('kanal_threads', true) ? '✅ AÇIK' : '⬜ KAPALI'} 🧵 Threads Paylaşımı`, callback_data: `ayarsec:kanal_threads:${!v('kanal_threads', true)}` }],
      [{ text: `${v('kanal_fb', true) ? '✅ AÇIK' : '⬜ KAPALI'} 📘 Facebook Paylaşımı`, callback_data: `ayarsec:kanal_fb:${!v('kanal_fb', true)}` }],
      [{ text: `${v('kanal_tiktok', false) ? '✅ AÇIK' : '⬜ KAPALI'} 🎵 TikTok Paylaşımı`, callback_data: `ayarsec:kanal_tiktok:${!v('kanal_tiktok', false)}` }],
      [{ text: `${v('kanal_youtube', true) ? '✅ AÇIK' : '⬜ KAPALI'} ▶️ YouTube Shorts`, callback_data: `ayarsec:kanal_youtube:${!v('kanal_youtube', true)}` }],
      [{ text: `${v('kanal_linkedin', true) ? '✅ AÇIK' : '⬜ KAPALI'} 💼 LinkedIn Paylaşımı`, callback_data: `ayarsec:kanal_linkedin:${!v('kanal_linkedin', true)}` }],
      [{ text: "← Kontrol Paneli", callback_data: "panel" }],
    ],
  };
}

function kontrolMerkeziMenusu() {
  return {
    inline_keyboard: [
      [
        { text: "📰 Günün Gönderisi", callback_data: "hizli_uret:rotasyon" },
        { text: "🎬 Reels (9:16)", callback_data: "hizli_uret:reels" },
      ],
      [
        { text: "🌐 Taze Haber", callback_data: "hizli_uret:haber" },
        { text: "📖 Sözlük", callback_data: "hizli_uret:sozluk" },
      ],
      [
        { text: "🔥 Popüler", callback_data: "populer_tara" },
        { text: "☕ Bülten", callback_data: "bulten_derle" },
      ],
      [
        { text: "📊 Durum & Takvim", callback_data: "durum" },
        { text: "📰 Son Postlar", callback_data: "sonpostlar" },
      ],
      [
        { text: "⚙️ Ayarlar", callback_data: "ayar" },
        { text: "🔧 Sistem & Diğer", callback_data: "panel_sistem" },
      ],
    ],
  };
}

function kontrolSistemMenusu() {
  return {
    inline_keyboard: [
      [
        { text: "⚖️ Nedir Doğrusu?", callback_data: "hizli_uret:nedir_dogrusu" },
        { text: "📂 Vaka Analizi", callback_data: "hizli_uret:vaka" },
      ],
      [
        { text: "❓ Net Cevap", callback_data: "hizli_uret:net_cevap" },
        { text: "🏛️ Klasik (B1)", callback_data: "hizli_uret:b1" },
      ],
      [
        { text: "🤖 Mod (Oto/Onaylı)", callback_data: "mod_degistir" },
        { text: "⏸️ Duraklat", callback_data: "duraklat_menu" },
      ],
      [
        { text: "🩺 Sağlık", callback_data: "saglik_testi" },
        { text: "📈 Kota Raporu", callback_data: "kota_goster" },
        { text: "🔄 Havuz", callback_data: "havuz_durum" },
      ],
      [
        { text: "⏰ Planlar", callback_data: "planlar" },
        { text: "⏰ Hatırlat", callback_data: "hatirlat_tetikle" },
        { text: "📋 Komutlar", callback_data: "komut_guncelle" },
      ],
      [
        { text: "⌨️ Alt Menü", callback_data: "altmenu_ac" },
        { text: "← Ana Panel", callback_data: "panel" },
      ],
    ],
  };
}

function duraklatmaMenusu() {
  return {
    inline_keyboard: [
      [
        { text: "⏸️ 1 Saat", callback_data: "duraklat:1" },
        { text: "⏸️ 6 Saat", callback_data: "duraklat:6" },
      ],
      [
        { text: "⏸️ 24 Saat", callback_data: "duraklat:24" },
        { text: "⏸️ Süresiz", callback_data: "duraklat:0" },
      ],
      [
        { text: "← Kontrol Paneli", callback_data: "panel" },
      ],
    ],
  };
}

const KANAL_KODLARI = {
  ig: "i",
  reels: "r",
  story: "s",
  threads: "t",
  facebook: "f",
  youtube: "y",
  tiktok: "k",
  twitter: "x",
  linkedin: "l",
};
const KOD_TO_KANAL = {
  i: "ig",
  r: "reels",
  s: "story",
  t: "threads",
  f: "facebook",
  y: "youtube",
  k: "tiktok",
  x: "twitter",
  l: "linkedin",
};

function kanallariKodla(kanallar) {
  if (!kanallar) return "";
  const arr = Array.isArray(kanallar) ? kanallar : (typeof kanallar === "string" ? kanallar.split(",") : []);
  return arr.map((k) => KANAL_KODLARI[k.trim().toLowerCase()] || k.trim()).join(",");
}

function kanallariCoz(str) {
  if (!str) return [];
  return str.split(",").map((s) => KOD_TO_KANAL[s.trim().toLowerCase()] || s.trim().toLowerCase()).filter(Boolean);
}

function seciliKanallariCikar(klavye) {
  if (!klavye || !klavye.length) return ["ig", "story", "threads", "facebook", "youtube", "linkedin"];
  const kanalButonlari = klavye.flat().filter(b => String(b.callback_data || "").startsWith("kanal:"));
  if (kanalButonlari.length === 0) return ["ig", "story", "threads", "facebook", "youtube", "linkedin"];
  return kanalButonlari
    .filter(b => String(b.text || "").startsWith("✅"))
    .map(b => b.callback_data.replace(/^kanal:/, ""));
}

function kanalButonlariSatirlari(secili = ["ig", "story", "threads", "facebook", "youtube", "linkedin"]) {
  const varMi = (k) => Array.isArray(secili) ? secili.includes(k) : Boolean(secili && secili[k]);
  return [
    [
      { text: `${varMi('ig') ? '✅' : '⬜'} IG`, callback_data: "kanal:ig" },
      { text: `${varMi('reels') ? '✅' : '⬜'} Reels`, callback_data: "kanal:reels" },
      { text: `${varMi('story') ? '✅' : '⬜'} Story`, callback_data: "kanal:story" },
      { text: `${varMi('threads') ? '✅' : '⬜'} Threads`, callback_data: "kanal:threads" },
    ],
    [
      { text: `${varMi('facebook') ? '✅' : '⬜'} FB`, callback_data: "kanal:facebook" },
      { text: `${varMi('youtube') ? '✅' : '⬜'} YT`, callback_data: "kanal:youtube" },
      { text: `${varMi('tiktok') ? '✅' : '⬜'} TT`, callback_data: "kanal:tiktok" },
      { text: `${varMi('linkedin') ? '✅' : '⬜'} LI`, callback_data: "kanal:linkedin" },
    ],
  ];
}

function anaMenu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook", "youtube", "linkedin"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: "✅ Yayınla", callback_data: `yayin_menu:${adet}`, style: "success" },
        { text: "🎙️ Sesli Yayınla", callback_data: `ses_menu:${adet}`, style: "primary" },
      ],
      [
        { text: "📝 Metinleri Gör", callback_data: "metin_onizle" },
        { text: "📲 Manuel Paket", callback_data: "manuel_paket" },
      ],
      [
        { text: "🔄 Başka Fotoğraf Bul", callback_data: `foto_menu:${adet}` },
        { text: "✍️ Metinleri Yenile", callback_data: `metin_menu:${adet}` },
      ],
      [
        { text: `🎨 Slayt düzenle (${adet} slayt)`, callback_data: `slayt_menu:${adet}` },
      ],
      [
        { text: "❌ Bu turu atla (Havuza döner)", callback_data: "iptal" },
        { text: "🗑️ Çöpe At", callback_data: `cope_menu:${adet}`, style: "danger" },
      ],
    ],
  };
}

const KALICI_ALT_MENU = {
  keyboard: [
    [{ text: "⚡ Son Dakika" }, { text: "✍️ Günün Gönderisi" }],
    [{ text: "🎛 Kontrol Paneli" }, { text: "📊 Durum" }],
  ],
  resize_keyboard: true,
  is_persistent: false,
  input_field_placeholder: "Komut seçin, haber linki yapıştırın veya fotoğraflı metin atın...",
};

function copeSebepMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook", "youtube", "linkedin"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [{ text: "❌ Olgusal hata / yanlış bilgi", callback_data: "cope_neden:hata" }],
      [
        { text: "😐 İlgi çekmez / sıkıcı", callback_data: "cope_neden:ilgisiz" },
        { text: "🔁 Zaten paylaştık", callback_data: "cope_neden:tekrar" },
      ],
      [
        { text: "🖼 Görsel kötü / alakasız", callback_data: "cope_neden:gorsel" },
        { text: "✍️ Başlık / metin kötü", callback_data: "cope_neden:dil" },
      ],
      [
        { text: "⚠️ Hassas / riskli konu", callback_data: "cope_neden:riskli" },
        { text: "🗑️ Sebepsiz çöpe at", callback_data: "cope_at", style: "danger" },
      ],
      [{ text: "↩️ Ana Menüye Dön", callback_data: `geri:${adet}` }],
    ],
  };
}

function yayinZamaniMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: "▶️ Şimdi", callback_data: "yayinla" },
        { text: "30 dk", callback_data: "yayinla_sonra:30" },
      ],
      [
        { text: "1 saat", callback_data: "yayinla_sonra:60" },
        { text: "2 saat", callback_data: "yayinla_sonra:120" },
      ],
      [
        { text: "3 saat", callback_data: "yayinla_sonra:180" },
        { text: "4 saat", callback_data: "yayinla_sonra:240" },
      ],
      [
        { text: "← Geri", callback_data: `yayin_geri:${adet}` },
      ],
    ],
  };
}

// Sesli yayın: "Yayınla" ile aynı yol, önce fon müziği sorulur. Seslendirme yalnızca
// video kanallarına (Reels, FB, YT, TT) uygulanır; düz "Yayınla" eskisi gibi seslendirmesiz.
function sesMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: "🎵 Fon müzikli", callback_data: `ses_zaman:muzikli:${adet}` },
        { text: "🔇 Fon müziksiz", callback_data: `ses_zaman:muziksiz:${adet}` },
      ],
      [
        { text: "← Geri", callback_data: `yayin_geri:${adet}` },
      ],
    ],
  };
}

function sesliYayinZamaniMenusu(mod = "muzikli", adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  const etiket = mod === "muziksiz" ? "🔇" : "🎵";
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: `▶️ Şimdi ${etiket}`, callback_data: `yayinla_ses:${mod}` },
        { text: "30 dk", callback_data: `yayinla_ses_sonra:${mod}:30` },
      ],
      [
        { text: "1 saat", callback_data: `yayinla_ses_sonra:${mod}:60` },
        { text: "2 saat", callback_data: `yayinla_ses_sonra:${mod}:120` },
      ],
      [
        { text: "3 saat", callback_data: `yayinla_ses_sonra:${mod}:180` },
        { text: "4 saat", callback_data: `yayinla_ses_sonra:${mod}:240` },
      ],
      [
        { text: "← Geri", callback_data: `ses_menu:${adet}` },
      ],
    ],
  };
}

function fotoMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: "✨ 3 Farklı Aday Göster", callback_data: "foto_adaylar" },
      ],
      [
        { text: "📸 Gerçek Fotoğraf Ara", callback_data: "foto_gercek" },
        { text: "🖼️ Stok Fotoğraf (Pexels)", callback_data: "foto_stok" },
      ],
      [
        { text: "🎨 Yapay Zeka ile Üret", callback_data: "foto_ai" },
        { text: "🏛️ Saf Editoryal Zemin", callback_data: "foto_editoryal" },
      ],
      [
        { text: "⬅️ Sol", callback_data: "foto_odak:sol" },
        { text: "🎯 Orta", callback_data: "foto_odak:orta" },
        { text: "➡️ Sağ", callback_data: "foto_odak:sag" },
        { text: "🔒 Sabitle", callback_data: "foto_odak:kilitle" },
      ],
      [
        { text: "↩️ İlk Görsele Dön", callback_data: "foto_ilk" },
        { text: "← Ana Menü", callback_data: `foto_geri:${adet}` },
      ],
    ],
  };
}

function metinMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  return {
    inline_keyboard: [
      ...kanalButonlariSatirlari(seciliKanallar),
      [
        { text: "✂️ Haberi Daha da Özetle", callback_data: "metin_ozetle" },
        { text: "📖 Hukuki Detay Ekle", callback_data: "metin_detaylandir" },
      ],
      [
        { text: "🔄 Standart Yeniden Yaz", callback_data: "metin_yenile" },
        { text: "✍️ Düzenleme Şablonu", callback_data: "metin_sablon" },
      ],
      [
        { text: "← Ana Menü", callback_data: `metin_geri:${adet}` },
      ],
    ],
  };
}

function slaytSecimMenusu(adet = 2, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  const tuslar = [];
  if (adet > 1) {
    const toplam = Math.min(adet, 10);
    for (let bas = 1; bas <= toplam; bas += 5) {
      const satir = [];
      for (let i = bas; i < Math.min(bas + 5, toplam + 1); i++) {
        satir.push({ text: String(i), callback_data: `slayt:${i}:${adet}` });
      }
      tuslar.push(satir);
    }
  }
  tuslar.push([
    { text: "📰 DailyBrief Haber", callback_data: "format_uygula:dailybrief" },
    { text: "📖 Sözlük Formatı", callback_data: "format_uygula:sozluk" },
  ]);
  tuslar.push([
    { text: "⚖️ Nedir Doğrusu?", callback_data: "format_uygula:nedir_dogrusu" },
    { text: "📂 Vaka Analizi", callback_data: "format_uygula:vaka" },
  ]);
  tuslar.push([
    { text: "❓ Net Cevap", callback_data: "format_uygula:net_cevap" },
    { text: "🎬 9:16 Dikey Reels", callback_data: "format_uygula:reels" },
  ]);
  tuslar.push([
    { text: "🏛️ Klasik Otorite (B1)", callback_data: "format_uygula:b1" },
    { text: "← Geri", callback_data: `geri:${adet}` },
  ]);
  return { inline_keyboard: tuslar };
}

function slaytIslemMenusu(sira, adet, seciliKanallar = ["ig", "story", "threads", "facebook"]) {
  const tuslar = [];
  if (adet > 1) {
    if (sira > 1) {
      tuslar.push([{ text: `🔝 ${sira}. Slaytı EN BAŞA Al (Manşet)`, callback_data: `slayt_basa:${sira}` }]);
    }
    const siraSatiri = [];
    if (sira > 1) {
      siraSatiri.push({ text: "⬆️ 1 Yukarı Taşı", callback_data: `slayt_yukari:${sira}` });
    }
    if (sira < adet) {
      siraSatiri.push({ text: "⬇️ 1 Aşağı Taşı", callback_data: `slayt_asagi:${sira}` });
    }
    if (siraSatiri.length) {
      tuslar.push(siraSatiri);
    }
  }

  tuslar.push(
    [{ text: `🔥 ${sira}. Slayt: Başlığı Daha Çarpıcı Yap`, callback_data: `slayt_carpici:${sira}` }],
    [{ text: `✍️ ${sira}. Slayt: Başlığı Elle Düzenle (Reply)`, callback_data: `slayt_elle:${sira}` }],
    [
      { text: `➕ ${sira}. Slayt: Metni Uzat`, callback_data: `slayt_uzat:${sira}` },
      { text: `➖ ${sira}. Slayt: Metni Kısalt`, callback_data: `slayt_kisalt:${sira}` },
    ]
  );
  if (adet > 2) {
    tuslar.push([{ text: `🗑 ${sira}. Slaytı Çıkar`, callback_data: `slayt_sil:${sira}` }]);
  }
  tuslar.push([{ text: "← Slayt Seçimine Dön", callback_data: `slayt_menu:${adet}` }]);
  return { inline_keyboard: tuslar };
}

// Geriye dönük uyumluluk takma adları
const standartOnayMenusu = (id, kanallar) => anaMenu(2, ["ig", "story", "threads", "facebook"]);
const reelsOnayMenusu = (id, kanallar) => anaMenu(2, ["reels", "story", "threads", "facebook", "youtube"]);
const formatSecimMenusu = (id) => slaytSecimMenusu(2);
const metinSecimMenusu = (id, tur) => metinMenusu(2);
const fotoSecimMenusu = (id, tur) => fotoMenusu(2);

async function tetikleGitHub(env, eventType, clientPayload) {
  const repo = env.GITHUB_REPOSITORY || "edmyapigayrimenkul/postedm";
  const url = `https://api.github.com/repos/${repo}/dispatches`;

  const resp = await fetch(url, {
    method: "POST",
    headers: {
      "Authorization": `Bearer ${env.GITHUB_TOKEN}`,
      "Accept": "application/vnd.github.v3+json",
      "User-Agent": "EDM-Cloudflare-Worker",
    },
    body: JSON.stringify({
      event_type: eventType,
      client_payload: clientPayload,
    }),
  });

  return resp.status === 204;
}

// =====================================================================
// GÜVENLİK VE BİLDİRİM YARDIMCILARI
// =====================================================================

function htmlKacis(metin) {
  return String(metin ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// IZINLI_SOHBETLER: virgülle ayrılmış sohbet kimlikleri (grup kimliği eksi işaretli).
// İlk kimlik bildirim sohbetidir. Boşsa hiçbir sohbet izinli değildir.
function izinliSohbetler(env) {
  return String(env.IZINLI_SOHBETLER || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function sohbetIzinliMi(env, sohbetId) {
  if (sohbetId === undefined || sohbetId === null) return false;
  return izinliSohbetler(env).includes(String(sohbetId));
}

async function callbackYanitla(env, callbackId, metin) {
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/answerCallbackQuery`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ callback_query_id: callbackId, text: metin }),
  });
}

async function sohbeteGonder(env, sohbetId, metin, replyMarkup = null) {
  if (!sohbetId) return;
  const body = { chat_id: sohbetId, text: metin, parse_mode: "HTML", disable_web_page_preview: true };
  if (replyMarkup) body.reply_markup = replyMarkup;
  try {
    const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      delete body.parse_mode;
      body.text = metin.replace(/<[^>]+>/g, "");
      await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    }
  } catch (_) {}
}

// Zamanlanmış işler (worker/wrangler.toml › triggers). Anahtar cron ifadesidir, UTC; saatler TR = UTC+3.
//   olay : GitHub repository_dispatch event_type'ı (workflow'un `types:` listesinde olmalı)
//   slot : "günde bir kez" koruması anahtarı (src/telegram/akislar/zamanli.py › ZAMANLI_GUNLUK_SLOTLAR); workflow'daki
//          ZAMANLI_SLOT ifadesiyle aynı ad. slot_hazirla için aynı zamanda hazirla.py'nin --slot değeridir.
//   ad   : tetiklenemezse gruba yazılan iş adı
// Üç tablo birbirine bağlıdır ve tests/test_zamanli_isler.py karşılaştırır: bu tablo ↔ wrangler.toml crons ↔ workflow cron'ları.
const ZAMANLI_ISLER = {
  "0 7 * * *":   { olay: "slot_hazirla", slot: "bilgilendirici",    ad: "Günlük içerik" },       // 10:00 TR (B1 ⇄ Net Cevap)
  "30 17 * * *": { olay: "slot_hazirla", slot: "sozluk",            ad: "Günlük içerik" },       // 20:30 TR (6 günde 1 sözlük)
  "0 16 * * *":  { olay: "slot_hazirla", slot: "reels",             ad: "Akşam Reels" },         // 19:00 TR (3 günde 1 Nedir Doğrusu ⇄ Vaka)
  "40 5 * * *":  { olay: "rapor",        slot: "rapor",             ad: "Günlük rapor" },        // 08:40 TR
  "17 6 * * *":  { olay: "haber_oneri",  slot: "haber_oneri_sabah", ad: "Haber önerisi" },       // 09:17 TR
  "30 10 * * *": { olay: "hatirlat",     slot: "hatirlat_ogle",     ad: "Onay hatırlatıcı" },    // 13:30 TR
  "17 15 * * *": { olay: "haber_oneri",  slot: "haber_oneri_aksam", ad: "Haber önerisi" },       // 18:17 TR
  "30 18 * * *": { olay: "hatirlat",     slot: "hatirlat_aksam",    ad: "Onay hatırlatıcı" },    // 21:30 TR
};
const ZAMANLI_TETIK_DENEME = 3;
const SAATLIK_HABER_CRON = "12 2,5-21,23 * * *";

// Zamanlanmış işi GitHub'a yollar. GitHub 5xx/ağ hatası verirse kısa beklemelerle yeniden dener (Cloudflare cron'u
// başarısız çalıştırmayı kendisi yeniden denemez); yine olmazsa gruba haber verir: sessizce gün kaybolmasın.
// Workflow'lardaki GitHub cron'ları zaten gecikmeli yedek olarak açık olduğundan iş geç de olsa çıkar.
async function zamanliIsiTetikle(env, is, cron) {
  const bekleme = Number(env.TETIK_BEKLEME_MS ?? 3000);
  const yuk = { slot: is.slot, zamanli: true, kaynak: "cloudflare_cron", cron };
  for (let deneme = 1; deneme <= ZAMANLI_TETIK_DENEME; deneme++) {
    try {
      if (await tetikleGitHub(env, is.olay, yuk)) return true;
    } catch (e) {
      console.error(`Zamanlı iş (${is.slot}) tetiklenemedi (deneme ${deneme}):`, e);
    }
    if (deneme < ZAMANLI_TETIK_DENEME && bekleme > 0) await new Promise((r) => setTimeout(r, bekleme * deneme));
  }
  await bildirimGonder(
    env,
    `⚠️ <b>${htmlKacis(is.ad)} tetiklenemedi</b> (<code>${htmlKacis(is.slot)}</code>, Cloudflare cron).\n` +
      "<i>GitHub Actions'a ulaşılamadı — Worker'daki GITHUB_TOKEN süresi dolmuş veya yetkisi eksik olabilir. " +
      "GitHub'ın kendi cron'u yedek olarak işi geç de olsa çalıştırır; kalıcı çözüm için token'ı yenileyin.</i>"
  );
  return false;
}

// Planlı yayın (worker/wrangler.toml › triggers ve PLANLAR KV'si)
const PLAN_CRON = "*/10 * * * *";
const PLAN_SURELERI = [30, 60, 120, 180, 240];
// Cron uzun süre çalışmazsa (Cloudflare kesintisi) saatler sonra "planlı" diye
// yayın çıkmasın: 3 saatten geç kalan plan yapılmaz, gruba yazılır. Instabot'taki gibi.
const PLAN_AZAMI_GECIKME_SN = 3 * 3600;

function trSaati(an) {
  // Türkiye yaz saati uygulamıyor: UTC+3 sabit
  return new Date(an.getTime() + 3 * 3600000).toISOString().slice(11, 16);
}

function menuAdedi(klavye) {
  for (const b of (klavye || []).flat()) {
    const m = /^(?:yayin_menu|yayin_geri|ses_menu|slayt_menu|foto_menu|metin_menu|cope_menu):(\d{1,2})/.exec(String(b.callback_data || ""));
    if (m) return parseInt(m[1], 10);
  }
  return 2;
}

function islemKlavyesi(etiket, klavye = []) {
  const adet = menuAdedi(klavye);
  const secili = seciliKanallariCikar(klavye);
  const kStr = secili ? kanallariKodla(secili) : "";
  const kurtarCb = kStr ? `kurtar_menu:${adet}:${kStr}` : `kurtar_menu:${adet}`;
  return {
    inline_keyboard: [
      [{ text: etiket, callback_data: "isleniyor" }],
      [{ text: "↩️ Menüyü Geri Getir", callback_data: kurtarCb }],
    ],
  };
}

// Vakti gelen planları yayınlar. GitHub yalnızca gerçek iş varken uyandırılır.
// Dispatch başarısızsa plan kalır, sonraki turda yeniden denenir. Aynı plan iki kez
// gönderilse bile yayinla.py'nin durum koruması yayınlanmış içeriği bir daha çıkarmaz.
async function planlariIsle(env, simdi = Date.now()) {
  let liste;
  try {
    liste = await env.PLANLAR.list({ prefix: "plan:" });
  } catch (e) {
    console.error("Plan listesi okunamadı:", e);
    return 0;
  }
  let gonderilen = 0;
  for (const anahtar of liste.keys) {
    let plan = null;
    try { plan = JSON.parse((await env.PLANLAR.get(anahtar.name)) || "null"); } catch (_) {}
    if (!plan || !plan.payload || !Date.parse(plan.an)) {
      await env.PLANLAR.delete(anahtar.name);
      continue;
    }
    const an = Date.parse(plan.an);
    if (an > simdi) continue;
    if (simdi - an > PLAN_AZAMI_GECIKME_SN * 1000) {
      await env.PLANLAR.delete(anahtar.name);
      try {
        await tetikleGitHub(env, "yayinla", { tur: plan.payload.tur, id: plan.payload.id, hedef: "plan_iptal" });
      } catch (_) { /* işaret 3 saat sonra zaten geçersiz sayılır */ }
      await sohbeteGonder(env, plan.sohbet || izinliSohbetler(env)[0],
        `⌛ <b>Planlanan yayın ${Math.floor((simdi - an) / 3600000)} saat gecikti ve yapılmadı.</b>\n` +
        `İçerik #${htmlKacis(String(plan.payload.id || "?"))} onay bekliyor; yeniden yayınlayabilirsiniz.`);
      continue;
    }
    let tamam = false;
    try {
      tamam = await tetikleGitHub(env, "yayinla", { ...plan.payload, planli: "1" });
    } catch (e) {
      console.error("Planlı yayın tetiklenemedi:", e);
    }
    if (tamam) {
      await env.PLANLAR.delete(anahtar.name);
      gonderilen += 1;
    }
  }
  return gonderilen;
}

async function planlariListele(env) {
  if (!env.PLANLAR) {
    return {
      metin: "⚠️ <b>Planlama Altyapısı:</b> Cloudflare PLANLAR KV'si tanımlı değil.",
      klavye: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]],
    };
  }
  let liste;
  try {
    liste = await env.PLANLAR.list({ prefix: "plan:" });
  } catch (e) {
    return {
      metin: `⚠️ <b>Planlar alınamadı:</b> <code>${htmlKacis(String(e))}</code>`,
      klavye: [[{ text: "← Kontrol Paneli", callback_data: "panel" }]],
    };
  }

  const anahtarlar = liste?.keys || [];
  if (anahtarlar.length === 0) {
    return {
      metin: (
        "⏰ <b>BEKLEYEN PLANLI YAYINLAR</b>\n\n" +
        "Şu anda sırada bekleyen herhangi bir planlı yayın bulunmuyor.\n\n" +
        "<i>İçerik onay kartında '30 dk', '1 saat' gibi süre butonlarına basarak yayını ileri bir saate planlayabilirsiniz.</i>"
      ),
      klavye: [
        [{ text: "📰 Günün Gönderisi", callback_data: "hizli_uret:rotasyon" }],
        [{ text: "← Kontrol Paneli", callback_data: "panel" }],
      ],
    };
  }

  const simdi = Date.now();
  let metin = `⏰ <b>BEKLEYEN PLANLI YAYINLAR (${anahtarlar.length} adet)</b>\n\n`;
  const tuslar = [];

  for (const anahtar of anahtarlar) {
    let plan = null;
    try {
      plan = JSON.parse((await env.PLANLAR.get(anahtar.name)) || "null");
    } catch (_) {}
    if (!plan || !plan.payload || !Date.parse(plan.an)) continue;

    const an = new Date(plan.an);
    const mId = anahtar.name.replace("plan:", "");
    const icerikId = plan.payload.id || mId;
    const tur = (plan.payload.tur || "haber").toUpperCase();
    const kalanDk = Math.max(0, Math.round((an.getTime() - simdi) / 60000));
    const sesliMi = String(plan.payload.hedef || "").includes("ses_");

    metin += `📌 <b>İçerik #${icerikId}</b> (${tur}${sesliMi ? " · 🎙️ Sesli" : ""})\n`;
    metin += `• <b>Planlanan Saat:</b> TR ${trSaati(an)} (kalan: ~${kalanDk} dk)\n`;
    metin += `• <b>Kanallar:</b> ${htmlKacis(hedefKanalEtiketleri(plan.payload.hedef))}\n\n`;

    tuslar.push([
      { text: `▶️ #${icerikId} Hemen Yayınla`, callback_data: `plan_hemen:${mId}` },
      { text: `⏹ #${icerikId} İptal Et`, callback_data: `plan_iptal:${mId}` },
    ]);
  }

  tuslar.push([
    { text: "🔄 Listeyi Yenile", callback_data: "planlar_tazele" },
    { text: "← Kontrol Paneli", callback_data: "panel" },
  ]);

  return { metin, klavye: tuslar };
}

const BOT_KOMUTLARI = [
  { command: "gonderi", description: "✍️ Günün konusundan onaylı post üret (Rotasyon)" },
  { command: "reels", description: "🎬 9:16 Dikey Reels videosu ve metni üret" },
  { command: "yenile", description: "🔄 Son içeriği sıfırdan yeniden üret" },
  { command: "arastir", description: "🔍 <konu> hakkında derin mevzuat araştırması yap" },
  { command: "dosya", description: "📂 <konu> kronolojik dosya ve süreç analizi" },
  { command: "kronoloji", description: "📂 <konu> kronolojik dosya ve süreç analizi" },
  { command: "link", description: "🌐 <url> ile linkten içerik üret" },
  { command: "ozel", description: "📝 <metin> serbest konudan otorite postu üret" },
  { command: "haber", description: "📰 Taze sektörel haber tara ve post yap" },
  { command: "sondakika", description: "⚡ Son dakika emlak haberlerini şimdi tara" },
  { command: "populer", description: "🔥 Etkileşimi yüksek popüler haberleri getir" },
  { command: "guncelle", description: "🔄 RSS kaynaklarını şimdi tara (metin üretmez)" },
  { command: "bulten", description: "☕ Taze haberlerden kahve bülteni derle" },
  { command: "sozluk", description: "📖 EDM Gayrimenkul Sözlüğü postu üret" },
  { command: "dogrusu", description: "⚖️ Nedir Doğrusu? (Efsane vs Gerçek) üret" },
  { command: "vaka", description: "📂 Örnek Olay (çok slaytlı) üret" },
  { command: "soru", description: "❓ Net Cevap Rehberi (Soru & Hüküm) üret" },
  { command: "ilanlar", description: "🏡 Portföyden tek tıkla ilan seçip paylaş" },
  { command: "sonpostlar", description: "📰 Son yayınlanan postları listele" },
  { command: "incele", description: "🔎 <id> ile içerik detaylarını incele" },
  { command: "yayin_kontrol", description: "📡 <id> yayın doğrulama ve kanal durumu" },
  { command: "kurtar", description: "🚀 <id> aksayan yayını kurtar ve paylaş" },
  { command: "durum", description: "📊 Bot sağlığı, sıradaki post ve durum" },
  { command: "rapor", description: "📈 GitHub Actions, Yapay Zeka ve Sistem Raporu" },
  { command: "havuz", description: "🔄 Konu havuzu doluluk ve istatistikleri" },
  { command: "panel", description: "🎛 Kontrol merkezi ve hızlı işlemler" },
  { command: "mod", description: "🤖 Aktif yayın modunu görüntüle ve değiştir" },
  { command: "otomatik", description: "🤖 Tam otomatik yayın moduna geç" },
  { command: "onayli", description: "👤 Yarı otomatik (onaylı) moda geç" },
  { command: "planlar", description: "⏰ Bekleyen planlı yayınları yönet" },
  { command: "sil", description: "🗑️ <id> yayındaki içeriği kaldır" },
  { command: "kaldir", description: "🗑️ <id> yayındaki içeriği kaldır" },
  { command: "mesaj_sil", description: "🧹 Son onay kartını ve albümü sil" },
  { command: "ayar", description: "⚙️ Çalışma ayarlarını canlı düzenle" },
  { command: "hatirlat", description: "⏰ Onay bekleyen paylaşımları anında tara" },
  { command: "saglik", description: "🩺 Sistem ve API sağlık testi" },
  { command: "temizle", description: "🧹 Askıdaki bekleyen onayları temizle" },
  { command: "durdur", description: "⏸️ Otomatik paylaşımları duraklat" },
  { command: "devam", description: "▶️ Duraklatılmış botu başlat" },
  { command: "altmenu", description: "⌨️ Alt hızlı erişim klavyesini aç" },
  { command: "yardim", description: "❓ Bot komutları ve kullanım kılavuzu" },
];

async function telegramKomutlariniKaydet(env, chatId = null) {
  const kapsamlar = [
    null,
    { type: "all_private_chats" },
    { type: "all_group_chats" },
  ];
  const hedefSohbet = chatId || izinliSohbetler(env)[0];
  if (hedefSohbet && /^-?\d+$/.test(String(hedefSohbet).trim())) {
    const cid = Number(String(hedefSohbet).trim());
    kapsamlar.push({ type: "chat", chat_id: cid });
    kapsamlar.push({ type: "chat_administrators", chat_id: cid });
  }
  let basarili = 0;
  for (const scope of kapsamlar) {
    try {
      const payload = { commands: BOT_KOMUTLARI };
      if (scope) payload.scope = scope;
      const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/setMyCommands`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const d = await r.json();
      if (d && d.ok) basarili += 1;
    } catch (_) {}
  }
  return basarili > 0;
}

function hedefKanalEtiketleri(hedef) {
  const harita = {
    ig: "📸 Instagram (4:5)",
    reels: "🎬 Reels (9:16)",
    story: "📱 Instagram Story",
    threads: "🧵 Threads",
    facebook: "📘 Facebook",
    fb: "📘 Facebook",
    facebook_reels: "📘 Facebook Reels",
    fb_reels: "📘 Facebook Reels",
    youtube: "▶️ YouTube Shorts",
    shorts: "▶️ YouTube Shorts",
    tiktok: "🎵 TikTok",
    tt: "🎵 TikTok",
    linkedin: "💼 LinkedIn",
    li: "💼 LinkedIn",
  };
  const parcalar = String(hedef || "hepsi").toLowerCase().split(",").filter((p) => !p.trim().startsWith("ses_"));
  if (parcalar.includes("hepsi") || parcalar.length === 0) {
    return "Tüm Kanallar (Instagram, Threads, Facebook, YouTube, TikTok, LinkedIn)";
  }
  return parcalar.map((p) => harita[p.trim()] || p.trim().toUpperCase()).join(", ");
}

function eylemEtiketi(eylem) {
  const harita = {
    metin_ozetle: "Daha Öz & Kısa Metin",
    metin_detaylandir: "Hukuki & Detaylı Analiz",
    metin_yenile: "Yeniden Metin Yazımı",
    yenile: "Yeniden Metin & Slayt Üretimi",
    foto_gercek: "Mimari / Portföy Fotoğrafı",
    foto_stok: "Pexels Yüksek Çözünürlüklü Stok Görsel",
    foto_ai: "Yapay Zeka Mimari Tasarım",
    foto_editoryal: "Mevzuat & Editoryal Zemin",
    foto_ilk: "İlk Orijinal Görsel",
    "foto_odak:sol": "Fotoğraf Odağı Sola Kaydırıldı",
    "foto_odak:orta": "Fotoğraf Odağı Ortalandı",
    "foto_odak:sag": "Fotoğraf Odağı Sağa Kaydırıldı",
    "foto_odak:kilitle": "Fotoğraf Odağı Sabitlendi",
    slayt_basa: "1. Sıraya Taşıma (Manşet)",
    slayt_yukari: "Yukarı Taşıma",
    slayt_asagi: "Aşağı Taşıma",
    slayt_sil: "Slaytı Çıkarma",
    slayt_carpici: "Manşeti Çarpıcı Hale Getirme",
    slayt_uzat: "Metin Detaylandırma",
    slayt_kisalt: "Metin Sadeleştirme",
  };
  return harita[eylem] || eylem;
}

function formatEtiketi(format) {
  const harita = {
    dailybrief: "📰 Haber Bülteni (DailyBrief)",
    haber: "📰 Haber Bülteni (DailyBrief)",
    sozluk: "📖 EDM Gayrimenkul Sözlüğü",
    nedir_dogrusu: "⚖️ Nedir / Doğrusu Ne?",
    vaka: "🔍 Emlak & Hukuk Vakası",
    net_cevap: "💡 Net Cevap Rehberi",
    reels: "🎬 9:16 Dikey Reels Videosu",
    b1: "🏛️ Klasik Otorite (B1)",
  };
  return harita[format] || (format ? String(format).toUpperCase() : "Özel Format");
}

async function bildirimGonder(env, metin) {
  try {
    await sohbeteGonder(env, izinliSohbetler(env)[0], metin);
  } catch (e) {
    console.error("Bildirim gönderilemedi:", e);
  }
}

// tetikleGitHub'ın sonucu önceden hiçbir yerde okunmuyordu: dispatch başarısız
// olunca kullanıcı "yayına alınıyor..." görüp hiçbir şey olmadığını bilmiyordu.
async function tetikle(env, sohbetId, eventType, clientPayload) {
  let tamam = false;
  try {
    tamam = await tetikleGitHub(env, eventType, clientPayload);
  } catch (e) {
    console.error("Dispatch hatası:", e);
  }
  if (!tamam) {
    await sohbeteGonder(
      env,
      sohbetId || izinliSohbetler(env)[0],
      `⚠️ <b>İşlem başlatılamadı</b> (<code>${htmlKacis(eventType)}</code>).\n` +
        "<i>GitHub Actions tetiklenemedi — Worker'daki GITHUB_TOKEN süresi dolmuş veya yetkisi eksik olabilir. Butona tekrar basmadan önce kontrol et.</i>"
    );
  }
  return tamam;
}

// Açık düzenleme sözdizimi: "3: Başlık" · "başlık: Başlık" · "Başlık | Açıklama"
function duzenlemeSozdizimiMi(metin) {
  const m = String(metin || "").trim();
  if (!m || m.startsWith("/")) return false;
  return /^(?:[1-9]|10)\s*:/.test(m) || /^ba[sş]l[ıi]k\s*:/i.test(m) || m.includes("|");
}

function kaldirmaOnayMetni(refId) {
  return (
    `⚠️ <b>İçerik #${htmlKacis(refId)} yayından kaldırılsın mı?</b>\n\n` +
    "• Facebook ve Threads'ten <b>kalıcı olarak silinir</b>, geri alınamaz.\n" +
    "• Instagram API silmeye izin vermiyor; bağlantısı gönderilir, uygulamadan elle silersin."
  );
}

function kaldirmaOnayMenusu(tur, refId) {
  return {
    inline_keyboard: [[
      { text: `🗑️ Evet, #${refId} kaldır`, callback_data: `kaldir_onay:${tur}:${refId}` },
      { text: "↩️ Vazgeç", callback_data: "kaldir_vazgec" },
    ]],
  };
}

function durumMetni() {
  return (
    "📊 <b>EDM YAYIN TAKVİMİ</b>\n\n" +
    "• <b>08:40</b> — Günlük rapor (kota, jetonlar, son çalışmalar)\n" +
    "• <b>09:17</b> ve <b>18:17</b> — Haber önerileri; hangisinin içeriğe çevrileceğine siz karar verirsiniz\n" +
    "• <b>10:00</b> — Otorite Gönderisi (rotasyon: B1 ⇄ Net Cevap) — Tam Otomatik modda denetimden temiz geçerse doğrudan yayınlanır; görseller, açıklama ve MP4 video gruba da düşer\n" +
    "• <b>19:00</b> — Akşam Otorite Reels (rotasyon: Nedir Doğrusu ⇄ Vaka), <b>3 günde bir</b> — 9:16 seslendirmeli dikey video olarak yayınlanır\n" +
    "• <b>20:30</b> — Emlak Sözlüğü kartı, <b>6 günde bir</b> — IG 4:5 + Gemini 3.8 Flash TTS sesli YouTube Shorts & Facebook Reels olarak yayınlanır\n" +
    "• <b>Saatlik Akıllı Haber</b> — Günde 1–4 haber (3 rutin + 1 acil 9+) · ayrıca 09:17 ve 18:17 manuel öneriler\n" +
    "• <b>13:30</b> ve <b>21:30</b> — Sessiz kuyruk bakımı (hatırlatma YOK): 1 gün içinde yayınlanmayan içerik havuza döner, başka bir gün aynen yeniden önerilir\n\n" +
    "🤖 <i>Mod geçişi: <code>/onayli</code> ile yarı otomatik (onaylı) moda, <code>/otomatik</code> ile tam otomatik moda dilediğiniz an geçebilirsiniz.</i>\n\n" +
    "<i>Bu mesaj takvimi gösterir, sistemin sağlığını değil. Gerçek durum için " +
    "“Canlı Sağlık Raporu”na bas — kanallar, jetonlar ve son çalışmalar gerçekten denetlenir.</i>"
  );
}

const SAGLIK_BEKLEME_METNI =
  "🩺 <b>Canlı sağlık raporu hazırlanıyor...</b>\n" +
  "<i>Kanallar, jetonlar ve son çalışmalar denetleniyor; sonuç birkaç dakika içinde gelir.</i>";
