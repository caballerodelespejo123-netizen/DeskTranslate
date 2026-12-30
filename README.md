# DeskTranslate — 全平台极简翻译与查词工作台（Linux / Windows 11 / Android / iOS）

采用 macOS 霜白极简双栏工作台风格（支持浅色/深色一键切换），集成了**多引擎/大模型翻译**、**汉字读音与权威词典释义**、**全语种词典来源标注**、**47 种古文字与小语种支持**，以及**本地 SQLite 查词数据库（支持手动勾选清理与多格式导出）**。

## 核心功能

- **桌面全应用右键悬浮「译」快捷翻译**：
  - 在任意桌面应用中划选文字后右键单击，光标旁无闪烁浮出 28×28 小巧「`译`」图标，点击即翻（支持 Linux Wayland/X11 与 Windows 11，无其他冗余触发干扰）
- **全新双栏霜白极简 UI**：
  - 左侧可折叠导航栏（翻译 / 生词本 / 查词库 / 设置）、顶部快速搜词（`Ctrl+K`）与浅色/深色一键切换（`☀ / ☾`）
  - 左右双栏白卡即时对照（带字数统计与一键复制/收藏）+ 底部独立「词典释义与来源」卡片
- **汉字读音与全语种来源标注**：
  - 汉字查词自动聚合 **《现代汉语规范词典》（有道词典）** + **中文维基词典 (`zh.wiktionary.org`)** + **Wiktionary**，提供完整多音字拼音、注音、异体字、读音辨析与汉语朗读
  - 所有语种（中/英/日/韩/德/法/西/俄/古文字等）词典释义均显式标明来源与可点击词条链接
- **本地查词数据库与按语言分类的生词本（可导出 / 可手动勾选清理）**：
  - 桌面端内置 **SQLite (`history.db`)**，移动端内置 **IndexedDB (`DeskTranslateDB`)**，完整留存原文、音标/拼音、译文、词典释义、来源与查询次数
  - **生词本与查词库支持按语言类型自动分类**（顶部一键语言分类标签：`英语`、`中文 / 汉字`、`日语`、`韩语`、`德语`、`法语`、`古文字 / 古典语`等，带实时词条统计与按语言分组导出）
  - 支持多选复选框（全选 / 取消 / 反选 / 勾选未收藏）手动清理、按时间批量清理、清空词库，以及 **Markdown（支持按语言分类） / CSV / JSON / SQLite `.db`** 多格式导出
- **多翻译源 + 自选大模型 (LLM)**：
  - 免费源：Google 翻译、Bing 微软翻译、MyMemory 翻译
  - 大模型：DeepSeek、OpenAI、Google Gemini、通义千问 Qwen、智谱 GLM、本地 Ollama（免 Key）及自定义 OpenAI 兼容接口

---

## 多平台打包与下载

推送标签（如 `v1.4.3`）后，[.github/workflows/build-release.yml](.github/workflows/build-release.yml) 会自动在 GitHub Actions 构建并发布以下全部平台产物（可在仓库 **Releases** 或 **Actions → Artifacts** 直接下载）：

| 平台 | 安装包 / 产物 | 本地构建方式 |
| --- | --- | --- |
| **Linux (Ubuntu / Debian)** | `desktranslate_1.4.3_all.deb` | `bash scripts/build_linux.sh` |
| **Linux (通用便携 / 独立版)** | `DeskTranslate-Linux-1.4.3.tar.gz` / `DeskTranslate-Linux-x86_64-standalone.tar.gz` | `bash scripts/build_linux.sh` / `pyinstaller DeskTranslate.spec` |
| **Android** | `DeskTranslate-Android.apk` | `cd mobile && npm install && npm run build:android` |
| **iOS** | `DeskTranslate-iOS-unsigned.ipa`（支持 AltStore / SideStore / TrollStore / Sideloadly 侧载，或用 Xcode 打开 `mobile/ios/App` 真机签名） | GitHub Actions `macos-15-intel` 自动构建 / macOS Xcode |
| **Windows 11** | `DeskTranslate-Win11.zip`（含 `DeskTranslate.exe` + 浏览器扩展） | 双击 `build_win11.bat` 或 GitHub Actions `windows-latest` |

### Linux 快速安装与运行

```bash
# 方式一：安装 .deb 包（Ubuntu / Debian）
sudo apt install ./dist/desktranslate_1.4.3_all.deb
desktranslate --show

# 方式二：源码直接运行
python3 main.py --show
```

### 运行单元测试

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```
