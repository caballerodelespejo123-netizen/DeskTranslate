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
    WordEntry,
    detect_unconventional_or_ancient,
    guess_source_lang,
    is_classical_chinese,
    is_english_word,
    is_hanzi_word,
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

    def test_hanzi_word_detection(self) -> None:
        for hanzi in ("渊", "行", "饕", "氤氲", "画龙点睛", "㐀"):
            self.assertTrue(is_hanzi_word(hanzi), f"Expected Hanzi word: {hanzi}")
        for non_hanzi in ("画龙点睛啊", "ephemeral", "ありがとう", "사랑", "汉字a", ""):
            self.assertFalse(is_hanzi_word(non_hanzi), f"Expected non-Hanzi word: {non_hanzi}")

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
        self.assertEqual(len(res.word_entries), 1)
        self.assertEqual(res.word_entries[0].source, "Google 词典")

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
                "sourceUrls": ["https://en.wiktionary.org/wiki/ephemeral"],
            }
        ]
        mock_get.return_value = mock_resp

        enrichment = FreeDictionaryClient().lookup("ephemeral")
        self.assertIsNotNone(enrichment)
        assert enrichment is not None
        self.assertEqual(enrichment.phonetic, "/ɪˈfɛm.ə.ɹəl/")
        self.assertEqual(enrichment.entries[0].source, "Free Dictionary API (Wiktionary)")
        self.assertEqual(
            enrichment.entries[0].source_url,
            "https://en.wiktionary.org/wiki/ephemeral",
        )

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
        self.assertEqual(yd.word_entries[0].source, "有道词典")

    @patch("desk_translate.translators.youdao_dict.requests.get")
    def test_youdao_hanzi_newhh_multilingual_and_mismatch_guard(self, mock_get: MagicMock) -> None:
        from desk_translate.translators.youdao_dict import YoudaoDictClient

        # 1. Polyphone Hanzi via newhh (《现代汉语规范词典》)
        hh_resp = MagicMock()
        hh_resp.status_code = 200
        hh_resp.json.return_value = {
            "newhh": {
                "source": {"name": "《现代汉语规范词典》"},
                "dataList": [
                    {
                        "pinyin": "háng",
                        "note": "读háng多表示事物；读xíng多表示动作。",
                        "sense": [
                            {
                                "cat": "名词",
                                "def": ["<self>行</self>列"],
                                "examples": ["双<self>行</self>", "排成一<self>行</self>"],
                            }
                        ],
                    },
                    {
                        "pinyin": "xíng",
                        "variant": ["辵"],
                        "sense": [{"cat": "动词", "def": ["走"], "examples": ["步<self>行</self>"]}],
                    },
                ],
            }
        }
        mock_get.return_value = hh_resp
        yd_hh = YoudaoDictClient().lookup("行", "zh-CN")
        self.assertIsNotNone(yd_hh)
        assert yd_hh is not None
        self.assertEqual(yd_hh.phonetics[0], ("汉语拼音", "háng / xíng"))
        self.assertIn("繁体/异体：辵", yd_hh.reading_guide)
        self.assertIn("读háng", yd_hh.reading_guide)
        self.assertEqual(yd_hh.reading_guide_source, "《现代汉语规范词典》（有道词典）")
        self.assertEqual(yd_hh.word_entries[0].part_of_speech, "háng · 名词")
        self.assertEqual(yd_hh.word_entries[0].definitions, ["行列"])
        self.assertEqual(yd_hh.word_entries[0].source, "《现代汉语规范词典》（有道词典）")

        # 2. Rare Hanzi mismatch guard (Youdao returns unrelated English fallback 'D')
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.json.return_value = {
            "simple": {
                "query": "D",
                "word": [{"usphone": "diː", "ukphone": "diː", "return-phrase": "D"}],
            },
            "ec": {
                "word": {"return-phrase": "D", "trs": [{"pos": "n.", "tran": "字母D"}]}
            },
        }
        mock_get.return_value = bad_resp
        self.assertIsNone(YoudaoDictClient().lookup("饕", "zh-CN"))

        # 3. Korean (kc), French (fc), Japanese (newjc) source labels
        kr_resp = MagicMock()
        kr_resp.status_code = 200
        kr_resp.json.return_value = {
            "kc": {
                "source": {"name": "现代韩中中韩词典"},
                "word": [{"trs": [{"pos": "名", "tr": [{"l": {"i": ["爱，爱情。"]}}]}]}],
            }
        }
        mock_get.return_value = kr_resp
        yd_kr = YoudaoDictClient().lookup("사랑", "ko")
        self.assertIsNotNone(yd_kr)
        assert yd_kr is not None
        self.assertEqual(yd_kr.word_entries[0].source, "现代韩中中韩词典")

        jp_resp = MagicMock()
        jp_resp.status_code = 200
        jp_resp.json.return_value = {
            "newjc": {
                "word": {
                    "source": {"name": "有道日汉词典"},
                    "head": {"pjm": "にほんご", "tone": "⓪", "rs": "nihongo"},
                    "sense": [{"cx": "名词", "phrList": [{"jmsy": "日语。"}]}],
                }
            }
        }
        mock_get.return_value = jp_resp
        yd_jp = YoudaoDictClient().lookup("日本語", "ja")
        self.assertIsNotNone(yd_jp)
        assert yd_jp is not None
        self.assertIn(("日语假名", "にほんご⓪"), yd_jp.phonetics)
        self.assertEqual(yd_jp.word_entries[0].source, "有道日汉词典")

    @patch("desk_translate.translators.wiktionary.requests.get")
    def test_wiktionary_zh_hanzi_priority_and_nested_ol_cleanup(self, mock_get: MagicMock) -> None:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "parse": {
                "text": {
                    "*": (
                        '<h2 id="跨語言">跨語言</h2>'
                        '<h3>漢字</h3>'
                        '<ol><li>康熙部首第184部</li><li>跨语言占位</li></ol>'
                        '<h2 id="漢語">漢語</h2>'
                        '<dd><span class="pinyin-ts-form-of">'
                        '<span class="Latn">tāo</span> (<span class="Latn">tao1</span>)</span></dd>'
                        '<span class="Bopo">ㄊㄠ</span>'
                        '<h3>釋義</h3>'
                        '<ol>'
                        '<li>贪财；贪食'
                        '<dl><dd><div class="h-usage-example">'
                        '<br><dl class="usex-lines"><dd>嵌套例句不应泄露</dd></dl>'
                        '</div></dd></dl>'
                        '<ul><li>1853, Citation that must not leak</li></ul>'
                        '</li>'
                        '<li>凶恶贪婪的人</li>'
                        '</ol>'
                    )
                }
            }
        }
        mock_get.return_value = mock_resp

        res = WiktionaryClient().lookup_zh("饕", lang_hint="zh-CN")
        self.assertIsNotNone(res)
        assert res is not None
        # 漢語 must take priority over earlier 跨語言 section
        self.assertEqual(res.language_section, "漢語")
        self.assertIn(("汉语拼音", "tāo"), res.phonetics)
        self.assertIn(("注音", "ㄊㄠ"), res.phonetics)
        self.assertEqual(res.source, "中文维基词典 (zh.wiktionary.org)")
        self.assertTrue(res.source_url.startswith("https://zh.wiktionary.org/wiki/"))
        self.assertEqual(len(res.entries), 1)
        self.assertEqual(res.entries[0].definitions, ["贪财；贪食", "凶恶贪婪的人"])
        self.assertEqual(res.entries[0].source, "中文维基词典 (zh.wiktionary.org)")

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
        self.assertEqual(res.word_entries[0].source, "大模型 (test-model)")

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

    def test_manager_hanzi_and_non_english_source_routing(self) -> None:
        from desk_translate.translators.wiktionary import WiktionaryPhonetics
        from desk_translate.translators.youdao_dict import YoudaoDictData

        cfg = AppConfig(provider="google")
        manager = TranslationManager(cfg)

        # 1. Hanzi multi-source merging & pinyin deduplication
        google_hanzi = TranslationResult(
            source_text="行",
            translated_text="OK",
            provider_id="google",
            provider_name="Google 翻译",
            detected_lang="zh-CN",
            target_lang="en",
            is_word=True,
            phonetic="Xíng",
            word_entries=[
                WordEntry(part_of_speech="动词", definitions=["walk"], source="Google 词典")
            ],
        )
        yd_hanzi = YoudaoDictData(
            phonetics=[("汉语拼音", "háng / xíng")],
            word_entries=[
                WordEntry(
                    part_of_speech="háng · 名词",
                    definitions=["行列"],
                    source="《现代汉语规范词典》（有道词典）",
                    source_url="https://dict.youdao.com/result?word=%E8%A1%8C",
                )
            ],
            reading_guide="读háng表行列；读xíng表行走。",
            reading_guide_source="《现代汉语规范词典》（有道词典）",
        )
        zh_wikt_hanzi = WiktionaryPhonetics(
            language_section="漢語",
            phonetics=[("汉语拼音", "xíng"), ("注音", "ㄒㄧㄥˊ")],
            entries=[
                WordEntry(
                    part_of_speech="釋義",
                    definitions=["道路；行走"],
                    source="中文维基词典 (zh.wiktionary.org)",
                    source_url="https://zh.wiktionary.org/wiki/%E8%A1%8C",
                )
            ],
            source="中文维基词典 (zh.wiktionary.org)",
            source_url="https://zh.wiktionary.org/wiki/%E8%A1%8C",
        )

        with (
            patch.object(manager.get_provider("google"), "translate", return_value=google_hanzi),
            patch.object(manager._youdao_dict, "lookup", return_value=yd_hanzi),
            patch.object(manager._wiktionary, "lookup_zh", return_value=zh_wikt_hanzi),
            patch.object(manager._wiktionary, "lookup", return_value=None),
        ):
            res = manager.translate("行", provider_id="google", source_lang="auto", target_lang="auto")

        self.assertEqual(res.phonetic, "háng / xíng")
        # Duplicate single-reading 'xíng' must be deduplicated against 'háng / xíng'
        py_vals = [v for lbl, v in res.phonetics_list if lbl == "汉语拼音"]
        self.assertEqual(py_vals, ["háng / xíng"])
        self.assertIn(("注音", "ㄒㄧㄥˊ"), res.phonetics_list)
        self.assertEqual(res.reading_guide_source, "《现代汉语规范词典》（有道词典）")
        sources = [e.source for e in res.word_entries]
        self.assertEqual(
            sources,
            [
                "《现代汉语规范词典》（有道词典）",
                "中文维基词典 (zh.wiktionary.org)",
                "Google 词典",
            ],
        )
        self.assertTrue(any(lbl == "汉语朗读" for lbl, _ in res.audio_urls))

        # 2. French ASCII word 'bonjour' must NOT pull English FreeDictionary entries
        google_fr = TranslationResult(
            source_text="bonjour",
            translated_text="早上好",
            provider_id="google",
            provider_name="Google 翻译",
            detected_lang="fr",
            target_lang="zh-CN",
            is_word=True,
        )
        wikt_fr = WiktionaryPhonetics(
            language_section="French",
            phonetics=[("French IPA", "/bɔ̃.ʒuʁ/")],
            entries=[
                WordEntry(
                    part_of_speech="Interjection",
                    definitions=["hello; good morning"],
                    source="Wiktionary (en.wiktionary.org)",
                    source_url="https://en.wiktionary.org/wiki/bonjour",
                )
            ],
            source="Wiktionary (en.wiktionary.org)",
            source_url="https://en.wiktionary.org/wiki/bonjour",
        )
        with (
            patch.object(manager.get_provider("google"), "translate", return_value=google_fr),
            patch.object(manager._youdao_dict, "lookup", return_value=None),
            patch.object(manager._dictionary, "lookup") as mock_en_dict,
            patch.object(manager._wiktionary, "lookup_zh", return_value=None),
            patch.object(manager._wiktionary, "lookup", return_value=wikt_fr),
        ):
            fr_res = manager.translate("bonjour", provider_id="google", source_lang="fr", target_lang="zh-CN")

        mock_en_dict.assert_not_called()
        self.assertEqual(fr_res.english_entries, [])
        self.assertEqual(len(fr_res.word_entries), 1)
        self.assertEqual(fr_res.word_entries[0].source, "Wiktionary (en.wiktionary.org)")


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

    def test_popup_render_hanzi_and_source_attribution(self) -> None:
        cfg = AppConfig()
        manager = TranslationManager(cfg)
        popup = TranslatePopup(cfg, manager)

        # 1. Hanzi lookup renders '汉字词典' badge, polyphone guide, and explicit sources
        popup._render_result(
            TranslationResult(
                source_text="行",
                translated_text="OK",
                provider_id="google",
                provider_name="Google 翻译",
                detected_lang="zh-CN",
                target_lang="en",
                is_word=True,
                phonetic="háng / xíng",
                phonetics_list=[("汉语拼音", "háng / xíng"), ("注音", "ㄒㄧㄥˊ")],
                reading_guide="读háng表行列；读xíng表行走。",
                reading_guide_source="《现代汉语规范词典》（有道词典）",
                word_entries=[
                    WordEntry(
                        part_of_speech="háng · 名词",
                        definitions=["行列"],
                        source="《现代汉语规范词典》（有道词典）",
                        source_url="https://dict.youdao.com/result?word=%E8%A1%8C",
                    ),
                    WordEntry(
                        part_of_speech="釋義",
                        definitions=["道路"],
                        source="中文维基词典 (zh.wiktionary.org)",
                        source_url="https://zh.wiktionary.org/wiki/%E8%A1%8C",
                    ),
                    WordEntry(
                        part_of_speech="动词",
                        definitions=["walk"],
                        source="Google 词典",
                    ),
                ],
            )
        )
        self.assertEqual(popup._mode_badge.text(), "汉字词典")
        self.assertFalse(popup._dict_card.isHidden())
        hanzi_html = popup._dict_view.toHtml()
        self.assertIn("读音辨析", hanzi_html)
        self.assertIn("来源：《现代汉语规范词典》（有道词典）", hanzi_html)
        self.assertIn("来源：中文维基词典 (zh.wiktionary.org)", hanzi_html)
        self.assertIn("来源：Google 词典", hanzi_html)

        # 2. English/multilingual word renders '单词词典' and sources for both word & English entries
        popup._render_result(
            TranslationResult(
                source_text="ephemeral",
                translated_text="短暂的",
                provider_id="google",
                provider_name="Google 翻译",
                detected_lang="en",
                target_lang="zh-CN",
                is_word=True,
                phonetic="/ɪˈfemərəl/",
                word_entries=[
                    WordEntry(
                        part_of_speech="adj.",
                        definitions=["短暂的"],
                        source="有道词典",
                        source_url="https://dict.youdao.com/result?word=ephemeral",
                    )
                ],
                english_entries=[
                    WordEntry(
                        part_of_speech="adjective",
                        definitions=["Lasting for a short period of time."],
                        source="Free Dictionary API (Wiktionary)",
                        source_url="https://en.wiktionary.org/wiki/ephemeral",
                    )
                ],
            )
        )
        self.assertEqual(popup._mode_badge.text(), "单词词典")
        en_html = popup._dict_view.toHtml()
        self.assertIn("来源：有道词典", en_html)
        self.assertIn("来源：Free Dictionary API (Wiktionary)", en_html)

        popup.close()

    def test_history_store_and_dialog(self) -> None:
        import sqlite3
        import time

        from desk_translate.history import HistoryRecord, HistoryStore
        from desk_translate.ui.history_dialog import HistoryDialog
        from desk_translate.win_hotkey import WindowsGlobalHotkey

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1. Verify legacy history.json auto-migrates into SQLite history.db
            legacy_json = tmp_dir / "history.json"
            legacy_json.write_text(
                json.dumps(
                    [
                        {
                            "source_text": "legacy_word",
                            "translated_text": "旧词",
                            "phonetic": "/ˈleɡəsi/",
                            "detected_lang": "en",
                            "target_lang": "zh-CN",
                            "is_word": True,
                            "starred": True,
                            "timestamp": time.time() - 40 * 86400,
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            store = HistoryStore(legacy_json)
            self.assertEqual(store.db_path, tmp_dir / "history.db")
            self.assertTrue(store.db_path.exists())
            self.assertTrue(store.is_starred("legacy_word"))

            # 2. Add Hanzi & English records with rich definitions/sources and verify query_count upsert
            store.add(
                HistoryRecord(
                    source_text="ephemeral",
                    translated_text="短暂的",
                    phonetic="/ɪˈfemərəl/",
                    detected_lang="en",
                    target_lang="zh-CN",
                    is_word=True,
                    sources="有道词典 / Free Dictionary API (Wiktionary)",
                    definitions=[
                        {"pos": "adj.", "definitions": ["短暂的"], "source": "有道词典"}
                    ],
                )
            )
            # Querying same word again increments query_count and preserves starred status
            self.assertFalse(store.is_starred("ephemeral"))
            self.assertTrue(store.toggle_star("ephemeral"))
            self.assertTrue(store.is_starred("ephemeral"))
            updated = store.add(
                HistoryRecord(
                    source_text="ephemeral",
                    translated_text="短暂的",
                    phonetic="/ɪˈfemərəl/",
                    detected_lang="en",
                    target_lang="zh-CN",
                    is_word=True,
                )
            )
            self.assertEqual(updated.query_count, 2)
            self.assertTrue(updated.starred)
            self.assertIn("有道词典", updated.sources)

            store.add(
                HistoryRecord(
                    source_text="行",
                    translated_text="OK",
                    phonetic="háng / hàng / xíng / héng",
                    detected_lang="zh-CN",
                    target_lang="en",
                    is_word=True,
                    sources="《现代汉语规范词典》（有道词典）",
                    definitions=[
                        {
                            "pos": "háng · 名词",
                            "definitions": ["行列"],
                            "source": "《现代汉语规范词典》（有道词典）",
                        }
                    ],
                )
            )
            store.add(
                HistoryRecord(
                    source_text="old_unstarred",
                    translated_text="旧记录",
                    detected_lang="en",
                    target_lang="zh-CN",
                    is_word=True,
                    timestamp=time.time() - 15 * 86400,
                )
            )

            # Verify multi-format export (Markdown / CSV / JSON / SQLite backup)
            md = store.export_markdown(starred_only=True)
            self.assertIn("ephemeral", md)
            self.assertIn("/ɪˈfemərəl/", md)
            self.assertIn("有道词典", md)

            csv_out = store.export_csv(starred_only=False)
            self.assertTrue(csv_out.startswith("\ufeff"))
            self.assertIn("《现代汉语规范词典》（有道词典）", csv_out)
            self.assertIn("háng / hàng / xíng / héng", csv_out)

            json_out = json.loads(store.export_json(starred_only=False))
            self.assertEqual(json_out["count"], 4)

            backup_db = tmp_dir / "backup.db"
            store.export_sqlite(backup_db)
            self.assertTrue(backup_db.exists())
            conn = sqlite3.connect(str(backup_db))
            try:
                cnt = conn.execute("SELECT COUNT(*) FROM query_history").fetchone()[0]
                self.assertEqual(cnt, 4)
            finally:
                conn.close()

            # 3. Verify HistoryDialog manual checkbox selection, checked-only export, and selective cleanup
            hdlg = HistoryDialog(store)
            self.assertEqual(hdlg._table.rowCount(), 4)
            hdlg.select_unstarred()
            checked_sources = {r.source_text for r in hdlg.checked_records()}
            self.assertEqual(checked_sources, {"行", "old_unstarred"})

            # Export ONLY manually checked records to JSON & Markdown
            sel_json = tmp_dir / "selected.json"
            exported_n = hdlg.export_records("json", sel_json, checked_only=True)
            self.assertEqual(exported_n, 2)
            sel_payload = json.loads(sel_json.read_text(encoding="utf-8"))
            self.assertEqual({r["source_text"] for r in sel_payload["records"]}, {"行", "old_unstarred"})

            # Manually delete ONLY the checked records
            removed = hdlg.delete_checked_records(confirm=False)
            self.assertEqual(removed, 2)
            self.assertEqual(hdlg._table.rowCount(), 2)
            remaining = {r.source_text for r in store.list_records()}
            self.assertEqual(remaining, {"ephemeral", "legacy_word"})

            # Verify time-based & full cleanup helpers
            store.add(
                HistoryRecord(
                    source_text="stale_item",
                    translated_text="过期项",
                    timestamp=time.time() - 10 * 86400,
                )
            )
            self.assertEqual(store.clear_older_than(7, keep_starred=True), 1)
            self.assertEqual(store.clear_all(), 2)
            self.assertEqual(store.get_stats()["total"], 0)
            hdlg.close()

            # 4. Verify TranslatePopup._on_translation_done persists definitions & sources into SQLite
            cfg = AppConfig()
            mgr = TranslationManager(cfg)
            popup = TranslatePopup(cfg, mgr, history_store=store)
            popup._seq = 1
            popup._on_translation_done(
                1,
                TranslationResult(
                    source_text="渊",
                    translated_text="deep",
                    provider_id="google",
                    provider_name="Google 翻译",
                    detected_lang="zh-CN",
                    target_lang="en",
                    is_word=True,
                    phonetic="yuān",
                    word_entries=[
                        WordEntry(
                            part_of_speech="名词",
                            definitions=["深潭；深池"],
                            source="《现代汉语规范词典》（有道词典）",
                            source_url="https://dict.youdao.com/result?word=%E6%B8%8A",
                        )
                    ],
                ),
            )
            saved = store.list_records()
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].source_text, "渊")
            self.assertEqual(saved[0].phonetic, "yuān")
            self.assertIn("《现代汉语规范词典》（有道词典）", saved[0].sources)
            self.assertEqual(saved[0].definitions[0]["definitions"], ["深潭；深池"])
            popup.close()

        mods, vk = WindowsGlobalHotkey.parse_shortcut("Ctrl+Alt+T")
        self.assertTrue(mods & WindowsGlobalHotkey.MOD_CONTROL)
        self.assertTrue(mods & WindowsGlobalHotkey.MOD_ALT)
        self.assertEqual(vk, ord("T"))

    def test_mouse_trigger_caps_and_quick_pill(self) -> None:
        import ctypes
        import sys

        from desk_translate.mouse_trigger import (
            _BTN_LEFT,
            _BTN_RIGHT,
            _caps_has_key,
            is_selection_gesture,
        )
        from desk_translate.ui.quick_pill import QuickTranslatePill

        # Bitmask with BTN_LEFT (272) and BTN_RIGHT (273) set: (1<<272)|(1<<273) = 0x30000 << 256
        mask_64 = "30000 0 0 0 0"
        self.assertTrue(_caps_has_key(mask_64, _BTN_LEFT))
        self.assertTrue(_caps_has_key(mask_64, _BTN_RIGHT))
        self.assertFalse(_caps_has_key("0 0 0 0 0", _BTN_RIGHT))

        # Windows 11 selection gesture detection: drag, double-click, ignore ordinary single click
        self.assertTrue(is_selection_gesture((100, 100), (160, 102), None, 0.0, 1.0))  # drag
        self.assertFalse(is_selection_gesture((100, 100), (102, 101), None, 0.0, 1.0))  # single click
        self.assertTrue(
            is_selection_gesture((100, 100), (101, 100), (100, 100), 1.0, 1.25)  # double click
        )
        self.assertFalse(
            is_selection_gesture((100, 100), (101, 100), (100, 100), 1.0, 2.0)  # slow second click
        )

        # Verify Win64 SendInput INPUT struct size & live Win32 API bindings on Windows CI
        if sys.platform == "win32":
            from desk_translate.mouse_trigger import _Win32API

            api = _Win32API()
            if ctypes.sizeof(ctypes.c_void_p) == 8:
                self.assertEqual(ctypes.sizeof(api.INPUT), 40)
            self.assertIsInstance(api.is_key_down(api.VK_LBUTTON), bool)
            self.assertEqual(len(api.cursor_pos()), 2)
            self.assertGreaterEqual(api.foreground_pid(), 0)
            self.assertGreaterEqual(api.cursor_window_pid(), 0)
            self.assertIsInstance(api.is_own_process_active(os.getpid()), bool)

        pill = QuickTranslatePill(theme="light")
        captured: list[str] = []
        pill.translate_requested.connect(captured.append)
        pill.show_for_text("ephemeral", timeout_ms=5000)
        self.assertEqual(pill._action_btn.text(), "译")
        self.assertIn("ephemeral", pill._action_btn.toolTip())
        pill._on_clicked()
        self.assertEqual(captured, ["ephemeral"])
        pill.close()

    def test_vocab_language_categories_and_post_translate_nav(self) -> None:
        import time

        from desk_translate.history import (
            HistoryRecord,
            HistoryStore,
            classify_record_language,
        )
        from desk_translate.ui.history_dialog import HistoryDialog

        # 1. Language normalization across engine formats (ISO codes, locales, Chinese/English names, ancient)
        self.assertEqual(classify_record_language("zh-CN"), ("zh", "中文 / 汉字"))
        self.assertEqual(classify_record_language("zh-TW"), ("zh", "中文 / 汉字"))
        self.assertEqual(classify_record_language("简体中文"), ("zh", "中文 / 汉字"))
        self.assertEqual(classify_record_language("en-US"), ("en", "英语"))
        self.assertEqual(classify_record_language("ja"), ("ja", "日语"))
        self.assertEqual(classify_record_language("ko"), ("ko", "韩语"))
        self.assertEqual(classify_record_language("de"), ("de", "德语"))
        self.assertEqual(classify_record_language("fr"), ("fr", "法语"))
        self.assertEqual(classify_record_language("lzh"), ("ancient", "古文字 / 古典语"))
        self.assertEqual(classify_record_language("古典拉丁语", is_ancient=True), ("ancient", "古文字 / 古典语"))
        self.assertEqual(classify_record_language("", source_text="こんにちは"), ("ja", "日语"))

        with tempfile.TemporaryDirectory() as tmp:
            store = HistoryStore(Path(tmp) / "vocab.db")
            samples = [
                HistoryRecord(source_text="ephemeral", translated_text="短暂的", detected_lang="en", is_word=True, starred=True),
                HistoryRecord(source_text="serendipity", translated_text="意外之喜", detected_lang="en-US", is_word=True, starred=True),
                HistoryRecord(source_text="行", translated_text="walk / row", detected_lang="zh-CN", is_word=True, starred=True),
                HistoryRecord(source_text="日本語", translated_text="日语", detected_lang="ja", is_word=True, starred=True),
                HistoryRecord(source_text="Carpe diem", translated_text="把握当下", detected_lang="la", is_word=False, is_ancient=True, starred=True),
                HistoryRecord(source_text="unstarred_de", translated_text="街道", detected_lang="de", is_word=True, starred=False),
            ]
            for rec in samples:
                store.add(rec)

            # Starred vocabulary language categories should exclude unstarred German word
            vocab_cats = store.list_language_categories(starred_only=True)
            cat_map = {cid: (lbl, cnt) for cid, lbl, cnt in vocab_cats}
            self.assertEqual(cat_map["en"], ("英语", 2))
            self.assertEqual(cat_map["zh"], ("中文 / 汉字", 1))
            self.assertEqual(cat_map["ja"], ("日语", 1))
            self.assertEqual(cat_map["ancient"], ("古文字 / 古典语", 1))
            self.assertNotIn("de", cat_map)

            # Filtering by lang_category merges 'en' and 'en-US'
            en_vocab = store.list_records(starred_only=True, lang_category="en")
            self.assertEqual({r.source_text for r in en_vocab}, {"ephemeral", "serendipity"})

            # Grouped Markdown export contains language section headers
            grouped_md = store.export_markdown(starred_only=True, group_by_lang=True)
            self.assertIn("## 英语（2 条）", grouped_md)
            self.assertIn("## 中文 / 汉字（1 条）", grouped_md)
            self.assertIn("## 日语（1 条）", grouped_md)
            self.assertIn("## 古文字 / 古典语（1 条）", grouped_md)

            # HistoryDialog language category pills in '★ 生词本' tab filter cleanly
            hdlg = HistoryDialog(store)
            hdlg.set_tab(2)  # ★ 生词本
            self.assertEqual(hdlg._table.rowCount(), 5)
            self.assertIn("en", hdlg._panel._lang_chips)
            self.assertIn("zh", hdlg._panel._lang_chips)
            self.assertIn("ja", hdlg._panel._lang_chips)
            hdlg.set_lang_category("en")
            self.assertEqual(hdlg._table.rowCount(), 2)
            hdlg.set_lang_category("ja")
            self.assertEqual(hdlg._table.rowCount(), 1)
            hdlg.set_lang_category("all")
            self.assertEqual(hdlg._table.rowCount(), 5)
            hdlg.close()

            # TranslatePopup: async daemon translation completes cleanly and sidebar switches to 生词本 & 查词库 without freezing
            cfg = AppConfig()
            mgr = TranslationManager(cfg)
            popup = TranslatePopup(cfg, mgr, history_store=store)
            fake_res = TranslationResult(
                source_text="bonjour",
                translated_text="你好",
                provider_id="google",
                provider_name="Google 翻译",
                detected_lang="fr",
                target_lang="zh-CN",
                is_word=True,
                phonetic="/bɔ̃.ʒuʁ/",
                word_entries=[
                    WordEntry(part_of_speech="感叹词", definitions=["你好；早上好"], source="现代法汉汉法词典")
                ],
            )
            with patch.object(mgr, "translate", return_value=fake_res):
                popup.show_and_translate("bonjour", near_cursor=False)
                deadline = time.monotonic() + 3.0
                while popup._last_result is None and time.monotonic() < deadline:
                    self._app.processEvents()
                    time.sleep(0.01)

            self.assertIsNotNone(popup._last_result)
            self.assertEqual(popup._mode_badge.text(), "单词词典")
            self.assertFalse(popup._dict_card.isHidden())

            # Immediately switch from translation result -> 生词本 -> language filter -> 查词库 -> 翻译
            popup._switch_nav("vocab")
            self._app.processEvents()
            self.assertEqual(popup._stack.currentIndex(), 1)
            assert popup._history_panel is not None
            self.assertEqual(popup._history_panel._tab_index, 2)
            popup._history_panel.set_lang_category("en")
            self.assertEqual(popup._history_panel._table.rowCount(), 2)

            popup._switch_nav("history")
            self._app.processEvents()
            self.assertEqual(popup._stack.currentIndex(), 1)
            self.assertEqual(popup._history_panel._tab_index, 0)
            self.assertEqual(popup._history_panel._table.rowCount(), 7)  # 6 initial + bonjour

            popup._switch_nav("translate")
            self._app.processEvents()
            self.assertEqual(popup._stack.currentIndex(), 0)
            popup.close()


if __name__ == "__main__":
    unittest.main()
