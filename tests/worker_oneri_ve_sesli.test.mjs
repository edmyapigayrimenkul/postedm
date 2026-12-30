// tests/worker_oneri_ve_sesli.test.mjs — Instabot biçimli haber önerisi ve "🎙️ Sesli Yayınla"
//
// Çalıştırma:  node --test tests/*.test.mjs
//
// Kullanıcı kararları (2026-09-26):
//   · Öneri tek mesaj; numaralarla çoklu seçim Worker'da (GitHub'a gitmez),
//     "▶️ Hazırla (n)" seçilenleri TEK dispatch ile yollar.
//   · Düz "✅ Yayınla" eskisi gibi; "🎙️ Sesli Yayınla" → fon müzikli / müziksiz →
//     aynı zaman menüsü. Seslendirme yalnızca video kanallarına uygulanır.

import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { copyFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const kok = join(dirname(fileURLToPath(import.meta.url)), "..");
const gecici = join(mkdtempSync(join(tmpdir(), "edm-worker-")), "index.mjs");
copyFileSync(join(kok, "worker/index.js"), gecici);
const worker = (await import(pathToFileURL(gecici).href)).default;

const GRUP = "-1001234567890";
const GIZLI = "test-gizli";
const ENV = {
  WEBHOOK_SECRET: GIZLI,
  TELEGRAM_BOT_TOKEN: "bot-token",
  GITHUB_TOKEN: "gh-token",
  GITHUB_REPOSITORY: "edmyapigayrimenkul/postedm",
  IZINLI_SOHBETLER: GRUP,
};

let dispatchler = [];
let telegramlar = [];

beforeEach(() => {
  dispatchler = [];
  telegramlar = [];
  globalThis.fetch = async (url, secenek = {}) => {
    const govde = secenek.body ? JSON.parse(secenek.body) : {};
    if (String(url).endsWith("/dispatches")) {
      dispatchler.push(govde);
      return new Response(null, { status: 204 });
    }
    telegramlar.push({ yontem: String(url).split("/").pop(), govde });
    return new Response(JSON.stringify({ ok: true, result: {} }), { status: 200 });
  };
});

const istek = (update) => new Request("https://worker.test/", {
  method: "POST",
  headers: { "X-Telegram-Bot-Api-Secret-Token": GIZLI, "Content-Type": "application/json" },
  body: JSON.stringify(update),
});

const tikla = (data, klavye, metin = "İçerik #220") => worker.fetch(istek({
  callback_query: {
    id: "cb1", data, from: { id: 1, first_name: "Test" },
    message: { message_id: 20, text: metin, chat: { id: Number(GRUP) }, reply_markup: { inline_keyboard: klavye } },
  },
}), ENV);

const yaz = (text) => worker.fetch(istek({
  message: { message_id: 10, text, chat: { id: Number(GRUP) }, from: { id: 1, first_name: "Test" } },
}), ENV);

const sonKlavye = () => {
  const d = telegramlar.filter((t) => t.yontem === "editMessageReplyMarkup").pop();
  return d ? d.govde.reply_markup.inline_keyboard : null;
};
const cbler = (klavye) => klavye.flat().map((b) => b.callback_data);
const yanitlar = () => telegramlar.filter((t) => t.yontem === "answerCallbackQuery").map((t) => t.govde.text).join(" | ");

const oneriKlavyesi = (secili = []) => [
  [272, 273, 274].map((id, i) => ({ text: (secili.includes(id) ? "✅" : "") + ["1️⃣", "2️⃣", "3️⃣"][i], callback_data: `sec:${id}` })),
  [272, 273, 274].map((id, i) => ({ text: `🔍 ${i + 1}`, callback_data: `incele:${id}` })),
  [{ text: `▶️ Hazırla (${secili.length})`, callback_data: "hazirla_secilenler" }],
  [{ text: "🔄 Başka Öner", callback_data: "oneri_baska:3" }, { text: "❌ Hiçbiri", callback_data: "oneri_gec" }],
];

const kanallar = (acik) => [
  ["ig", "reels", "story", "threads"].map((k) => ({ text: `${acik.includes(k) ? "✅" : "⬜"} ${k}`, callback_data: `kanal:${k}` })),
  ["facebook", "youtube", "tiktok"].map((k) => ({ text: `${acik.includes(k) ? "✅" : "⬜"} ${k}`, callback_data: `kanal:${k}` })),
];

// --- Haber önerisi -----------------------------------------------------------

test("numara seçimi Worker'da işaretlenir, sayaç güncellenir, GitHub'a gitmez", async () => {
  await tikla("sec:273", oneriKlavyesi([272]));
  const k = sonKlavye();
  assert.deepEqual(k[0].map((b) => b.text), ["✅1️⃣", "✅2️⃣", "3️⃣"]);
  assert.equal(k[2][0].text, "▶️ Hazırla (2)");
  assert.equal(dispatchler.length, 0);

  await tikla("sec:272", oneriKlavyesi([272]));  // ikinci basış işareti kaldırır
  assert.equal(sonKlavye()[0][0].text, "1️⃣");
  assert.equal(sonKlavye()[2][0].text, "▶️ Hazırla (0)");
});

test("Hazırla seçilenleri TEK dispatch ile yollar; seçim yoksa hiçbir şey olmaz", async () => {
  await tikla("hazirla_secilenler", oneriKlavyesi());
  assert.equal(dispatchler.length, 0);
  assert.match(yanitlar(), /en az bir haber/);

  await tikla("hazirla_secilenler", oneriKlavyesi([272, 274]));
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "haber_uret");
  assert.equal(dispatchler[0].client_payload.haber_id, "272,274");
});

