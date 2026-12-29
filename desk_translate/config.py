"""Configuration management for DeskTranslate."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .platform_utils import get_config_dir


CONFIG_DIR = get_config_dir()
CONFIG_FILE = CONFIG_DIR / "config.json"

# Source languages: modern, minority/indigenous, and ancient scripts.
SUPPORTED_LANGUAGES = [
    ("auto", "自动检测 (Auto)"),
    # Major modern languages
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁体中文"),
    ("en", "英语 (English)"),
    ("de", "德语 (Deutsch)"),
    ("ja", "日语 (日本語)"),
    ("ko", "韩语 (한국어)"),
    ("el", "希腊语 (Ελληνικά)"),
    ("fr", "法语 (Français)"),
    ("es", "西班牙语 (Español)"),
    ("ru", "俄语 (Русский)"),
    ("ar", "阿拉伯语 (العربية)"),
    # Minority & indigenous languages
    ("qu", "克丘亚语 (Runasimi / Quechua)"),
    ("nah", "纳瓦特尔语 (Nāhuatl)"),
    ("bo", "藏语 (བོད་སྐད)"),
    ("mn", "蒙古语 (Монгол)"),
    ("eu", "巴斯克语 (Euskara)"),
    ("ga", "爱尔兰语 (Gaeilge)"),
    ("cy", "威尔士语 (Cymraeg)"),
    ("mi", "毛利语 (Te Reo Māori)"),
    ("haw", "夏威夷语 (ʻŌlelo Hawaiʻi)"),
    # Ancient languages & scripts
    ("lzh", "古汉语 / 文言文 (Classical Chinese)"),
    ("txg", "西夏文 (Tangut)"),
    ("zkt", "契丹小字 (Khitan Small Script)"),
    ("mnc", "满文 / 女真语系 (Manchu)"),
    ("xng", "八思巴文 (Phags-pa)"),
    ("otk", "古突厥文 / 鄂尔浑文 (Old Turkic)"),
    ("sog", "粟特语 (Sogdian)"),
    ("oui", "回鹘文 (Old Uyghur)"),
    ("xto", "吐火罗语 (Tocharian)"),
    ("vi-nom", "越南喃字 (Chữ Nôm)"),
    ("kaw", "卡维文 / 古爪哇语 (Kawi)"),
    ("la", "拉丁语 (Latina)"),
    ("ett", "伊特鲁里亚语 (Etruscan)"),
    ("grc", "古希腊语 (Ἀρχαία Ἑλληνική)"),
    ("gmy", "线形文字B / 迈锡尼希腊语 (Linear B)"),
    ("lab", "线形文字A / 米诺斯古文字 (Linear A)"),
    ("sa", "梵语 (संस्कृतम्)"),
    ("pi", "巴利语 (Pāli)"),
    ("pra", "婆罗米文 / 普拉克里特语 (Brahmi)"),
    ("xkh", "佉卢文 / 犍陀罗语 (Kharoshthi)"),
    ("sa-sidd", "悉昙文 (Siddham)"),
    ("ae", "阿维斯陀语 (Avestan)"),
    ("egy", "古埃及语 / 圣书体 (Egyptian)"),
    ("cop", "科普特语 (Coptic)"),
    ("gez", "吉兹语 / 古埃塞俄比亚语 (Ge'ez)"),
    ("xmr", "麦罗埃文 / 古努比亚语 (Meroitic)"),
    ("sux", "苏美尔语 / 楔形文字 (Sumerian)"),
    ("akk", "阿卡德语 / 古亚述-巴比伦楔形文字 (Akkadian / Ancient Assyrian)"),
    ("aii", "亚述语 / 亚述新阿拉姆语 (Assyrian Neo-Aramaic)"),
    ("elx", "埃兰语 (Elamite)"),
    ("peo", "古波斯语 / 楔形文字 (Old Persian)"),
    ("hit", "赫梯语 (Hittite)"),
    ("uga", "乌加里特语 (Ugaritic)"),
    ("phn", "腓尼基语 (Phoenician)"),
    ("hbo", "古希伯来语 (Biblical Hebrew)"),
    ("syc", "古典叙利亚语 / 阿拉姆语 (Syriac / Aramaic)"),
    ("arc-nbat", "纳巴泰文 (Nabataean)"),
    ("xsa", "古南阿拉伯文 / 示巴语 (Old South Arabian)"),
    ("ang", "古英语 (Old English)"),
    ("enm", "中古英语 (Middle English)"),
    ("fro", "古法语 (Old French)"),
    ("gmh", "中古高地德语 (Middle High German)"),
    ("non", "古诺尔斯语 / 卢恩文字 (Old Norse / Runic)"),
    ("got", "哥特语 (Gothic)"),
    ("cu", "古教会斯拉夫语 / 格拉哥里文 (Old Church Slavonic)"),
    ("sga", "古爱尔兰语 / 欧甘文字 (Old Irish / Ogham)"),
    ("myn", "古典玛雅语 (Classic Mayan)"),
]

TARGET_LANGUAGES = [
    ("auto", "智能互译 (非中文→中文，中文→英文)"),
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁体中文"),
    ("en", "英语 (English)"),
    ("de", "德语 (Deutsch)"),
    ("ja", "日语 (日本語)"),
    ("ko", "韩语 (한국어)"),
    ("el", "希腊语 (Ελληνικά)"),
    ("fr", "法语 (Français)"),
    ("es", "西班牙语 (Español)"),
    ("ru", "俄语 (Русский)"),
    ("la", "拉丁语 (Latina)"),
    ("lzh", "古汉语 / 文言文"),
]

ANCIENT_LANG_CODES = frozenset(
    {
        "lzh", "och", "txg", "zkt", "mnc", "xng", "otk", "sog", "oui", "xto",
        "vi-nom", "kaw",
        "la", "ett", "grc", "gmy", "lab", "sa", "pi", "pra", "xkh", "sa-sidd", "ae",
        "egy", "cop", "gez", "xmr", "sux", "akk", "elx", "peo", "hit", "uga",
        "phn", "hbo", "syc", "arc-nbat", "xsa",
        "ang", "enm", "fro", "gmh", "non", "got", "cu", "sga", "myn",
    }
)
MINORITY_LANG_CODES = frozenset({"qu", "nah", "bo", "mn", "eu", "ga", "cy", "mi", "haw", "aii"})


@dataclass
class LLMModelProfile:
    """Configuration for a selectable OpenAI-compatible LLM model."""

    id: str
    name: str
    base_url: str
    model: str
    api_key: str = ""
    requires_key: bool = True


def default_llm_profiles() -> list[LLMModelProfile]:
    """Built-in selectable LLM presets covering cloud and local Ollama models."""
    return [
        LLMModelProfile(
            id="deepseek-chat",
            name="DeepSeek Chat (deepseek-chat)",
            base_url="https://api.deepseek.com/v1",
            model="deepseek-chat",
            api_key="",
            requires_key=True,
        ),
        LLMModelProfile(
            id="openai-gpt4o-mini",
            name="OpenAI GPT-4o mini",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="",
            requires_key=True,
        ),
        LLMModelProfile(
            id="gemini-2.5-flash",
            name="Google Gemini 2.5 Flash",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai",
            model="gemini-2.5-flash",
            api_key="",
            requires_key=True,
        ),
        LLMModelProfile(
            id="qwen-plus",
            name="通义千问 Qwen-Plus",
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model="qwen-plus",
            api_key="",
            requires_key=True,
        ),
        LLMModelProfile(
            id="glm-4-flash",
            name="智谱 GLM-4-Flash",
            base_url="https://open.bigmodel.cn/api/paas/v4",
            model="glm-4-flash",
            api_key="",
            requires_key=True,
        ),
        LLMModelProfile(
            id="ollama-qwen2.5",
            name="本地 Ollama (qwen2.5:7b，免 Key)",
            base_url="http://127.0.0.1:11434/v1",
            model="qwen2.5:7b",
            api_key="ollama",
            requires_key=False,
        ),
        LLMModelProfile(
            id="custom-llm",
            name="自定义 OpenAI 兼容模型",
            base_url="https://api.openai.com/v1",
            model="gpt-4o-mini",
            api_key="",
            requires_key=True,
        ),
    ]


@dataclass
class AppConfig:
    """User-configurable settings."""

    provider: str = "google"  # google, bing, mymemory, llm
    source_lang: str = "auto"
    target_lang: str = "auto"  # "auto" => smart zh-CN <-> en
    enable_word_dict: bool = True
    enable_wiktionary: bool = True
    auto_llm_for_unconventional: bool = True
    active_llm_profile_id: str = "deepseek-chat"
    llm_profiles: list[LLMModelProfile] = field(default_factory=default_llm_profiles)
    clipboard_mode: str = "off"
    mouse_trigger_mode: str = "right_click_menu"  # "right_click_menu" or "off"
    double_copy_interval_ms: int = 700
    win_global_hotkey: str = "Alt+T"
    autostart: bool = False
    http_host: str = "127.0.0.1"
    http_port: int = 19876
    theme: str = "light"  # "light" (default frosted) or "dark"
    popup_width: int = 840
    popup_max_height: int = 640
    auto_hide_on_blur: bool = True
    request_timeout: int = 15

    def get_active_llm_profile(self) -> LLMModelProfile:
        for p in self.llm_profiles:
            if p.id == self.active_llm_profile_id:
                return p
        return self.llm_profiles[0] if self.llm_profiles else default_llm_profiles()[0]

    def has_configured_llm(self) -> bool:
        profile = self.get_active_llm_profile()
        if not profile.requires_key:
            return bool(profile.base_url and profile.model)
        return bool(profile.api_key.strip() and profile.base_url.strip() and profile.model.strip())

    @classmethod
    def load(cls, path: Path | None = None) -> "AppConfig":
        target = path or CONFIG_FILE
        if not target.exists():
            return cls()
        try:
            data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
            valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
            filtered = {k: v for k, v in data.items() if k in valid_fields}
            raw_profiles = filtered.pop("llm_profiles", None)
            cfg = cls(**filtered)
            if isinstance(raw_profiles, list) and raw_profiles:
                profiles: list[LLMModelProfile] = []
                valid_p_fields = {f.name for f in LLMModelProfile.__dataclass_fields__.values()}
                for item in raw_profiles:
                    if isinstance(item, dict):
                        pf = {k: v for k, v in item.items() if k in valid_p_fields}
                        if "id" in pf and "name" in pf and "base_url" in pf and "model" in pf:
                            profiles.append(LLMModelProfile(**pf))
                if profiles:
                    cfg.llm_profiles = profiles
            return cfg
        except Exception:
            return cls()

    def save(self, path: Path | None = None) -> None:
        target = path or CONFIG_FILE
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
