"""Unit tests for DeskTranslate core logic, multilingual phonetics, ancient scripts, LLM, and UI."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication

from desk_translate.config import AppConfig, LLMModelProfile
from desk_translate.server import BridgeSignals, LocalBridgeServer
from desk_translate.translators.base import (
    TranslationResult,
    detect_unconventional_or_ancient,
    guess_source_lang,
    is_classical_chinese,
    is_english_word,
    is_single_word,
    resolve_target_lang,
)
from desk_translate.translators.bing import BingTranslator
from desk_translate.translators.dictionary import FreeDictionaryClient
from desk_translate.translators.google import GoogleTranslator
from desk_translate.translators.llm import LLMTranslator
from desk_translate.translators.manager import TranslationManager
from desk_translate.translators.mymemory import MyMemoryTranslator
from desk_translate.translators.wiktionary import WiktionaryClient
from desk_translate.ui.popup import TranslatePopup
from desk_translate.ui.settings_dialog import SettingsDialog


class TestBaseHelpers(unittest.TestCase):
    def test_multilingual_single_word_detection(self) -> None:
        for word in (
            "ephemeral",
            "well-known",
            "Straße",       # German
            "사랑",          # Korean
            "日本語",        # Japanese
            "φιλοσοφία",    # Greek
            "ἄνθρωπος",     # Ancient Greek
            "q'omer",       # Quechua
            "xōchitl",      # Nahuatl
            "vēritās",      # Latin
            "翻译",          # Chinese
        ):
            self.assertTrue(is_single_word(word), f"Expected single word: {word}")

        for sentence in ("Hello world", "Hello, world!", "子曰：学而时习之", "line1\nline2", ""):
            self.assertFalse(is_single_word(sentence), f"Expected non-word: {sentence}")

    def test_english_word_detection(self) -> None:
        self.assertTrue(is_english_word("algorithm"))
        self.assertFalse(is_english_word("Straße"))
        self.assertFalse(is_english_word("算法"))

    def test_ancient_and_unconventional_detection(self) -> None:
        self.assertTrue(is_classical_chinese("子曰：学而时习之，不亦说乎？"))
        self.assertFalse(is_classical_chinese("今天天气真不错，我们去公园散步吧。"))

        is_unconv, _, hint = detect_unconventional_or_ancient("子曰：学而时习之，不亦说乎？", "auto")
        self.assertTrue(is_unconv)
        self.assertEqual(hint, "lzh")

        is_unconv, _, hint = detect_unconventional_or_ancient("ἄνθρωπος", "auto")
        self.assertTrue(is_unconv)
        self.assertEqual(hint, "grc")

        is_unconv, _, hint = detect_unconventional_or_ancient("𓀀𓀁", "auto")
        self.assertTrue(is_unconv)
        self.assertEqual(hint, "egy")

        # Newly added ancient scripts: Tangut, Old Turkic, Phoenician, Ogham, Coptic,
        # Phags-pa, Sogdian, Brahmi, Siddham, Ge'ez, Nabataean, Etruscan, Linear A
        for sample, expected_code in (
            ("𗀀", "txg"),
            ("𐰀", "otk"),
            ("𐤀", "phn"),
            ("ᚁ", "sga"),
            ("Ⲁ", "cop"),
            ("ꡀ", "xng"),
            ("𐼀", "sog"),
            ("𑀅", "pra"),
            ("𑖀", "sa-sidd"),
            ("ሀ", "gez"),
            ("𐢀", "arc-nbat"),
            ("𐌀", "ett"),
            ("𐘀", "lab"),
        ):
            flag, _, code = detect_unconventional_or_ancient(sample, "auto")
            self.assertTrue(flag, f"Expected ancient detection for {sample}")
            self.assertEqual(code, expected_code)

        is_unconv, _, hint = detect_unconventional_or_ancient("xōchitl", "nah")
        self.assertTrue(is_unconv)
        self.assertEqual(hint, "nah")

        is_unconv, _, hint = detect_unconventional_or_ancient("Carpe diem", "la")
        self.assertTrue(is_unconv)
        self.assertEqual(hint, "la")

    def test_language_guessing_and_target_resolution(self) -> None:
        self.assertEqual(guess_source_lang("这是一段现代中文"), "zh-CN")
        self.assertEqual(guess_source_lang("子曰：学而时习之，不亦说乎？"), "lzh")
        self.assertEqual(guess_source_lang("Hello world"), "en")
        self.assertEqual(guess_source_lang("こんにちは"), "ja")
        self.assertEqual(guess_source_lang("안녕하세요"), "ko")
        self.assertEqual(guess_source_lang("φιλοσοφία"), "el")

        self.assertEqual(resolve_target_lang("这是一段现代中文", "auto"), "en")
        self.assertEqual(resolve_target_lang("子曰：学而时习之，不亦说乎？", "auto"), "zh-CN")
        self.assertEqual(resolve_target_lang("Hello world", "auto"), "zh-CN")
        self.assertEqual(resolve_target_lang("Hello world", "ja"), "ja")


class TestConfig(unittest.TestCase):
    def test_save_and_load_with_llm_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                provider="llm",
                source_lang="la",
                target_lang="zh-CN",
                theme="light",
                http_port=20001,
                active_llm_profile_id="ollama-qwen2.5",
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.provider, "llm")
            self.assertEqual(loaded.source_lang, "la")
            self.assertEqual(loaded.active_llm_profile_id, "ollama-qwen2.5")
            self.assertTrue(loaded.has_configured_llm())  # Ollama requires_key=False


class TestProvidersAndWiktionary(unittest.TestCase):
    @patch("desk_translate.translators.google.requests.get")
    def test_google_word_response(self, mock_get: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "sentences": [
                {"trans": "短暂的", "orig": "ephemeral"},
                {"src_translit": "ɪˈfɛmərəl"},
            ],
            "src": "en",
            "dict": [
                {"pos": "形容词", "terms": ["短暂的", "瞬息的"]},
            ],
        }
        mock_get.return_value = mock_resp

        res = GoogleTranslator().translate("ephemeral", "auto", "zh-CN")
        self.assertTrue(res.ok)
        self.assertTrue(res.is_word)
        self.assertEqual(res.translated_text, "短暂的")
        self.assertEqual(res.phonetic, "ɪˈfɛmərəl")

    @patch("desk_translate.translators.bing.requests.post")
    @patch("desk_translate.translators.bing.requests.get")
    def test_bing_sentence_response(self, mock_get: MagicMock, mock_post: MagicMock) -> None:
        auth_resp = MagicMock()
        auth_resp.text = "fake-jwt-token"
        mock_get.return_value = auth_resp

        trans_resp = MagicMock()
        trans_resp.status_code = 200
        trans_resp.json.return_value = [
            {
                "detectedLanguage": {"language": "en"},
                "translations": [{"text": "你好，世界。"}],
            }
        ]
        mock_post.return_value = trans_resp

        res = BingTranslator().translate("Hello, world.", "auto", "zh-CN")
        self.assertTrue(res.ok)
        self.assertEqual(res.translated_text, "你好，世界。")

    @patch("desk_translate.translators.mymemory.requests.get")
    def test_mymemory_response(self, mock_get: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "responseData": {"translatedText": "测试句子"},
            "matches": [{"translation": "测试句子"}, {"translation": "示例句子"}],
        }
        mock_get.return_value = mock_resp

        res = MyMemoryTranslator().translate("test sentence", "auto", "zh-CN")
        self.assertTrue(res.ok)
        self.assertEqual(res.alternatives, ["示例句子"])

    @patch("desk_translate.translators.dictionary.requests.get")
    def test_free_dictionary_lookup(self, mock_get: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = [
            {
                "word": "ephemeral",
                "phonetic": "/ɪˈfɛm.ə.ɹəl/",
                "phonetics": [{"audio": "https://example.com/ephemeral.mp3"}],
                "meanings": [
                    {
                        "partOfSpeech": "adjective",
                        "definitions": [{"definition": "Lasting for a very short time."}],
                        "synonyms": ["transitory"],
                    }
                ],
            }
        ]
        mock_get.return_value = mock_resp

        enrichment = FreeDictionaryClient().lookup("ephemeral")
        self.assertIsNotNone(enrichment)
        assert enrichment is not None
        self.assertEqual(enrichment.phonetic, "/ɪˈfɛm.ə.ɹəl/")

    @patch("desk_translate.translators.wiktionary.requests.get")
    def test_wiktionary_german_and_nahuatl_parsing(self, mock_get: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "parse": {
                "text": {
                    "*": (
                        '<h2 id="German">German</h2>'
                        '<span class="IPA">/ˈʃtʁaːsə/</span>'
                        '<source src="//upload.wikimedia.org/wikipedia/commons/a/ab/De-Strasse.ogg" type="audio/ogg">'
                        '<h2 id="Classical_Nahuatl">Classical Nahuatl</h2>'
                        '<span class="IPA">[ˈʃoː.t͡ʃit͡ɬ]</span>'
                    )
                }
            }
        }
        mock_get.return_value = mock_resp

        client = WiktionaryClient()
        de_res = client.lookup("Straße", lang_hint="de")
        self.assertIsNotNone(de_res)
        assert de_res is not None
        self.assertEqual(de_res.language_section, "German")
        self.assertIn("/ˈʃtʁaːsə/", de_res.phonetics[0][1])
        self.assertTrue(de_res.audio_urls[0][1].endswith("De-Strasse.ogg"))

        nah_res = client.lookup("xōchitl", lang_hint="nah")
        self.assertIsNotNone(nah_res)
        assert nah_res is not None
        self.assertEqual(nah_res.language_section, "Classical Nahuatl")
        self.assertIn("[ˈʃoː.t͡ʃit͡ɬ]", nah_res.phonetics[0][1])

    @patch("desk_translate.translators.youdao_dict.requests.get")
    def test_youdao_dict_phonetics_and_audio(self, mock_get: MagicMock) -> None:
        from desk_translate.translators.youdao_dict import YoudaoDictClient

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "simple": {"word": [{"usphone": "ɪˈfemərəl", "ukphone": "ɪˈfemərəl"}]},
            "ec": {"word": {"trs": [{"pos": "adj.", "tran": "短暂的"}]}},
        }
        mock_get.return_value = mock_resp

        yd = YoudaoDictClient().lookup("ephemeral", "en")
        self.assertIsNotNone(yd)
        assert yd is not None
        self.assertEqual(yd.phonetics[0], ("美式 IPA", "/ɪˈfemərəl/"))
        self.assertTrue(yd.audio_urls[0][1].startswith("https://dict.youdao.com/dictvoice"))

    def test_offline_ipa_phoneticizer(self) -> None:
        from desk_translate.translators.phonetics_local import estimate_offline_ipa

        self.assertIsNotNone(estimate_offline_ipa("vēritās", "la"))
        self.assertIsNotNone(estimate_offline_ipa("φιλοσοφία", "el"))
        self.assertIsNotNone(estimate_offline_ipa("ἄνθρωπος", "grc"))
        self.assertIsNotNone(estimate_offline_ipa("Straße", "de"))
        self.assertIsNotNone(estimate_offline_ipa("사랑", "ko"))
        self.assertIsNotNone(estimate_offline_ipa("ありがとう", "ja"))
        self.assertIsNotNone(estimate_offline_ipa("q'omer", "qu"))
        nah = estimate_offline_ipa("xōchitl", "nah")
        self.assertIsNotNone(nah)
        assert nah is not None
        self.assertIn("ʃ", nah[1])
        self.assertIn("t͡ɬ", nah[1])

    @patch("desk_translate.translators.llm.requests.post")
    def test_llm_translator_ancient_json(self, mock_post: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "translated_text": "孔子说：学习并按时温习，不也是很愉快吗？",
                                "detected_lang": "古汉语（文言文）",
                                "is_ancient": True,
                                "phonetic": "zǐ yuē: xué ér shí xí zhī",
                                "phonetics": [
                                    {"label": "现代拼音", "value": "zǐ yuē"},
                                    {"label": "中古音拟音", "value": "tsiX hjwot"},
                                ],
                                "reading_guide": "“说”通“悦”，读作 yuè。",
                                "word_entries": [
                                    {"pos": "通假字", "definitions": ["说：同“悦”，愉快、高兴"]}
                                ],
                                "cultural_notes": "出自《论语·学而》首章。",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        mock_post.return_value = mock_resp

        profile = LLMModelProfile(
            id="test-llm",
            name="Test LLM",
            base_url="https://api.example.com/v1",
            model="test-model",
            api_key="sk-test",
        )
        res = LLMTranslator(lambda: profile).translate(
            "子曰：学而时习之，不亦说乎？", source_lang="lzh", target_lang="zh-CN"
        )
        self.assertTrue(res.ok)
        self.assertTrue(res.is_ancient)
        self.assertIn("孔子说", res.translated_text)
        self.assertEqual(len(res.phonetics_list), 2)
        self.assertIn("yuè", res.reading_guide)
        self.assertIn("论语", res.cultural_notes)

    def test_llm_missing_key_error(self) -> None:
        profile = LLMModelProfile(
            id="deepseek-chat",
            name="DeepSeek Chat",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
            api_key="",
            requires_key=True,
        )
        res = LLMTranslator(lambda: profile).translate("Carpe diem", "la", "zh-CN")
        self.assertFalse(res.ok)
        self.assertIn("API Key", res.error or "")

    @patch("desk_translate.translators.llm.requests.post")
    def test_manager_auto_routes_ancient_to_configured_llm(self, mock_post: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "translated_text": "把握当下",
                                "detected_lang": "古典拉丁语",
                                "is_ancient": True,
                                "phonetic": "/ˈkar.pe ˈdi.eːm/",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        }
        mock_post.return_value = mock_resp

        cfg = AppConfig(provider="google", active_llm_profile_id="ollama-qwen2.5")
        manager = TranslationManager(cfg)
        res = manager.translate(
            "Carpe diem",
            provider_id="google",
            source_lang="la",
            target_lang="zh-CN",
            enable_wiktionary=False,
            auto_llm_for_unconventional=True,
        )
        self.assertTrue(res.ok)
        self.assertTrue(res.used_llm_fallback)
        self.assertEqual(res.provider_id, "llm")
        self.assertEqual(res.translated_text, "把握当下")
        # TTS fallback should be attached for Latin ("la")
        self.assertTrue(any(u.startswith("tts:la:") for _, u in res.audio_urls))


class TestServerAndUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_local_bridge_server(self) -> None:
        signals = BridgeSignals()
        received: list[tuple[str, str]] = []
        signals.translate_text.connect(lambda t, p: received.append((t, p)))

        server = LocalBridgeServer(
            host="127.0.0.1",
            port=0,
            signals=signals,
            status_provider=lambda: {"status": "ok", "provider": "google"},
        )
        server.start()
        try:
            port = server._httpd.server_port  # type: ignore[union-attr]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["status"], "ok")

            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/translate",
                data=json.dumps({"text": "hello", "provider": "bing"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=2) as resp:
                self.assertEqual(resp.status, 200)
            self._app.processEvents()
            self.assertEqual(received, [("hello", "bing")])
        finally:
            server.stop()

    def test_popup_render_ancient_and_settings_dialog(self) -> None:
        cfg = AppConfig()
        manager = TranslationManager(cfg)
        popup = TranslatePopup(cfg, manager)
        popup._render_result(
            TranslationResult(
                source_text="xōchitl",
                translated_text="花",
                provider_id="llm",
                provider_name="LLM · deepseek-chat",
                detected_lang="古典纳瓦特尔语",
                target_lang="zh-CN",
                is_word=True,
                is_ancient=True,
                phonetic="[ˈʃoː.t͡ʃit͡ɬ]",
                phonetics_list=[("古典纳瓦特尔语 IPA", "[ˈʃoː.t͡ʃit͡ɬ]")],
                reading_guide="x 发英语 sh 音，tl 为边塞擦音。",
                cultural_notes="阿兹特克文化中象征生命与诗歌。",
                audio_urls=[("Wiktionary 发音", "https://example.com/xochitl.ogg")],
            )
        )
        self.assertIn("play:0", popup._current_audio_map)
        # Verify QUrl round-trip matches audio map key (no IPv4 host mangling)
        from PyQt5.QtCore import QUrl

        with patch.object(popup._audio_player, "play_async") as mock_play:
            popup._on_anchor_clicked(QUrl("play:0"))
            mock_play.assert_called_once()
            self.assertEqual(mock_play.call_args[0][0], "https://example.com/xochitl.ogg")

        dlg = SettingsDialog(cfg, manager)
        self.assertIsNotNone(dlg)
        popup.close()
        dlg.close()

    def test_history_store_and_dialog(self) -> None:
        from desk_translate.history import HistoryRecord, HistoryStore
        from desk_translate.ui.history_dialog import HistoryDialog
        from desk_translate.win_hotkey import WindowsGlobalHotkey

        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(Path(tmp) / "history.json")
            store.add(
                HistoryRecord(
                    source_text="ephemeral",
                    translated_text="短暂的",
                    phonetic="/ɪˈfemərəl/",
                    detected_lang="en",
                    target_lang="zh-CN",
                )
            )
            self.assertFalse(store.is_starred("ephemeral"))
            self.assertTrue(store.toggle_star("ephemeral"))
            self.assertTrue(store.is_starred("ephemeral"))
            md = store.export_markdown(starred_only=True)
            self.assertIn("ephemeral", md)
            self.assertIn("/ɪˈfemərəl/", md)

            hdlg = HistoryDialog(store)
            self.assertIsNotNone(hdlg)
            hdlg.close()

        mods, vk = WindowsGlobalHotkey.parse_shortcut("Ctrl+Alt+T")
        self.assertTrue(mods & WindowsGlobalHotkey.MOD_CONTROL)
        self.assertTrue(mods & WindowsGlobalHotkey.MOD_ALT)
        self.assertEqual(vk, ord("T"))


if __name__ == "__main__":
    unittest.main()