test("sahte ✅ taşıyan yabancı düğme seçime karışmaz", async () => {
  const klavye = oneriKlavyesi([272]);
  klavye.push([{ text: "✅ sahte", callback_data: "sec:1;rm -rf" }, { text: "✅ başka", callback_data: "yayinla" }]);
  await tikla("hazirla_secilenler", klavye);
  assert.equal(dispatchler[0].client_payload.haber_id, "272");
});

test("🔍 ve dokunulabilir /incele_272 mevcut inceleme yoluna gider; bozuk kimlik reddedilir", async () => {
  await tikla("incele:273", oneriKlavyesi());
  await yaz("/incele_274");
  await yaz("/incele 275");
  await yaz("/incele abc");
  await yaz("/incele_27;4");
  assert.deepEqual(dispatchler.map((d) => [d.event_type, d.client_payload.eylem, d.client_payload.id]),
    [["bot_yonetim", "incele", "273"], ["bot_yonetim", "incele", "274"], ["bot_yonetim", "incele", "275"]]);
});

test("Hiçbiri düğmeleri kaldırır, Actions harcamaz", async () => {
  await tikla("oneri_gec", oneriKlavyesi());
  assert.equal(dispatchler.length, 0);
  assert.deepEqual(cbler(sonKlavye()), ["noop"]);
});

test("Başka Öner yeni adayları ofset ile dispatch eder", async () => {
  await tikla("oneri_baska:5", oneriKlavyesi());
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "haber_oneri");
  assert.equal(dispatchler[0].client_payload.offset, 5);
  assert.equal(dispatchler[0].client_payload.elle, true);
  assert.deepEqual(cbler(sonKlavye()), ["noop"]);
});

// --- Sesli yayın ---------------------------------------------------------------

test("ana menüde Sesli Yayınla, Yayınla'nın yanında", async () => {
  await tikla("yayin_geri:3", kanallar(["ig", "youtube"]));
  const satir = sonKlavye().find((s) => s.some((b) => b.callback_data === "yayin_menu:3"));
  assert.deepEqual(satir.map((b) => b.callback_data), ["yayin_menu:3", "ses_menu:3"]);
});

test("Sesli Yayınla → fon müzikli / müziksiz → aynı zaman menüsü; kanal seçimi korunur", async () => {
  await tikla("ses_menu:3", kanallar(["youtube"]));
  let k = sonKlavye();
  assert.ok(cbler(k).includes("ses_zaman:muzikli:3") && cbler(k).includes("ses_zaman:muziksiz:3"));
  assert.ok(k.flat().some((b) => b.callback_data === "kanal:youtube" && b.text.startsWith("✅")));

  await tikla("ses_zaman:muziksiz:3", kanallar(["youtube"]));
  k = sonKlavye();
  for (const cb of ["yayinla_ses:muziksiz", "yayinla_ses_sonra:muziksiz:30", "yayinla_ses_sonra:muziksiz:240", "ses_menu:3"]) {
    assert.ok(cbler(k).includes(cb), cb);
  }
  assert.equal(dispatchler.length, 0);
});

