# QGIS AI 教学助手 (`qgis_ai_tutor`)

[![QGIS](https://img.shields.io/badge/QGIS-3.44%20LTR%20(3.28%2B)-589632.svg)](https://qgis.org/)
[![Dependencies](https://img.shields.io/badge/External%20Deps-Zero-blue.svg)](#核心亮点)
[![License: GPL v2+](https://img.shields.io/badge/Code%20License-GPL--2.0--or--later-green.svg)](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html)
[![KB License: CC BY-SA 4.0](https://img.shields.io/badge/KB%20License-CC%20BY--SA%204.0-lightgrey.svg)](https://creativecommons.org/licenses/by-sa/4.0/)

一款专为高校 GIS 零基础学生与日常制图学习者打造的 **本地轻量 QGIS AI 助手插件**。无需自建后端服务器、无需折腾任何 Python 第三方依赖，学生只需安装一个约 **2.3 MB** 的 ZIP 包并填入自己的大模型 API Key，即可在 QGIS 侧边栏内获得**结合当前工程真实图层**的精准操作指导与分步制图方案。

---

## 核心亮点

- **零外部重型依赖，开箱即用**：完全基于 Python 标准库与 QGIS 内置 PyQt 构建，不依赖 `PyTorch`、`LangChain`、`ChromaDB` 或 `openai` SDK，彻底告别高校机房与学生电脑上的环境报错。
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

## 快速安装与使用（面向同学）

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

### 3. 一键打包可分发的 QGIS ZIP 安装包
```powershell
python tools/package_zip.py
```
打包完成后输出至 `dist/qgis_ai_tutor.zip`（自动排除 `__pycache__`、`.pyc` 等临时文件，符合 QGIS 官方插件库结构规范）。

---

## 目录结构

```text
.
├── README.md
├── docs_补充/                           # 本地高价值补充语料（自动并入知识库索引）
│   ├── 01_处理工具箱路径速查.md          # QGIS 3.44 处理工具箱中文路径、白话用途与插件标注
│   └── 02_中国高校GIS实战高频速查.md     # 天地图/XYZ、CGCS2000、GBK乱码、Excel连接、NDVI/选址
├── qgis_ai_tutor/                       # QGIS 插件主包（打包为 ZIP 即可安装）
│   ├── __init__.py                      # classFactory 入口
│   ├── metadata.txt                     # QGIS 插件元数据（适配 3.28~3.99 / Qt6）
│   ├── plugin.py                        # 工具栏、菜单与 Dock 生命周期管理
│   ├── icon.png                         # 插件图标
│   ├── prompts/                         # 两套独立系统提示词
│   │   ├── qa.txt                       # 独立问答提示词
│   │   └── cartography.txt              # 制图方案提示词
│   ├── core/                            # 核心业务模块
│   │   ├── config.py                    # 服务商预设与 QSettings 持久化
│   │   ├── context_collector.py         # QGIS 工程/图层上下文只读采集器
│   │   ├── tokenizer.py                 # 纯 Python 中英文分词与 GIS 等价同义词
│   │   ├── kb_search.py                 # SQLite FTS5 检索引擎（字段加权、降权与阈值过滤）
│   │   └── llm_client.py                # 异步流式客户端（路线 A 路由改写 + 路线 B 工具调用）
│   ├── ui/                              # PyQt 界面模块
│   │   ├── dock_widget.py               # 侧边栏主容器、上下文预览与双标签页
│   │   ├── chat_tab.py                  # 对话气泡渲染、流式进度提示、截图粘贴与上传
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

- **插件代码**：遵循 [GPL-2.0-or-later](https://www.gnu.org/licenses/old-licenses/gpl-2.0.html) 协议（符合 QGIS 官方插件库规范）。
- **内置知识库语料**：源自 [yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese](https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese)，遵循 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 协议。
