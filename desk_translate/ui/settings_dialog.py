"""Settings dialog for DeskTranslate (General + LLM Model Management)."""

from __future__ import annotations

from copy import deepcopy

from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import SUPPORTED_LANGUAGES, TARGET_LANGUAGES, AppConfig, LLMModelProfile
from ..translators import TranslationManager


class SettingsDialog(QDialog):
    """Modal dialog for editing translation, phonetics, and LLM preferences."""

    def __init__(
        self,
        config: AppConfig,
        manager: TranslationManager,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("DeskTranslate 设置")
        self.setMinimumWidth(480)
        self._config = config
        self._manager = manager
        self._profiles_copy: list[LLMModelProfile] = deepcopy(config.llm_profiles)
        self._current_profile_idx: int = 0

        layout = QVBoxLayout(self)
        tabs = QTabWidget(self)
        tabs.addTab(self._build_general_tab(), "常规与翻译")
        tabs.addTab(self._build_llm_tab(), "大模型 (LLM) 配置")
        layout.addWidget(tabs)

        buttons = QDialogButtonBox(
            QDialogButtonBox.Save | QDialogButtonBox.Cancel,
            parent=self,
        )
        buttons.button(QDialogButtonBox.Save).setText("保存")
        buttons.button(QDialogButtonBox.Cancel).setText("取消")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _build_general_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        form = QFormLayout()

        # Default provider
        self._provider_combo = QComboBox(tab)
        for p in self._manager.list_providers():
            self._provider_combo.addItem(f"{p.provider_name}", p.provider_id)
        idx = self._provider_combo.findData(self._config.provider)
        if idx >= 0:
            self._provider_combo.setCurrentIndex(idx)
        form.addRow("默认翻译源:", self._provider_combo)

        # Source language
        self._source_combo = QComboBox(tab)
        for code, label in SUPPORTED_LANGUAGES:
            self._source_combo.addItem(label, code)
        s_idx = self._source_combo.findData(self._config.source_lang)
        if s_idx >= 0:
            self._source_combo.setCurrentIndex(s_idx)
        form.addRow("默认源语言:", self._source_combo)

        # Target language
        self._target_combo = QComboBox(tab)
        for code, label in TARGET_LANGUAGES:
            self._target_combo.addItem(label, code)
        t_idx = self._target_combo.findData(self._config.target_lang)
        if t_idx >= 0:
            self._target_combo.setCurrentIndex(t_idx)
        form.addRow("目标语言:", self._target_combo)

        # Clipboard trigger mode
        self._clip_combo = QComboBox(tab)
        self._clip_combo.addItem("双按 Ctrl+C 弹出翻译（推荐，防误触）", "double_copy")
        self._clip_combo.addItem("单次 Ctrl+C 自动弹出翻译", "single_copy")
        self._clip_combo.addItem("关闭剪贴板监听（仅浏览器右键与快捷键）", "off")
        c_idx = self._clip_combo.findData(self._config.clipboard_mode)
        if c_idx >= 0:
            self._clip_combo.setCurrentIndex(c_idx)
        form.addRow("剪贴板触发:", self._clip_combo)

        # Theme
        self._theme_combo = QComboBox(tab)
        self._theme_combo.addItem("深色模式 (Dark)", "dark")
        self._theme_combo.addItem("浅色模式 (Light)", "light")
        th_idx = self._theme_combo.findData(self._config.theme)
        if th_idx >= 0:
            self._theme_combo.setCurrentIndex(th_idx)
        form.addRow("弹窗主题:", self._theme_combo)

        # Multilingual Wiktionary phonetics & audio
        self._wikt_check = QCheckBox(
            "多语种音标与真人发音（德/韩/日/希腊/克丘亚/纳瓦特尔/拉丁/古汉语等）",
            tab,
        )
        self._wikt_check.setChecked(self._config.enable_wiktionary)
        form.addRow("Wiktionary:", self._wikt_check)

        # Word dictionary enrichment
        self._word_dict_check = QCheckBox("英文单词加载英英释义、例句与近义词", tab)
        self._word_dict_check.setChecked(self._config.enable_word_dict)
        form.addRow("英语词典:", self._word_dict_check)

        # Auto-LLM for ancient / unconventional
        self._auto_llm_check = QCheckBox(
            "遇到古文字/文言文/小语种时，自动路由至已配置的大模型",
            tab,
        )
        self._auto_llm_check.setChecked(self._config.auto_llm_for_unconventional)
        form.addRow("智能大模型:", self._auto_llm_check)

        # Auto-hide on blur
        self._blur_check = QCheckBox("未固定时，点击弹窗外部自动隐藏", tab)
        self._blur_check.setChecked(self._config.auto_hide_on_blur)
        form.addRow("自动隐藏:", self._blur_check)

        # Windows global hotkey
        self._hotkey_edit = QLineEdit(tab)
        self._hotkey_edit.setText(self._config.win_global_hotkey)
        self._hotkey_edit.setPlaceholderText("例如 Alt+T 或 Ctrl+Alt+T（Windows 生效）")
        form.addRow("全局快捷键:", self._hotkey_edit)

        # Autostart at login
        self._autostart_check = QCheckBox("开机自动在后台启动", tab)
        self._autostart_check.setChecked(self._config.autostart)
        form.addRow("开机自启:", self._autostart_check)

        # Local HTTP port
        self._port_spin = QSpinBox(tab)
        self._port_spin.setRange(1024, 65535)
        self._port_spin.setValue(self._config.http_port)
        form.addRow("本地服务端口:", self._port_spin)

        layout.addLayout(form)
        layout.addStretch(1)
        return tab

    def _build_llm_tab(self) -> QWidget:
        tab = QWidget(self)
        layout = QVBoxLayout(tab)
        form = QFormLayout()

        self._profile_combo = QComboBox(tab)
        for idx, prof in enumerate(self._profiles_copy):
            self._profile_combo.addItem(prof.name, prof.id)
            if prof.id == self._config.active_llm_profile_id:
                self._current_profile_idx = idx
        self._profile_combo.setCurrentIndex(self._current_profile_idx)
        self._profile_combo.currentIndexChanged.connect(self._on_profile_switched)
        form.addRow("当前选用模型:", self._profile_combo)

        self._model_edit = QLineEdit(tab)
        form.addRow("模型名称 (model):", self._model_edit)

        self._url_edit = QLineEdit(tab)
        form.addRow("API Base URL:", self._url_edit)

        key_row = QHBoxLayout()
        self._key_edit = QLineEdit(tab)
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("填入 API Key（本地 Ollama 无需真实 Key）")
        key_row.addWidget(self._key_edit, 1)

        self._toggle_key_btn = QPushButton("显示", tab)
        self._toggle_key_btn.setFixedWidth(56)
        self._toggle_key_btn.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self._toggle_key_btn)
        form.addRow("API Key:", key_row)

        layout.addLayout(form)

        tip = QLabel(
            "说明：\n"
            "• 支持任意 OpenAI 兼容接口（DeepSeek / OpenAI / Gemini / 通义千问 / 智谱 / 本地 Ollama / OpenRouter）。\n"
            "• 非常适合古汉语（文言文+中古/上古音拟音）、拉丁语、古希腊语、梵语、克丘亚语、纳瓦特尔语等非常规翻译。\n"
            "• 配置完成后，可在翻译弹窗顶部直接切换为「大模型翻译 (LLM)」，或开启自动路由。"
        )
        tip.setWordWrap(True)
        tip.setStyleSheet("color: #6B7280; font-size: 11.5px; margin-top: 8px; line-height: 1.5;")
        layout.addWidget(tip)
        layout.addStretch(1)

        self._load_profile_into_fields(self._current_profile_idx)
        return tab

    def _save_fields_to_current_profile(self) -> None:
        if 0 <= self._current_profile_idx < len(self._profiles_copy):
            p = self._profiles_copy[self._current_profile_idx]
            p.model = self._model_edit.text().strip() or p.model
            p.base_url = self._url_edit.text().strip() or p.base_url
            p.api_key = self._key_edit.text().strip()

    def _load_profile_into_fields(self, idx: int) -> None:
        if 0 <= idx < len(self._profiles_copy):
            p = self._profiles_copy[idx]
            self._model_edit.setText(p.model)
            self._url_edit.setText(p.base_url)
            self._key_edit.setText(p.api_key)

    def _on_profile_switched(self, new_idx: int) -> None:
        self._save_fields_to_current_profile()
        self._current_profile_idx = new_idx
        self._load_profile_into_fields(new_idx)

    def _toggle_key_visibility(self) -> None:
        if self._key_edit.echoMode() == QLineEdit.Password:
            self._key_edit.setEchoMode(QLineEdit.Normal)
            self._toggle_key_btn.setText("隐藏")
        else:
            self._key_edit.setEchoMode(QLineEdit.Password)
            self._toggle_key_btn.setText("显示")

    def apply_to_config(self) -> AppConfig:
        self._save_fields_to_current_profile()
        self._config.provider = self._provider_combo.currentData()
        self._config.source_lang = self._source_combo.currentData()
        self._config.target_lang = self._target_combo.currentData()
        self._config.clipboard_mode = self._clip_combo.currentData()
        self._config.theme = self._theme_combo.currentData()
        self._config.enable_wiktionary = self._wikt_check.isChecked()
        self._config.enable_word_dict = self._word_dict_check.isChecked()
        self._config.auto_llm_for_unconventional = self._auto_llm_check.isChecked()
        self._config.auto_hide_on_blur = self._blur_check.isChecked()
        self._config.win_global_hotkey = self._hotkey_edit.text().strip() or "Alt+T"
        self._config.autostart = self._autostart_check.isChecked()
        self._config.http_port = self._port_spin.value()
        self._config.llm_profiles = self._profiles_copy
        self._config.active_llm_profile_id = self._profile_combo.currentData()
        return self._config