test("sesli yayın hedefe ses kipini ekler; düz yayın eklemez", async () => {
  await tikla("yayinla_ses:muzikli", kanallar(["ig", "youtube", "tiktok"]));
  await tikla("yayinla", kanallar(["ig", "youtube", "tiktok"]));
  await tikla("yayinla_ses:muziksiz", kanallar(["reels"]));
  assert.deepEqual(dispatchler.map((d) => d.client_payload.hedef),
    ["ig,youtube,tiktok,ses_muzikli", "ig,youtube,tiktok", "reels,ses_muziksiz"]);
  const metinler = telegramlar.filter((t) => t.yontem === "editMessageText").map((t) => t.govde.text);
  assert.match(metinler[0], /Seslendirme:<\/b> fon müzikli/);
  assert.doesNotMatch(metinler[1], /Seslendirme/);
  assert.doesNotMatch(metinler[0], /SES_/);  // ses işareti kanal listesinde görünmez
});

test("video kanalı yoksa sesli yayın başlamaz", async () => {
  await tikla("yayinla_ses:muzikli", kanallar(["ig", "story", "threads"]));
  assert.equal(dispatchler.length, 0);
  assert.match(yanitlar(), /video kanalı/);
});

test("uydurma ses kipi reddedilir", async () => {
  for (const data of ["yayinla_ses:hack", "yayinla_ses:", "yayinla_ses_sonra:x:30"]) {
    await tikla(data, kanallar(["youtube"]));
  }
  assert.equal(dispatchler.length, 0);
});

// Planlı (sesli) yayın: tests/worker_planli_yayin.test.mjs

test("Instabot parity: /populer, /sondakika, /guncelle, /bulten, alt menü, ham URL, photo ve cope_neden", async () => {
  await yaz("/populer");
  await yaz("/sondakika");
  await yaz("/guncelle");
  await yaz("/bulten");
  await yaz("⚡ Son Dakika");
  await yaz("🔥 Popüler Haberler");
  assert.deepEqual(
    dispatchler.map((d) => d.event_type),
    ["haber_saatlik", "haber_saatlik", "haber_saatlik", "haber_saatlik", "haber_saatlik", "haber_saatlik"]
  );
  assert.equal(dispatchler[0].client_payload.populer, true);
  assert.equal(dispatchler[1].client_payload.sondakika, true);
  assert.equal(dispatchler[2].client_payload.guncelle, true);
  assert.equal(dispatchler[3].client_payload.bulten, true);

  dispatchler = [];
  telegramlar = [];
  await yaz("/altmenu");
  assert.equal(dispatchler.length, 0);
  assert.ok(telegramlar[0].govde.reply_markup.keyboard, "kalıcı alt menü dönmeli");

  // Ham URL algılama ve tıkla → ozel_uret(link)
  telegramlar = [];
  await yaz("Şu habere bakalım https://emlak.example.com/haber/123");
  assert.equal(dispatchler.length, 0);
  const urlKart = telegramlar.pop().govde;
  assert.equal(urlKart.reply_markup.inline_keyboard[0][0].callback_data, "oto_link_uret");
  await worker.fetch(istek({
    callback_query: {
      id: "cb_link", data: "oto_link_uret", from: { id: 1, first_name: "Test" },
      message: { message_id: 21, text: urlKart.text + "\nhttps://emlak.example.com/haber/123", chat: { id: Number(GRUP) } },
    },
  }), ENV);
  assert.equal(dispatchler[0].event_type, "ozel_uret");
  assert.equal(dispatchler[0].client_payload.tur, "link");
  assert.equal(dispatchler[0].client_payload.url, "https://emlak.example.com/haber/123");

  // Photo + caption algılama → ozel_uret(foto)
  dispatchler = [];
  await worker.fetch(istek({
    message: {
      message_id: 35,
      chat: { id: Number(GRUP) },
      photo: [{ file_id: "small_id" }, { file_id: "large_id" }],
      caption: "Silivri sahil imar değişikliği son durum incelemesi.",
    },
  }), ENV);
  const fotoKart = telegramlar.pop().govde;
  assert.equal(fotoKart.reply_markup.inline_keyboard[0][0].callback_data, "oto_foto_uret:35");
  await worker.fetch(istek({
    callback_query: {
      id: "cb_foto", data: "oto_foto_uret:35", from: { id: 1, first_name: "Test" },
      message: { message_id: 36, text: fotoKart.text, chat: { id: Number(GRUP) } },
    },
  }), ENV);
  assert.equal(dispatchler[0].event_type, "ozel_uret");
  assert.equal(dispatchler[0].client_payload.tur, "foto");

  // cope_menu -> cope_neden:hata
  dispatchler = [];
  await tikla("cope_menu:3", kanallar(["ig"]));
  assert.equal(dispatchler.length, 0);
  assert.ok(cbler(sonKlavye()).includes("cope_neden:hata"));
  await tikla("cope_neden:hata", kanallar(["ig"]));
  assert.equal(dispatchler[0].event_type, "yayinla");
  assert.equal(dispatchler[0].client_payload.hedef, "cope_neden:hata");

  // Oto-planlı haber kartı: hemen yayınla (onayla:haber:hepsi:<id>) + oto_plan_iptal:<id>
  dispatchler = [];
  telegramlar = [];
  await tikla("onayla:haber:hepsi:88", []);
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "yayinla");
  assert.equal(dispatchler[0].client_payload.tur, "haber");
  assert.equal(dispatchler[0].client_payload.hedef, "hepsi");
  assert.equal(dispatchler[0].client_payload.id, "88");

  dispatchler = [];
  await tikla("oto_plan_iptal:88", []);
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "yayinla");
  assert.equal(dispatchler[0].client_payload.id, "88");
  assert.equal(dispatchler[0].client_payload.hedef, "plan_iptal");
  assert.match(telegramlar.filter((t) => t.yontem === "editMessageText").pop().govde.text, /#88 Nolu Otomatik Yayın İptal Edildi/);

  dispatchler = [];
  await tikla("oto_plan_iptal:bad;id", []);
  assert.equal(dispatchler.length, 0);
});

