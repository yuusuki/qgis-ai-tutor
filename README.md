# QGIS AI 教学助手 (`qgis_ai_tutor`)

[![QGIS](https://img.shields.io/badge/QGIS-3.44%20LTR%20(3.28%2B)-589632.svg)](https://qgis.org/)
[![Dependencies](https://img.shields.io/badge/External%20Deps-Zero-blue.svg)](#核心亮点)
[![License: GPL v3+](https://img.shields.io/badge/Code%20License-GPL--3.0--or--later-green.svg)](https://www.gnu.org/licenses/gpl-3.0.html)
[![KB License: CC BY-SA 4.0](https://img.shields.io/badge/KB%20License-CC%20BY--SA%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by-sa/4.0/)

> **English Version:** The English README is located below the Chinese version — [Jump to English README](#english-readme).
>
> 💡 **项目缘起**：前身为 Dify 智能体，感谢 Gemini 能帮我将其做成插件。

一款专为高校 GIS 零基础学生与日常制图学习者打造的 **本地轻量 QGIS AI 助手插件**。无需自建后端服务器、无需折腾任何 Python 第三方依赖，学生只需安装一个约 **2.3 MB** 的 ZIP 包并填入自己的大模型 API Key，即可在 QGIS 侧边栏内获得**结合当前工程真实图层**的精准操作指导与分步制图方案。

---

## 核心亮点

- **零外部重型依赖，开箱即用**：完全基于 Python 标准库与 QGIS 内置 PyQt 构建，不依赖 `PyTorch`、`LangChain`、`ChromaDB` 或 `openai` SDK，彻底告别高校机房与学生电脑上的环境报错。
- **中英文界面与提示词自动切换**：自动读取 QGIS 当前界面语言（`locale/userLocale`）——当 QGIS 为中文（`zh_*`）时显示中文界面并加载中文系统提示词，使用其他任意语言时自动切换为英文界面与英文提示词，无需手动设置。
- **双独立标签页，差异化智能检索**：
  - **💬 独立问答（路线 A：前置路由 + 检索词改写）**：适合做图卡壳时随时查按钮位置、参数含义或报错排查。提问前自动判断是否需要查库（闲聊或纯概念自动跳过），需要时将零基础“大白话”与多轮追问转译为标准 QGIS 术语再检索，响应快且兼容所有模型。
  - **🗺️ 制图方案（路线 B：原生 Function Calling 自主工具调用）**：适合完整专题图与空间分析规划。大模型通过 `search_qgis_kb` 工具自主决定查库时机与次数（最多 3 轮，全流式 SSE 输出，不支持工具调用的模型自动无感降级回路线 A），并按 `整体流程 → 单小节【怎样做 / 验收标准 / 为什么】 → 底部会话记忆` 循序渐进推进。
- **自动感知当前 QGIS 工程上下文（纯只读）**：自动采集当前 QGIS 版本、界面语言、工程坐标系（CRS）、当前选中图层以及已加载图层的名称、几何类型、CRS、字段名与要素数，支持点击 **`预览`** 随时查看发送内容；纯只读不修改工程，坚持“教学生动手，不代劳执行”。
- **内置高信噪比 QGIS 中文知识库（998 条分块）**：
  - 语料源自 [yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese](https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese)，经核心 UI 与工作流精简过滤（剔除冷门章节与纯函数/脚本噪声）；
  - 额外补齐 **QGIS 3.44 处理工具箱中文路径速查**（含 `QuickOSM`、`Shape tools` 需先安装插件标注）及 **中国高校高频实战速查**（天地图/XYZ 在线底图、CGCS2000 常用 EPSG 代码、Shapefile GBK 中文乱码、Excel 属性连接、NDVI 与多条件选址流程）；
  - 离线编译为单文件 SQLite FTS5 索引（`qgis_kb.db`），毫秒级本地召回。
- **零基础友好体验**：
  - 内置 DeepSeek、硅基流动、阿里云百炼（通义千问）、智谱清言、Kimi、OpenAI、本地 Ollama 与自定义 OpenAI 兼容接口预设，支持一键 **`测试连接`**；
  - 输入框支持 **`Ctrl+V` 直接粘贴截图** 或点击 **`📎 图片`** 上传参考地图/报错截图（附纯文本模型友好提醒）；
  - 各项参数旁提供圆形 **`!`** 悬停/点击说明按钮，清晰解释每项设置的影响；
  - 对话上下文默认完整保留，仅在点击“清空对话”时重置。

---

## 系统架构与检索机制

```mermaid
flowchart TD
    UI["QGIS 侧边栏 DockWidget<br/>💬 独立问答 ｜ 🗺️ 制图方案"] --> CTX["QGIS 工程上下文采集器（只读）<br/>版本 / 工程CRS / 图层 / 字段"]
    UI --> WORKER["QThread 异步流式管线"]

    subgraph KB["本地零依赖知识库 (sqlite3 + FTS5)"]
        DB[("qgis_kb.db<br/>998 条精简 + 补充速查块")]
    end

    WORKER -->|"独立问答（路线 A）<br/>前置路由(NONE跳过) + 术语改写"| DB
    WORKER <-->|"制图方案（路线 B）<br/>Function Calling 自主多轮检索"| DB
    CTX --> WORKER
    WORKER <-->|"OpenAI 兼容 SSE 流式 API<br/>（文本 + 思考过程 + 图片 Base64）"| API["用户自选大模型 API"]
```

---

## 快速安装与使用

### 1. 安装插件
1. 下载或获取打包好的 [`dist/qgis_ai_tutor.zip`](dist/qgis_ai_tutor.zip)。
2. 打开 **QGIS 3.44 LTR**（兼容 QGIS 3.28+）。
3. 顶部菜单点击：`插件` → `管理和安装插件...` → 切换到左侧 **`从 ZIP 安装`**。
4. 选择 `qgis_ai_tutor.zip`，点击 **`安装插件`**，确认插件列表中已勾选启用。
5. 点击工具栏上的 **绿色星形图标**（或菜单 `插件 → QGIS AI 教学助手`）即可在右侧打开侧边栏。

> **升级/重装提示**：如果覆盖安装新版 ZIP，建议**重启一次 QGIS** 以清除旧版 Python 模块缓存。

### 2. 配置 API Key
1. 点击插件面板右上角的 **`⚙ API 设置`**。
2. 在 **`服务商预设`** 中选择你使用的平台（如 DeepSeek、硅基流动、阿里云百炼、智谱清言、Kimi、OpenAI、本地 Ollama 等），系统会自动填好 `API Base URL` 和推荐模型名。
3. 粘贴你自己的 **`API Key`**（仅保存在本机 QGIS 配置中，不写入工程文件、不上传第三方）。
4. 点击 **`测试连接`** 确认通过后，点击 **`保存设置`** 即可开始提问。

---

## 自定义与开发者维护指南

### 1. 修改提示词（支持本机热生效）
两套主提示词存放在纯文本文件中，随时可用记事本或代码编辑器修改：
- 独立问答提示词：[`qgis_ai_tutor/prompts/qa.txt`](qgis_ai_tutor/prompts/qa.txt)
- 制图方案提示词：[`qgis_ai_tutor/prompts/cartography.txt`](qgis_ai_tutor/prompts/cartography.txt)

- **本机调试**：直接修改已安装插件目录下的 `prompts/*.txt`（Windows 默认位于 `C:\Users\<用户名>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\qgis_ai_tutor\prompts\`），**无需重新打包、无需重启 QGIS**，下一条消息立即生效。
- **分发给同学**：将最终版提示词同步回本项目 `qgis_ai_tutor/prompts/` 后重新打包 ZIP 即可。

### 2. 扩充补充语料与重建知识库索引
只需在 [`docs_补充/`](docs_补充/) 目录下新增或编辑 Markdown 文件（按 `### ` 分块，建议在首行附带标准元数据引用 `> 文档 ... ｜ 路径 ... ｜ 关键词：...`），然后运行：

```powershell
# 从 GitHub 拉取主知识库（默认启用核心 UI 过滤），并自动合并 docs_补充/*.md 生成 qgis_kb.db
python tools/build_kb.py

# 如需从本地已克隆的仓库构建：
python tools/build_kb.py --source D:\path\to\QGIS-AI-RAG-knowledge-base-language_chinese

# 如需关闭章节过滤、构建全量未过滤版：
python tools/build_kb.py --full
```

> **关于英文或其他语言用户的知识库说明**：  
> 内置知识库基于 QGIS 官方中文文档清洗；如果您使用英文或其他语言的 QGIS，建议将知识库替换为英文版（GitHub 上有开源英文版 QGIS 知识库）。  
> **替换方法**：
> 1. 准备按 `### ` 分块的英文 Markdown 文档，并放入本地目录（按 `build_kb.py` 约定放置于 `docs_用户手册/`、`docs_培训手册/` 子目录，或按需调整 `tools/build_kb.py` 中的目录映射）；
> 2. 运行以下命令重建 `qgis_ai_tutor/data/qgis_kb.db`（如需跳过中文章节过滤可附加 `--full`）：
>    ```powershell
>    python tools/build_kb.py --source <英文知识库目录>
>    ```
> 3. 运行 `python tools/package_zip.py` 重新打包 `dist/qgis_ai_tutor.zip` 并在 QGIS 中重新安装。

### 3. 一键打包可分发的 QGIS ZIP 安装包
```powershell
python tools/package_zip.py
```
打包完成后输出至 `dist/qgis_ai_tutor.zip`（自动排除 `__pycache__`、`.pyc` 等临时文件，符合 QGIS 官方插件库结构规范）。

---

## 目录结构

```text
.
├── LICENSE                              # GNU GPLv3 开源协议
├── README.md                            # 中英双语说明文档
├── plugins.xml                          # QGIS 自定义插件源清单
├── docs_补充/                           # 本地高价值补充语料（自动并入知识库索引）
│   ├── 补充01_处理工具箱路径速查.md       # QGIS 3.44 处理工具箱中文路径、白话用途与插件标注
│   └── 补充02_中国高校GIS实战高频速查.md  # 天地图/XYZ、CGCS2000、GBK乱码、Excel连接、NDVI/选址
├── qgis_ai_tutor/                       # QGIS 插件主包（打包为 ZIP 即可安装）
│   ├── LICENSE                          # GNU GPLv3 协议文件
│   ├── __init__.py                      # classFactory 入口
│   ├── metadata.txt                     # QGIS 插件元数据（适配 3.28~3.99 / Qt6）
│   ├── plugin.py                        # 工具栏、菜单与 Dock 生命周期管理
│   ├── icon.png                         # 插件图标
│   ├── prompts/                         # 中英文独立系统提示词
│   │   ├── qa.txt                       # 独立问答提示词（中文）
│   │   ├── qa_en.txt                    # 独立问答提示词（英文）
│   │   ├── cartography.txt              # 制图方案提示词（中文）
│   │   └── cartography_en.txt           # 制图方案提示词（英文）
│   ├── core/                            # 核心业务模块
│   │   ├── i18n.py                      # 纯 Python 中英文自动国际化模块
│   │   ├── config.py                    # 服务商预设与 QSettings 持久化
│   │   ├── context_collector.py         # QGIS 工程/图层上下文只读采集器
│   │   ├── tokenizer.py                 # 纯 Python 中英文分词与 GIS 等价同义词
│   │   ├── kb_search.py                 # SQLite FTS5 检索引擎（字段加权、降权与阈值过滤）
│   │   └── llm_client.py                # 异步流式客户端（路线 A 路由改写 + 路线 B 工具调用）
│   ├── ui/                              # PyQt 界面模块
│   │   ├── dock_widget.py               # 侧边栏主容器、上下文预览与双标签页
│   │   ├── chat_tab.py                  # 对话气泡渲染、思考折叠、流式进度提示、截图粘贴与上传
│   │   ├── settings_dialog.py           # API 配置、测试连接与「!」悬停说明弹窗
│   │   └── markdown_renderer.py         # 零依赖 Markdown 转 HTML 渲染器
│   └── data/
│       └── qgis_kb.db                   # 离线编译生成的 SQLite FTS5 知识库索引
└── tools/                               # 开发者脚本（不打入用户安装包）
    ├── build_kb.py                      # 一键拉取 GitHub 语料 + 合并补充文档构建索引
    └── package_zip.py                   # 一键打包 dist/qgis_ai_tutor.zip
```

---

## 常见问题（FAQ）

- **Q：想发参考地图或报错截图，为什么有时会提示模型不支持？**  
  A：部分纯文本模型（如 DeepSeek 官方接口 `deepseek-chat` / `deepseek-reasoner`）不支持图片输入。需要发图时，请在设置中切换为具备识图能力的视觉模型（如通义千问 `qwen-vl-max`、智谱 `glm-4v-flash`、硅基流动带 `VL` 的模型或 `gpt-4o` 等）。
- **Q：为什么设置里没有“温度（Temperature）”选项？**  
  A：许多新一代旗舰模型与推理模型不再支持自定义 `temperature`（传入可能直接报 HTTP 400）。插件默认不传该参数，统一交由各模型官方默认配置，兼顾最佳兼容性和稳定输出。
- **Q：复杂制图任务等待时间比较长正常吗？**  
  A：“制图方案”模式采用真流式自主工具调用（可能需要 1~3 轮查库与深度思考），超时上限已放宽至 240 秒，且界面会实时显示每一轮检索进度和模型思考过程，请耐心等待或随时点击“停止”中断。
- **Q：我的 API Key 和 QGIS 数据安全吗？**  
  A：API Key 仅保存在你本机的 QGIS 配置中；工程上下文采集仅读取图层名、坐标系、字段名和要素数量等元数据，不会上传你的 `.shp` / `.tif` 原始数据文件。

---

## 协议与致谢

- **插件代码**：遵循 [GPL-3.0-or-later](https://www.gnu.org/licenses/gpl-3.0.html) 协议（符合 QGIS 官方插件库规范）。
- **内置知识库语料**：源自 [yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese](https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese)，遵循 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 协议。

---

<a id="english-readme"></a>

# QGIS AI Tutor (`qgis_ai_tutor`) — English README

> 💡 **Origin:** Previously built as a Dify AI agent — special thanks to Gemini for helping turn it into a QGIS plugin.

A **lightweight, local QGIS AI assistant plugin** designed for GIS beginners, university students, and everyday cartography learners. With zero backend servers and zero third-party Python dependencies, users simply install a ~**2.3 MB** ZIP package and enter their own LLM API key to get accurate, step-by-step QGIS guidance and cartographic workflows tailored to their active QGIS project layers directly inside the QGIS sidebar.

---

## Key Features

- **Zero External Heavy Dependencies, Ready Out of the Box**: Built strictly with the Python standard library and QGIS's bundled PyQt—no `PyTorch`, `LangChain`, `ChromaDB`, or `openai` SDK required, eliminating environment setup errors in university labs and student machines.
- **Automatic Chinese / English UI & Prompt Switching**: Automatically detects the active QGIS interface language (`locale/userLocale`). Uses Chinese UI and Chinese system prompts when QGIS is set to Chinese (`zh_*`), and automatically switches to English UI and English prompts for all other QGIS languages.
- **Dual Independent Tabs with Differentiated Smart Retrieval**:
  - **💬 Independent Q&A (Route A: Pre-routing + Query Rewriting)**: Ideal for quick help when stuck on button locations, parameter meanings, or error troubleshooting. Automatically decides whether KB lookup is needed (skipping small talk or pure conceptual questions), rewrites beginner phrasing and multi-turn follow-ups into standard QGIS terminology before searching, and works reliably across all models.
  - **🗺️ Cartography Plan (Route B: Native Function Calling)**: Designed for end-to-end thematic mapping and spatial analysis workflows. The LLM autonomously decides when and how to call the `search_qgis_kb` tool (up to 3 rounds with full streaming SSE output; models without tool-calling support gracefully fall back to Route A), progressing step by step via `Overall Workflow → Single Section [How to Do / Acceptance Criteria / Why] → Session Memory`.
- **Automatic Read-Only QGIS Project Context Awareness**: Automatically collects the QGIS version, UI language, project CRS, currently selected layer, and loaded layers (name, geometry type, CRS, field names, and feature count). Click **`Preview`** anytime to inspect what is sent; strictly read-only—the plugin teaches users how to operate QGIS rather than mutating projects on their behalf.
- **Built-in High-SNR Local Knowledge Base (998 Chunks)**:
  - Sourced from [yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese](https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese) and filtered to focus on core GUI workflows (removing niche chapters and pure reference/script noise);
  - Augmented with quick-reference guides for **QGIS 3.44 Processing Toolbox paths** (marking third-party plugins such as `QuickOSM` and `Shape tools`) and common practical GIS recipes (XYZ/Tianditu basemaps, CGCS2000 EPSG codes, Shapefile GBK encoding issues, Excel attribute joins, NDVI, and multi-criteria site selection);
  - Pre-compiled offline into a single SQLite FTS5 database (`qgis_kb.db`) for millisecond-level local retrieval.
- **Beginner-Friendly UX**:
  - Built-in presets for DeepSeek, SiliconFlow, Alibaba Cloud Bailian (Qwen), Zhipu GLM, Kimi, OpenAI, local Ollama, and custom OpenAI-compatible endpoints, with one-click **`Test Connection`**;
  - Supports **`Ctrl+V` screenshot paste** directly into the input box or clicking **`📎 Image`** to attach reference maps / error screenshots (with helpful reminders for text-only models);
  - Circular **`!`** info buttons beside settings explain each parameter on hover or click;
  - Conversation context is preserved by default until explicitly cleared.

---

## Architecture & Retrieval Pipeline

```mermaid
flowchart TD
    UI["QGIS Sidebar DockWidget<br/>💬 Independent Q&A ｜ 🗺️ Cartography Plan"] --> CTX["QGIS Project Context Collector (Read-Only)<br/>Version / Project CRS / Layers / Fields"]
    UI --> WORKER["QThread Async Streaming Pipeline"]

    subgraph KB["Local Zero-Dependency KB (sqlite3 + FTS5)"]
        DB[("qgis_kb.db<br/>998 Filtered + Supplemental Chunks")]
    end

    WORKER -->|"Independent Q&A (Route A)<br/>Pre-routing (NONE skips) + Term Rewriting"| DB
    WORKER <-->|"Cartography Plan (Route B)<br/>Function Calling Multi-Round Search"| DB
    CTX --> WORKER
    WORKER <-->|"OpenAI-Compatible SSE Streaming API<br/>(Text + Reasoning + Base64 Images)"| API["User's Chosen LLM API"]
```

---

## Quick Installation & API Setup

### 1. Install the Plugin
1. Download or obtain the packaged [`dist/qgis_ai_tutor.zip`](dist/qgis_ai_tutor.zip).
2. Open **QGIS 3.44 LTR** (compatible with QGIS 3.28+).
3. Go to the top menu: `Plugins` → `Manage and Install Plugins...` → switch to **`Install from ZIP`** on the left.
4. Select `qgis_ai_tutor.zip`, click **`Install Plugin`**, and verify that it is enabled in the installed plugins list.
5. Click the **green star icon** on the toolbar (or go to `Plugins → QGIS AI Tutor`) to open the sidebar panel on the right.

> **Upgrade / Reinstall Tip**: When overwriting an existing installation with a newer ZIP, **restart QGIS once** to clear cached Python modules.

### 2. Configure Your API Key
1. Click **`⚙ API Settings`** in the top-right corner of the plugin panel.
2. Choose your platform under **`Provider Preset`** (e.g., DeepSeek, SiliconFlow, Alibaba Cloud Bailian, Zhipu, Kimi, OpenAI, local Ollama, etc.) to auto-fill the `API Base URL` and recommended model name.
3. Paste your own **`API Key`** (stored strictly in local QGIS settings—never written to project files or uploaded to third parties).
4. Click **`Test Connection`** to verify connectivity, then click **`Save Settings`** and start asking questions.

---

## Customization & Developer Guide

### 1. Customizing System Prompts (Hot-Reload Supported)
The two main system prompts are stored in plain text files and can be edited with any text editor:
- Independent Q&A prompt: [`qgis_ai_tutor/prompts/qa.txt`](qgis_ai_tutor/prompts/qa.txt)
- Cartography Plan prompt: [`qgis_ai_tutor/prompts/cartography.txt`](qgis_ai_tutor/prompts/cartography.txt)

- **Local testing**: Edit `prompts/*.txt` directly inside your installed QGIS plugin directory (on Windows, typically `C:\Users\<Username>\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins\qgis_ai_tutor\prompts\`). **No repackaging or QGIS restart is needed**—changes take effect on the very next message.
- **Distribution**: Sync your updated prompt files back to `qgis_ai_tutor/prompts/` in this repository and repackage the ZIP.

### 2. Knowledge Base Note & Replacing with an English Knowledge Base
> **Important Note for English / Non-Chinese QGIS Users**:  
> The built-in knowledge base (`qgis_ai_tutor/data/qgis_kb.db`) is cleaned and compiled from the official **Chinese** QGIS documentation. If you use QGIS in **English or another language**, it is recommended to replace the knowledge base with an **English version** (open-source English QGIS knowledge bases are available on GitHub).

**How to replace the knowledge base with an English version:**
1. Prepare English Markdown documents chunked by level-3 headings (`### `), optionally with a metadata line on the first line under each heading, and place them in a local directory (matching the `docs_用户手册/` and `docs_培训手册/` subdirectories expected by `tools/build_kb.py`, or update the folder mapping in `tools/build_kb.py` as needed).
2. Rebuild `qgis_ai_tutor/data/qgis_kb.db` from your local English knowledge base directory (append `--full` if you want to skip the default Chinese chapter filters):
   ```powershell
   python tools/build_kb.py --source <path-to-english-kb-dir>
   ```
3. Repackage the distributable plugin ZIP and reinstall it in QGIS:
   ```powershell
   python tools/package_zip.py
   ```

**Other KB build commands (default Chinese corpus + local supplements in [`docs_补充/`](docs_补充/)):**
```powershell
# Download the default Chinese KB from GitHub (with core UI filtering) and merge docs_补充/*.md
python tools/build_kb.py

# Build from a locally cloned repository:
python tools/build_kb.py --source D:\path\to\QGIS-AI-RAG-knowledge-base-language_chinese

# Build the full unfiltered version:
python tools/build_kb.py --full
```

### 3. One-Click Packaging for Distribution
```powershell
python tools/package_zip.py
```
This outputs `dist/qgis_ai_tutor.zip` (automatically excluding `__pycache__`, `.pyc`, and other temporary files, conforming to the official QGIS plugin package structure).

---

## Directory Structure

```text
.
├── LICENSE                              # GNU GPLv3 License
├── README.md                            # Bilingual README (Chinese + English)
├── plugins.xml                          # Custom QGIS plugin repository manifest
├── docs_补充/                           # Local high-value supplemental docs (auto-merged into KB)
│   ├── 补充01_处理工具箱路径速查.md       # QGIS 3.44 Processing Toolbox paths & plugin annotations
│   └── 补充02_中国高校GIS实战高频速查.md  # XYZ/Tianditu, CGCS2000, GBK encoding, Excel join, NDVI/site selection
├── qgis_ai_tutor/                       # Main QGIS plugin package (zipped for installation)
│   ├── LICENSE                          # GNU GPLv3 License
│   ├── __init__.py                      # classFactory entry point
│   ├── metadata.txt                     # QGIS plugin metadata (3.28–3.99 / Qt6 compatible)
│   ├── plugin.py                        # Toolbar, menu, and DockWidget lifecycle management
│   ├── icon.png                         # Plugin icon
│   ├── prompts/                         # Bilingual independent system prompt files
│   │   ├── qa.txt                       # Independent Q&A prompt (Chinese)
│   │   ├── qa_en.txt                    # Independent Q&A prompt (English)
│   │   ├── cartography.txt              # Cartography Plan prompt (Chinese)
│   │   └── cartography_en.txt           # Cartography Plan prompt (English)
│   ├── core/                            # Core logic modules
│   │   ├── i18n.py                      # Pure-Python automatic EN/ZH internationalization
│   │   ├── config.py                    # Provider presets and QSettings persistence
│   │   ├── context_collector.py         # Read-only QGIS project/layer context collector
│   │   ├── tokenizer.py                 # Pure-Python CJK/English tokenizer & GIS synonyms
│   │   ├── kb_search.py                 # SQLite FTS5 search engine (field weights & thresholds)
│   │   └── llm_client.py                # Async streaming client (Route A rewriting + Route B tools)
│   ├── ui/                              # PyQt UI modules
│   │   ├── dock_widget.py               # Sidebar container, context preview, and dual tabs
│   │   ├── chat_tab.py                  # Chat bubbles, collapsible reasoning, streaming, screenshots
│   │   ├── settings_dialog.py           # API configuration, connection test, and "!" info popups
│   │   └── markdown_renderer.py         # Zero-dependency Markdown-to-HTML renderer
│   └── data/
│       └── qgis_kb.db                   # Pre-compiled SQLite FTS5 knowledge base index
└── tools/                               # Developer scripts (not included in user ZIP)
    ├── build_kb.py                      # Fetch KB + merge supplemental docs into SQLite FTS5 DB
    └── package_zip.py                   # Package dist/qgis_ai_tutor.zip
```

---

## FAQ

- **Q: Why does sending a reference map or error screenshot sometimes say the model doesn't support images?**  
  A: Some text-only models (such as DeepSeek's official `deepseek-chat` / `deepseek-reasoner`) do not accept image inputs. When you need to send images, switch to a vision-capable model in Settings (e.g., `qwen-vl-max`, `glm-4v-flash`, a SiliconFlow `VL` model, or `gpt-4o`).
- **Q: Why is there no "Temperature" option in Settings?**  
  A: Many newer flagship and reasoning models no longer accept a custom `temperature` parameter (passing it can cause HTTP 400 errors). The plugin omits it by default so each model uses its official default configuration for maximum compatibility and stability.
- **Q: Is it normal for complex cartography tasks to take a while?**  
  A: Yes. "Cartography Plan" mode uses streaming autonomous tool calling (which may perform 1–3 rounds of KB retrieval plus deep reasoning). The timeout limit is set to 240 seconds, and the UI streams each search step and reasoning progress in real time. You can click "Stop" at any time to interrupt.
- **Q: Are my API Key and QGIS data safe?**  
  A: Your API key is stored only in your local QGIS configuration. Project context collection only reads metadata (layer names, CRS, field names, and feature counts) and never uploads your raw `.shp` / `.tif` data files.

---

## License & Acknowledgments

- **Plugin Code**: Licensed under [GPL-3.0-or-later](https://www.gnu.org/licenses/gpl-3.0.html) (compliant with the official QGIS plugin repository guidelines).
- **Built-in Knowledge Base Corpus**: Sourced from [yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese](https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese) under the [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) license.
