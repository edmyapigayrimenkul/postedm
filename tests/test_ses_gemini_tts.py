"""tests/test_ses_gemini_tts.py — Gemini 3.8 Flash TTS yönlendirme, ses seçimi ve dayanıklılık testleri."""

from __future__ import annotations

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("POSTEDM_TEST_MODU", "1")

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

from src import config, ses


def _sahte_gemini_wav_yanit(veri: bytes = b"RIFF" + b"\x00" * 600) -> MagicMock:
    r = MagicMock()
    r.status_code = 200
    r.text = ""
    r.json.return_value = {
        "steps": [{
            "type": "model_output",
            "content": [{
                "type": "audio",
                "mime_type": "audio/wav",
                "data": base64.b64encode(veri).decode("ascii"),
            }],
        }]
    }
    return r


class TestGeminiTTS(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self.tmpdir.name)
        self.cikti = self.tmp / "ornek.mp3"

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_config_varsayilan_gemini_ve_elevenlabs_pasif(self):
        self.assertEqual(config.ayar_al("seslendirme.motor"), "gemini")
        self.assertFalse(config.ayar_al("seslendirme.elevenlabs_aktif"))
        self.assertFalse(ses._elevenlabs_aktif_mi())
        g_cfg = config.ayar_al("seslendirme.gemini_tts")
        self.assertEqual(g_cfg["model"], "gemini-3.8-flash-tts")
        self.assertEqual(g_cfg["yedek_model"], "gemini-3.8-flash-lite-tts")
        self.assertEqual(g_cfg["hiz"], 1.10)
        # ElevenLabs ayarları silinmemiş olmalı
        self.assertTrue(config.ayar_al("seslendirme.ses_id"))
        self.assertTrue(config.ayar_al("seslendirme.ayarlar"))

    def test_gemini_ses_sec_kategori_haritasi(self):
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "dailybrief", "manset": "Yeni tapu düzenlemesi", "onem_puani": 7})[0], "Orus")
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "dailybrief", "manset": "Bina yıkım uyarısı", "onem_puani": 9})[0], "Orus")
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "dailybrief", "manset": "TCMB faiz kararı açıklandı", "onem_puani": 7})[0], "Orus")
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "vaka", "manset": "Emsal Yargıtay kararı"})[0], "Orus")
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "sozluk", "terim": "İfraz", "tanim_metni": "Bölme işlemidir."})[0], "Kore")
        self.assertEqual(ses.gemini_ses_sec({"format_turu": "net_cevap", "soru": "Kira artışı?", "net_cevap": "TÜFE."})[0], "Kore")

    def test_varsayilan_yonlendirme_elevenlabs_anahtari_olsa_da_geminidir(self):
        def fake_env(k):
            return {"GEMINI_API_KEY": "fake_g_key", "ELEVENLABS_API_KEY": "fake_el_key"}.get(k)

        def sahte_mp3(_wav, mp3, hiz=1.0):
            mp3.write_bytes(b"M" * 700)
            return True

        with patch("src.ses.config.env_al", side_effect=fake_env), \
             patch("src.ses.requests.post", return_value=_sahte_gemini_wav_yanit()) as mock_post, \
             patch("src.ses._wav_mp3_yap", side_effect=sahte_mp3), \
             patch("src.ses.ses_suresi_ogren", return_value=4.2):
            res = ses.metin_seslendir("Silivri imar planı açıklandı.", cikti_yolu=self.cikti)

        self.assertEqual(res, self.cikti)
        self.assertEqual(ses.son_kullanilan_motor(), "Gemini TTS")
        self.assertEqual(mock_post.call_count, 1)
        url = mock_post.call_args[0][0]
        self.assertEqual(url, "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(mock_post.call_args[1]["headers"]["x-goog-api-key"], "fake_g_key")
        self.assertEqual(mock_post.call_args[1]["json"]["model"], "gemini-3.8-flash-tts")

    def test_iki_bloklu_speech_metadata_short_pause_ve_okunus(self):
        def sahte_mp3(wav, mp3, hiz=1.0):
            # Geçici WAV bu aşamada var olmalı
            self.assertTrue(wav.exists())
            self.assertAlmostEqual(hiz, 1.10, places=2)
            mp3.write_bytes(b"M" * 700)
            return True

        veri = {
            "format_turu": "dailybrief",
            "manset": "Ahmet Aksoy'un duyurusu: 2B tapu başladı",
            "spot": "Silivri'de 1/5000 ölçekli plan açıklandı.",
        }
        b_p, o_p = ses.kapak_seslendirme_parcalari(veri)
        self.assertTrue(b_p and o_p)

        with patch("src.ses.config.env_al", side_effect=lambda k: "gkey" if k == "GEMINI_API_KEY" else None), \
             patch("src.ses.requests.post", return_value=_sahte_gemini_wav_yanit()) as mock_post, \
             patch("src.ses._wav_mp3_yap", side_effect=sahte_mp3), \
             patch("src.ses.ses_suresi_ogren", return_value=6.0):
            res = ses.metin_seslendir(
                f"{b_p} {o_p}",
                cikti_yolu=self.cikti,
                veri=veri,
                baslik=b_p,
                ozet=o_p,
            )

        self.assertEqual(res, self.cikti)
        # Geçici WAV temizlenmiş olmalı
        self.assertFalse(self.cikti.with_suffix(".wav").exists())
        icerik = mock_post.call_args[1]["json"]["input"][0]["content"]
        self.assertEqual(len(icerik), 2)
        self.assertIn("... <short pause> ", icerik[0]["text"])
        self.assertIn("Aksoyun", icerik[0]["text"])
        self.assertNotIn("Aksoy'un", icerik[0]["text"])
        self.assertEqual(icerik[0]["annotations"][0]["type"], "speech_metadata")
        self.assertTrue(icerik[1]["text"].startswith("<short pause> "))
        self.assertIn("beş binde bir", icerik[1]["text"])
        self.assertIn("Silivride", icerik[1]["text"])
        self.assertEqual(icerik[1]["annotations"][0]["type"], "speech_metadata")

    def test_429_yedek_modele_duser(self):
        r429 = MagicMock(status_code=429, text="quota exceeded")
        r_ok = _sahte_gemini_wav_yanit()

        with patch("src.ses.config.env_al", side_effect=lambda k: "gkey" if k == "GEMINI_API_KEY" else None), \
             patch("src.ses.requests.post", side_effect=[r429, r_ok]) as mock_post, \
             patch("src.ses._wav_mp3_yap", side_effect=lambda _w, m, hiz=1.0: (m.write_bytes(b"M" * 700) or True)), \
             patch("src.ses.ses_suresi_ogren", return_value=3.0):
            res = ses.gemini_tts_seslendir("Deneme metni", cikti_yolu=self.cikti)

        self.assertEqual(res, self.cikti)
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(mock_post.call_args_list[0][1]["json"]["model"], "gemini-3.8-flash-tts")
        self.assertEqual(mock_post.call_args_list[1][1]["json"]["model"], "gemini-3.8-flash-lite-tts")

    def test_401_durur_ve_fish_audio_son_yedek_calisir(self):
        r401 = MagicMock(status_code=401, text="unauthorized")
        r_fish = MagicMock(status_code=200, content=b"F" * 700)

        def fake_env(k):
            return {"GEMINI_API_KEY": "bad", "FISH_AUDIO_API_KEY": "fish"}.get(k)

        with patch("src.ses.config.env_al", side_effect=fake_env), \
             patch("src.ses.requests.post", side_effect=[r401, r_fish]) as mock_post:
            res = ses.metin_seslendir("Deneme metni", cikti_yolu=self.cikti)

        self.assertEqual(res, self.cikti)
        self.assertEqual(ses.son_kullanilan_motor(), "Fish Audio")
        # 401'de yedek Gemini modeline geçmeden doğrudan Fish Audio'ya düşmeli
        self.assertEqual(mock_post.call_count, 2)
        self.assertIn("api.fish.audio", mock_post.call_args_list[1][0][0])

    def test_wav_mp3_yap_atempo_110_ve_128k(self):
        wav = self.tmp / "girdi.wav"
        mp3 = self.tmp / "cikti.mp3"
        wav.write_bytes(b"RIFF" + b"\x00" * 100)

        def fake_run(komut, **_kw):
            self.assertIn("atempo=1.10", komut)
            self.assertIn("libmp3lame", komut)
            self.assertIn("128k", komut)
            mp3.write_bytes(b"M" * 600)
            return MagicMock(returncode=0)

        with patch("src.ses.subprocess.run", side_effect=fake_run):
            self.assertTrue(ses._wav_mp3_yap(wav, mp3, hiz=1.10))

    def test_elevenlabs_aktif_bayragi_geri_donus(self):
        r_el = MagicMock(status_code=200, content=b"E" * 700)
        with patch("src.ses.config.env_al", side_effect=lambda k: "elkey" if k == "ELEVENLABS_API_KEY" else None), \
             patch("src.ses.requests.post", return_value=r_el) as mock_post, \
             patch("src.ses.ses_suresi_ogren", return_value=3.0):
            res = ses.metin_seslendir("Deneme metni.", cikti_yolu=self.cikti, elevenlabs_aktif=True)
        self.assertEqual(res, self.cikti)
        self.assertEqual(ses.son_kullanilan_motor(), "ElevenLabs")
        self.assertIn("api.elevenlabs.io", mock_post.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