test("metin_onizle slayt adedi yerine içerik #ID taşır ve uyari_sil yalnız kendi mesajını siler", async () => {
  const ana = await (async () => {
    await worker.fetch(istek({
      callback_query: {
        id: "cb_k", data: "kurtar_menu:2", from: { id: 1, first_name: "T" },
        message: { message_id: 600, text: "İçerik #456 onay bekliyor", chat: { id: Number(GRUP) } },
      },
    }), ENV);
    return telegramlar.filter((t) => t.yontem === "editMessageText").pop().govde.reply_markup.inline_keyboard;
  })();
  const metinBtn = ana.flat().find((b) => b.callback_data?.startsWith("metin_onizle"));
  assert.equal(metinBtn.callback_data, "metin_onizle");

  dispatchler = [];
  telegramlar = [];
  await tikla("metin_onizle", ana);
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].client_payload.id, "220");

  // uyari_sil ve mesaji_sil geçmiş mesajları körü körüne silmemeli (messageId - 1..6 yok)
  dispatchler = [];
  telegramlar = [];
  await tikla("uyari_sil", []);
  assert.deepEqual(
    telegramlar.filter((t) => t.yontem === "deleteMessage").map((t) => t.govde.message_id),
    [20],
  );
  assert.equal(dispatchler.length, 0);

  dispatchler = [];
  telegramlar = [];
  await tikla("mesaji_sil", []);
  assert.deepEqual(
    telegramlar.filter((t) => t.yontem === "deleteMessage").map((t) => t.govde.message_id),
    [20],
  );
  assert.equal(dispatchler[0].event_type, "bot_yonetim");
  assert.equal(dispatchler[0].client_payload.eylem, "mesaj_sil");
  assert.equal(dispatchler[0].client_payload.mesaj_id, 20);
});

test("/haber <kelime> havuz araması, durum_mesaj_id ve slayt işleminde kanallı kurtar_menu", async () => {
  const eskiFetch = globalThis.fetch;
  globalThis.fetch = async (url, secenek = {}) => {
    const res = await eskiFetch(url, secenek);
    if (String(url).endsWith("/sendMessage")) {
      return new Response(JSON.stringify({ ok: true, result: { message_id: 901 } }), { status: 200 });
    }
    return res;
  };

  dispatchler = [];
  telegramlar = [];
  await yaz("/haber silivri arsa");
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "haber_oneri");
  assert.equal(dispatchler[0].client_payload.aranan, "silivri arsa");
  assert.equal(dispatchler[0].client_payload.durum_mesaj_id, 901);

  // slayt_carpici:2 seçili kanalları kurtar_menu'ye gömüp güvenlik tuşu bırakmalı
  dispatchler = [];
  telegramlar = [];
  await tikla("slayt_carpici:2", kanallar(["ig", "threads"]));
  assert.equal(dispatchler.length, 1);
  assert.equal(dispatchler[0].event_type, "slayt_islem");
  const guncelKlavye = telegramlar.filter((t) => t.yontem === "editMessageText").pop().govde.reply_markup.inline_keyboard;
  const kurtarBtn = guncelKlavye.flat().find((b) => String(b.callback_data || "").startsWith("kurtar_menu:"));
  assert.ok(kurtarBtn, "slayt_* işleminde Menüyü Geri Getir butonu olmalı");
  assert.match(kurtarBtn.callback_data, /^kurtar_menu:\d+:i,t$/);

  await tikla(kurtarBtn.callback_data, guncelKlavye);
  const geriKlavye = telegramlar.filter((t) => t.yontem === "editMessageText").pop().govde.reply_markup.inline_keyboard.flat();
  const igBtn = geriKlavye.find((b) => b.callback_data === "kanal:ig");
  const thBtn = geriKlavye.find((b) => b.callback_data === "kanal:threads");
  const fbBtn = geriKlavye.find((b) => b.callback_data === "kanal:facebook");
  assert.ok(igBtn.text.startsWith("✅"));
  assert.ok(thBtn.text.startsWith("✅"));
  assert.ok(fbBtn.text.startsWith("⬜"));
});

