# DeskTranslate — 桌面辅助翻译工具（Windows 11 & Linux）

轻量级后台常驻桌面翻译工具（Python + PyQt5），采用 Windows 11 Fluent 风格圆角悬浮卡片，支持自选免费翻译源与**自选大模型（LLM）**、浏览器右键菜单翻译、Windows 11 原生全局快捷键/双按 `Ctrl+C` 划词翻译、**多语种音标与点击发音**、**古文字翻译与读音**，以及**生词本与翻译历史导出**。

## 核心功能

- **多翻译源 + 自选大模型自由切换**：
  - **免费免 Key 源**：Google 翻译、Bing 微软翻译、MyMemory 翻译
  - **大模型翻译 (LLM)**：内置 **DeepSeek / OpenAI (GPT-4o mini) / Google Gemini / 通义千问 Qwen / 智谱 GLM / 本地 Ollama（免 Key）/ 自定义 OpenAI 兼容接口**
  - **智能路由**：遇到古文字、文言文或小语种内容时，若已配置大模型可自动交由大模型精准翻译并给出拟音与注释
- **多语种音标与内置点击发音**：
  - 聚合 **有道词典 + Wiktionary（渲染 HTML）+ Free Dictionary + 内置离线 IPA 引擎**，支持英、德、韩、日、希腊、克丘亚、纳瓦特尔、拉丁、古汉语等语种的音标显示
  - **Windows 11 零依赖原生发音**：优先调用有道/百度/Google 语音并通过 Windows 内置 `winmm` 原生播放（无需安装 `ffmpeg`），断网时自动回退 Windows 系统语音（SAPI）；Linux 端通过 `ffmpeg + paplay` 播放
- **古文字翻译与读音**：
  - 支持拉丁语、古汉语/文言文、古希腊语、梵语、古英语、古诺尔斯语、古埃及圣书体、楔形文字等
- **实用效率功能**：
  - **生词本（★ 收藏）与翻译历史（📖）**：支持检索历史、一键重听发音、导出为 Markdown 词表
  - **一键互换语言（⇄）**、深/浅色 Fluent 主题、悬浮阴影卡片、窗口置顶（📌）、开机自启、单实例防重复启动
- **全场景触发**：
  - **浏览器原生右键菜单**：Chrome / Edge / Brave 加载 `browser_extension/` 后，选中文字右键 →「使用 DeskTranslate 翻译」
  - **Windows 11 原生全局快捷键**：默认 **`Alt+T`**（可在设置中修改），在任意软件中选中文字按快捷键自动复制并弹窗
  - **跨应用双按 `Ctrl+C`**：在 PDF / Word / IDE / 微信等任意软件中快速按两次 `Ctrl+C` 弹出翻译卡片

---

## 打包为 Windows 11 可执行程序（`DeskTranslate.exe`）

由于 PyInstaller 需在目标操作系统上编译原生 `.exe`，提供两种最省心的方式生成 `DeskTranslate-Win11.zip`：

### 方式一：在 Windows 11 本机一键打包（推荐，约 1 分钟）
1. 将整个 `translation_tools` 文件夹拷贝到 Windows 11 电脑（需安装 Python 3.10+）
2. 双击运行 **`build_win11.bat`**
3. 等待完成后，直接获取：
   - 独立可执行文件：`dist\DeskTranslate-Win11\DeskTranslate.exe`（无黑框、带图标、双击即用）
   - 完整发布包：`dist\DeskTranslate-Win11.zip`（内含 `.exe` + 浏览器右键扩展 + 说明）

### 方式二：GitHub Actions 云端自动打包（无需在 Windows 安装 Python）
本项目已内置 [.github/workflows/build-win11.yml](.github/workflows/build-win11.yml)：
1. 将项目推送到 GitHub 仓库
2. 打开仓库的 **Actions → Build Windows 11 Release**
3. 等待约 2 分钟后，在页面底部的 **Artifacts** 中直接下载 `DeskTranslate-Win11.zip`！

---

## Linux 本地运行

```bash
cd /home/liber-yy/文档/projects/开发/TOOLS/translation_tools && python3 main.py --show
```

## 运行单元测试

```bash
python3 -m unittest discover -s tests -v
```