test("manuel_paket onay kartını ezmez; onay_menu_don ID'yi slayt adedi sanmaz; slayt_elle #ID taşır; kurtar hedefi 'kurtar' gider", async () => {
  // manuel_paket orijinal kartı editMessageText ile bozmamalı, yeni sendMessage atmalı
  dispatchler = [];
  telegramlar = [];
  await tikla("manuel_paket", kanallar(["reels", "youtube"]), "📰 GÜNCEL HABER (#5961)");
  assert.equal(telegramlar.filter((t) => t.yontem === "editMessageText").length, 0);
  assert.ok(telegramlar.some((t) => t.yontem === "sendMessage" && /Manuel Paylaşım Paketi/.test(t.govde.text)));
  assert.equal(dispatchler[0].event_type, "yayinla");
  assert.equal(dispatchler[0].client_payload.hedef, "manuel_paket");
  assert.equal(dispatchler[0].client_payload.id, "5961");

  // onay_menu_don:1:r,s,t,f,y,l -> 1 slayt ve Reels seçili
  telegramlar = [];
  await tikla("onay_menu_don:1:r,s,t,f,y,l", []);
  let k = sonKlavye().flat();
  assert.ok(k.some((b) => b.callback_data === "slayt_menu:1" && b.text.includes("1 slayt")));
  assert.ok(k.some((b) => b.callback_data === "kanal:reels" && b.text.startsWith("✅")));
  assert.ok(k.some((b) => b.callback_data === "kanal:ig" && b.text.startsWith("⬜")));

  // Eski onay_menu_don:5961 -> 5961 slayt değil, güvenli 2 slayt
  telegramlar = [];
  await tikla("onay_menu_don:5961", []);
  k = sonKlavye().flat();
  assert.ok(k.some((b) => b.callback_data === "slayt_menu:2" && b.text.includes("2 slayt")));

  // Haber kartında Reels seçili olsa bile tur="haber" kalır
  dispatchler = [];
  await tikla("yayinla", kanallar(["reels", "story", "threads", "facebook", "youtube"]), "📰 GÜNCEL HABER BÜLTENİ ONAY BEKLİYOR (#5961)");
  assert.equal(dispatchler[0].client_payload.tur, "haber");
  assert.match(dispatchler[0].client_payload.hedef, /reels/);

  // Bağımsız Reels kartında tur="reels"
  dispatchler = [];
  await tikla("yayinla", kanallar(["reels", "youtube"]), "🎬 GÜNCEL REELS İÇERİĞİ ONAY BEKLİYOR (#5962)");
  assert.equal(dispatchler[0].client_payload.tur, "reels");

  // kurtar:5961 ve /kurtar 5961 -> hedef "kurtar"
  dispatchler = [];
  await tikla("kurtar:5961", []);
  await yaz("/kurtar 5961");
  assert.deepEqual(dispatchler.map((d) => d.client_payload.hedef), ["kurtar", "kurtar"]);

  // slayt_elle:1 mesajında #5961 olmalı; ona reply gelince metin_duzenle payload'ında id="5961"
  telegramlar = [];
  await tikla("slayt_elle:1", kanallar(["reels"]), "📰 GÜNCEL HABER (#5961)");
  const rehber = telegramlar.find((t) => t.yontem === "sendMessage").govde.text;
  assert.match(rehber, /#5961/);

  dispatchler = [];
  await worker.fetch(istek({
    message: {
      message_id: 99,
      chat: { id: Number(GRUP) },
      from: { id: 1, first_name: "Test" },
      text: "1: Yeni başlık",
      reply_to_message: { message_id: 88, from: { is_bot: true }, text: rehber },
    },
  }), ENV);
  assert.equal(dispatchler[0].event_type, "metin_duzenle");
  assert.equal(dispatchler[0].client_payload.id, "5961");
});
