# -*- coding: utf-8 -*-
"""中英文自动国际化（i18n）模块：根据 QGIS 界面语言自动在简体中文和英文之间切换。

设计原则：
- 以中文原文作为字典键（key），当 QGIS 界面语言为中文（zh_*）时零开销直接返回原文；
- 当 QGIS 界面语言为英文或其他非中文语言（en_US、de_DE、fr 等）时，自动查表返回英文界面文本；
- 提供 set_locale_override() 辅助函数，方便脱离 QGIS 运行单元测试验证双语切换。
"""

from typing import Dict, Optional  # Python 标准库：类型标注

try:
    # QSettings 是 Qt/QGIS 提供的本机持久化配置工具，可读取当前 QGIS 界面语言
    from qgis.PyQt.QtCore import QSettings
except ImportError:
    # 在脱离 QGIS 的纯 Python 环境中运行测试时允许 QSettings 为空
    QSettings = None

# 仅用于单元测试或调试的语言覆盖值；正常运行时保持 None
_locale_override: Optional[str] = None


def set_locale_override(locale: Optional[str]) -> None:
    """设置或清除语言覆盖值（传入 None 恢复自动读取 QGIS 设置），仅供单元测试或调试使用。"""
    global _locale_override
    _locale_override = locale


def get_qgis_locale() -> str:
    """读取当前 QGIS 的界面语言设置（如 'zh_Hans'、'en_US'）；脱离 QGIS 环境时默认返回 'zh_Hans'。"""
    if _locale_override is not None:
        return str(_locale_override)
    if QSettings is None:
        return "zh_Hans"
    try:
        val = QSettings().value("locale/userLocale", "zh_Hans")
        if val is None or not str(val).strip():
            return "zh_Hans"
        return str(val).strip()
    except Exception:
        return "zh_Hans"


def is_chinese_locale() -> bool:
    """判断当前 QGIS 界面是否为中文（zh 开头，不区分大小写）；其他语言统一回退至英文界面。"""
    return get_qgis_locale().strip().lower().startswith("zh")


# 中英文界面文案映射表（覆盖菜单、设置弹窗、主侧边栏、聊天标签页、状态提示与报错信息）
ZH_TO_EN: Dict[str, str] = {
    # --- plugin.py ---
    "&QGIS AI 教学助手": "&QGIS AI Tutor",
    "QGIS AI 教学助手": "QGIS AI Tutor",
    "打开或关闭 QGIS AI 教学助手侧边栏": "Show or hide the QGIS AI Tutor side panel",

    # --- core/config.py (Provider presets & hints) ---
    "DeepSeek (深度求索)": "DeepSeek",
    "性价比极高，但官方模型目前为纯文本接口（不支持发送图片）。": (
        "Great value, though official models are currently text-only (no image uploads)."
    ),
    "硅基流动 (SiliconFlow)": "SiliconFlow",
    "国内聚合平台，同时提供纯文本和带 VL 的视觉多模态模型。": (
        "Model aggregation platform offering both text-only and VL multimodal vision models."
    ),
    "阿里云百炼 (通义千问)": "Alibaba Cloud Bailian (Qwen)",
    "支持中文极佳；需要发送截图/参考图时请选择 qwen-vl-max 或 qwen-vl-plus。": (
        "Strong multilingual support; choose qwen-vl-max or qwen-vl-plus to send screenshots or reference maps."
    ),
    "智谱清言 (GLM)": "Zhipu AI (GLM)",
    "glm-4-flash 与 glm-4v-flash 适合学生低成本体验。": (
        "glm-4-flash and glm-4v-flash are ideal for low-cost student use."
    ),
    "Kimi (Moonshot)": "Kimi (Moonshot)",
    "长文本能力强；发图请选用带 vision 的模型。": (
        "Strong long-context capability; choose a model with 'vision' in its name to send images."
    ),
    "OpenAI": "OpenAI",
    "GPT-4o 系列原生支持文本与图片多模态分析。": (
        "The GPT-4o series natively supports text and image multimodal analysis."
    ),
    "本地 Ollama": "Local Ollama",
    "本地离线部署无需 API Key（可留空或填 ollama）。": (
        "Local offline deployment requires no API Key (leave blank or enter 'ollama')."
    ),
    "自定义 OpenAI 兼容接口": "Custom OpenAI-Compatible API",
    "支持任意兼容 /chat/completions 协议的中转站或学校自建服务。": (
        "Supports any proxy or self-hosted endpoint compatible with /chat/completions."
    ),

    # --- core/kb_search.py ---
    "培训手册": "Training Manual",
    "用户手册": "User Manual",
    "\n...(内容已截断)": "\n...(content truncated)",

    # --- core/llm_client.py ---
    "请先填写有效的 API Base URL。": "Please enter a valid API Base URL first.",
    "请先填写模型名称。": "Please enter a model name first.",
    "连接成功！模型返回：{reply}": "Connection successful! Model replied: {reply}",
    "(空响应)": "(empty response)",
    "HTTP {code} 错误：{detail}": "HTTP {code} Error: {detail}",
    "网络连接失败：{reason}": "Network connection failed: {reason}",
    "测试失败：{exc}": "Test failed: {exc}",
    "未配置有效的 API Base URL，请先在设置中完成配置。": (
        "No valid API Base URL configured. Please configure it in Settings first."
    ),
    "正在分析问题并判断是否需要检索知识库...": (
        "Analyzing question and deciding whether to search the knowledge base..."
    ),
    "模型判断无需检索知识库": "Model decided no knowledge base search is needed",
    "无需检索知识库，正在生成回答...": "No knowledge base search needed; generating response...",
    "正在检索本地 QGIS 知识库...": "Searching local QGIS knowledge base...",
    "已检索到 {count} 条参考资料，正在生成回答...": (
        "Retrieved {count} reference(s); generating response..."
    ),
    "第 1 轮：模型正在分析制图需求并决定是否检索知识库...": (
        "Round 1: Analyzing cartography requirements and deciding whether to search the knowledge base..."
    ),
    "已完成 {queries} 次知识库检索，第 {round_num} 轮正在规划方案...": (
        "Completed {queries} KB search(es); planning workflow (Round {round_num})..."
    ),
    "当前模型不支持工具调用，已自动切换至标准检索模式...": (
        "Current model does not support tool calling; automatically switched to standard retrieval mode..."
    ),
    "网络连接失败，请检查网络或代理设置：{reason}": (
        "Network connection failed. Please check your network or proxy settings: {reason}"
    ),
    "模型响应超时（已等待 {timeout} 秒），请重试或切换更快的模型。": (
        "Model response timed out (waited {timeout}s). Please retry or switch to a faster model."
    ),
    "发生未预期错误：{exc}": "Unexpected error: {exc}",
    "正在检索知识库：「{query}」...": 'Searching knowledge base: "{query}"...',
    "未在本地知识库中检索到与该关键词直接相关的片段，可尝试换一组 QGIS 官方术语或基于通用知识作答。": (
        "No directly matching excerpts were found in the local knowledge base. "
        "Try another set of official QGIS terms or answer using general QGIS knowledge."
    ),
    "自主检索：": "Autonomous search: ",
    "检索完成，正在整合最终分步制图方案...": (
        "Search complete; compiling the final step-by-step cartography plan..."
    ),
    "API Key 无效或已过期 (HTTP 401)：{detail}": "Invalid or expired API Key (HTTP 401): {detail}",
    "当前模型不支持图片输入 (HTTP 400)，请移除图片或切换至视觉多模态模型。\n原始信息：{detail}": (
        "The current model does not support image input (HTTP 400). "
        "Please remove the image or switch to a vision-capable model.\nDetails: {detail}"
    ),
    "API 请求失败 (HTTP {code})：{detail}": "API request failed (HTTP {code}): {detail}",

    # --- ui/settings_dialog.py ---
    "QGIS AI 教学助手 — 设置": "QGIS AI Tutor — Settings",
    "大模型 API 配置（兼容 OpenAI 协议）": "LLM API Configuration (OpenAI-Compatible)",
    "服务商预设:": "Provider Preset:",
    (
        "<b>服务商预设</b><br/>"
        "选择你购买或申请 API Key 的平台后，下方会自动填好对应的接口地址和常用模型，零基础同学无需手动查找地址。"
    ): (
        "<b>Provider Preset</b><br/>"
        "Select your API provider to automatically fill in the Base URL and suggested models—"
        "no need to look up endpoint URLs manually."
    ),
    "例如：https://api.deepseek.com/v1": "e.g., https://api.openai.com/v1",
    (
        "<b>API 接口地址</b><br/>"
        "大模型服务商的 OpenAI 兼容请求地址。选好上方预设后会自动填充，一般无需改动；<br/>"
        "如使用第三方中转站或学校自建接口，请在此填写对应地址（通常以 /v1 结尾）。"
    ): (
        "<b>API Base URL</b><br/>"
        "The OpenAI-compatible endpoint URL for your provider. Auto-filled when you pick a preset above;<br/>"
        "if using a third-party proxy or self-hosted server, enter its URL here (usually ending in /v1)."
    ),
    "粘贴你的 API Key（仅保存在本机 QGIS 配置中）": (
        "Paste your API Key (stored locally in QGIS settings only)"
    ),
    "显示": "Show",
    "隐藏": "Hide",
    (
        "<b>API Key（访问密钥）</b><br/>"
        "你在大模型平台控制台创建的个人密钥（通常以 sk- 开头）。<br/>"
        "密钥仅保存在你本机电脑的 QGIS 配置里，不会写入工程文件，也不会上传给任何第三方。"
    ): (
        "<b>API Key</b><br/>"
        "Your personal access key created in your provider's console (usually starts with sk-).<br/>"
        "It is stored locally in your QGIS settings, never saved in project files, and never shared with third parties."
    ),
    "模型名称:": "Model Name:",
    (
        "<b>模型名称</b><br/>"
        "可从下拉列表选择，也可以直接手动输入该平台支持的任意最新模型 ID。<br/>"
        "不同模型的速度、准确度与价格不同；如需发送截图或参考地图，请选用具备识图能力的模型。"
    ): (
        "<b>Model Name</b><br/>"
        "Choose from the dropdown or type any model ID supported by your provider.<br/>"
        "Speed, accuracy, and pricing vary by model; choose a vision-capable model to send screenshots or reference maps."
    ),
    "请注意：若想发图请使用有识图能力的模型": (
        "Note: Please select a vision-capable model if you want to send images."
    ),
    "图片支持:": "Image Support:",
    "测试连接": "Test Connection",
    "正在测试连接，请稍候...": "Testing connection, please wait...",
    "知识库检索参数": "Knowledge Base Retrieval",
    "启用内置 QGIS 中文知识库检索（推荐开启）": (
        "Enable built-in QGIS knowledge base retrieval (recommended)"
    ),
    (
        "<b>内置本地知识库</b><br/>"
        "开启后，插件会在本地离线检索 QGIS 中文手册与处理工具箱路径，大幅减少 AI 编造菜单位置或套用 ArcGIS 菜单的情况。<br/>"
        "关闭后将直接由大模型依靠自身通用知识作答。"
    ): (
        "<b>Built-in Local Knowledge Base</b><br/>"
        "When enabled, the plugin searches the bundled offline QGIS manual and Processing Toolbox reference "
        "to reduce hallucinated menus or ArcGIS mix-ups.<br/>"
        "When disabled, the LLM answers solely from its general knowledge."
    ),
    "启用智能检索路由与词改写（推荐）": (
        "Enable smart retrieval routing & query rewriting (recommended)"
    ),
    (
        "<b>智能检索路由与词改写</b><br/>"
        "• <b>独立问答模式</b>：由 AI 先判断是否需要查库（闲聊或纯概念自动跳过），需要时把大白话翻译成专业 QGIS 术语再查库。<br/>"
        "• <b>制图方案模式</b>：由 AI 通过工具调用自主决定查库时机与次数（不支持工具调用的模型会自动降级）。<br/>"
        "关闭后将直接用原话查本地库（速度稍快，但对零基础大白话理解较弱）。"
    ): (
        "<b>Smart Retrieval Routing & Query Rewriting</b><br/>"
        "• <b>Quick Q&A mode</b>: The AI decides if a KB lookup is needed (skipping small talk/pure concepts) "
        "and rewrites casual questions into precise QGIS terms.<br/>"
        "• <b>Cartography Plan mode</b>: The AI autonomously calls the KB search tool as needed "
        "(models without tool calling fall back automatically).<br/>"
        "When disabled, your raw text is searched directly (slightly faster, but less accurate for casual phrasing)."
    ),
    " 条片段": " chunks",
    "每次检索片段数:": "Chunks per search:",
    (
        "<b>每次检索返回片段数（默认 4 条）</b><br/>"
        "控制每次查本地知识库最多给 AI 参考多少条手册片段。<br/>"
        "• <b>调小（2~4 条）</b>：更省 Token、回答更聚焦、不容易被无关内容干扰。<br/>"
        "• <b>调大（6~10 条）</b>：覆盖面更广，但单次提问消耗的 Token 会略微增加。"
    ): (
        "<b>Retrieved Chunks per Search (default: 4)</b><br/>"
        "Controls the maximum number of manual excerpts passed to the AI per search.<br/>"
        "• <b>Lower (2–4)</b>: Saves tokens, keeps answers focused, and reduces noise.<br/>"
        "• <b>Higher (6–10)</b>: Broader coverage, with slightly higher token usage per turn."
    ),
    (
        "内置知识库源自 GitHub: yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese (CC BY-SA 4.0)\n"
        "对话上下文默认完整保留，仅在点击“清空对话”时重置；提示词文件位于插件 prompts/ 目录。"
    ): (
        "Built-in knowledge base derived from GitHub: yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese (CC BY-SA 4.0)\n"
        "Conversation history is preserved until you click \"Clear Chat\"; prompt files live in the plugin's prompts/ folder."
    ),
    "保存设置": "Save Settings",
    "取消": "Cancel",

    # --- ui/dock_widget.py ---
    "当前 QGIS 工程上下文预览（只读）": "Current QGIS Project Context Preview (Read-Only)",
    "勾选“附带当前工程上下文”后，以下信息会自动附带给大模型，帮助它结合你的真实图层进行指导：": (
        "When \"Include project context\" is checked, the information below is automatically sent to the AI "
        "so it can tailor instructions to your actual layers:"
    ),
    "关闭": "Close",
    "附带当前工程上下文": "Include project context",
    (
        "<b>附带当前工程上下文（只读）</b><br/>"
        "勾选后，提问时会自动把你当前打开的图层名、坐标系（CRS）、字段名和 QGIS 版本发给 AI，"
        "让它结合你的真实数据给出精准步骤。<br/>"
        "本功能为纯只读采集，绝不会修改你的图层或工程文件；点击右侧「预览」可随时查看发送内容。"
    ): (
        "<b>Include Project Context (Read-Only)</b><br/>"
        "When checked, your open layer names, CRS, field names, and QGIS version are sent with your question "
        "so the AI can give exact steps for your data.<br/>"
        "Strictly read-only—never modifies your layers or project. Click \"Preview\" to inspect what is sent."
    ),
    "预览": "Preview",
    "查看当前将被发送给 AI 的工程上下文内容": "Inspect the project context that will be sent to the AI",
    "⚙ API 设置": "⚙ API Settings",
    "💬 独立问答": "💬 Quick Q&A",
    "欢迎来到 **独立问答** 模式！适合随时查询 QGIS 按钮位置、工具箱路径、参数含义或排查报错。": (
        "Welcome to **Quick Q&A** mode! Ideal for looking up QGIS menu/button paths, "
        "Processing Toolbox algorithms, parameter meanings, or troubleshooting errors."
    ),
    "直接描述你遇到的操作问题、工具名或粘贴报错截图（Enter 发送，Shift+Enter 换行，支持 Ctrl+V 粘贴截图）...": (
        "Describe your QGIS question, tool name, or paste an error screenshot "
        "(Enter to send, Shift+Enter for newline, Ctrl+V to paste images)..."
    ),
    "🗺️ 制图方案": "🗺️ Cartography Plan",
    "欢迎来到 **制图方案规划** 模式！告诉我你想做出一张什么样子的地图（也可以贴一张参考效果图），我会结合你的现有图层为你规划分步详细路径。": (
        "Welcome to **Cartography Plan** mode! Tell me what kind of map you want to make "
        "(you can also paste a reference map), and I will design a step-by-step workflow for your layers."
    ),
    "描述你想做的地图效果、目标主题或粘贴参考图...": (
        "Describe your desired map style, theme, or paste a reference image..."
    ),
    "📚 知识库就绪（{count} 条）": "📚 KB ready ({count} chunks)",
    "⚠️ 未找到知识库索引": "⚠️ KB index not found",
    "｜支持发图": " | Vision",
    "｜纯文本": " | Text-only",
    "⚠️ 请先点击右上角「API 设置」填写 API Key": '⚠️ Click "API Settings" above to configure your API Key',

    # --- ui/chat_tab.py ---
    "📎 图片": "📎 Image",
    "上传参考地图或报错截图（也支持直接在输入框按 Ctrl+V 粘贴截图）": (
        "Upload a reference map or error screenshot (or press Ctrl+V directly in the input box)"
    ),
    "清空对话": "Clear Chat",
    "清空当前标签页的聊天记录（不影响其他标签页）": (
        "Clear chat history in this tab (other tabs are unaffected)"
    ),
    "发送": "Send",
    "停止": "Stop",
    "你是一位专业的 QGIS 中文教学与制图助手，请清晰分步回答用户问题。": (
        "You are a professional QGIS teaching and cartography assistant. "
        "Please provide clear, step-by-step answers."
    ),
    "提示": "Notice",
    "单条消息最多附带 3 张图片。": "You can attach up to 3 images per message.",
    "选择参考地图或报错截图": "Select Reference Map or Error Screenshot",
    "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)": "Image Files (*.png *.jpg *.jpeg *.webp *.bmp)",
    "粘贴截图_{n}.jpg": "pasted_screenshot_{n}.jpg",
    "尚未配置 API Key": "API Key Not Configured",
    "请先配置大模型 API Key 后再提问。是否现在打开设置？": (
        "Please configure your LLM API Key before asking questions. Open Settings now?"
    ),
    "当前模型可能不支持图片": "Current Model May Not Support Images",
    "你当前配置的模型是 <b>{model}</b>，它通常是纯文本模型。\n如果直接发送图片，API 可能会报错。": (
        "Your configured model <b>{model}</b> is typically text-only.\n"
        "Sending images directly may cause an API error."
    ),
    "请选择处理方式：": "How would you like to proceed?",
    "打开设置切换视觉模型": "Open Settings to Switch Model",
    "移除图片仅发文字": "Remove Images & Send Text Only",
    "仍然尝试发送": "Try Sending Anyway",
    "请帮我分析这张图片，并结合 QGIS 给出具体操作指导。": (
        "Please analyze this image and provide step-by-step guidance in QGIS."
    ),
    "正在分析问题并连接模型...": "Analyzing question and connecting to model...",
    "（已停止生成或模型返回空内容）": "(Generation stopped or model returned an empty response)",
    "\n\n> ⚠️ **中断错误**：{err_msg}": "\n\n> ⚠️ **Interrupted Error**: {err_msg}",
    "🖼️ 已附带图片：{names}": "🖼️ Attached images: {names}",
    "你": "You",
    "QGIS AI 助教": "QGIS AI Tutor",
    "🔍 检索决策：{decision}": "🔍 Retrieval decision: {decision}",
    "🔍 检索词：{query}": "🔍 Search query: {query}",
    " 等 {count} 条": " ({count} total)",
    "📚 参考知识库：{refs}{more}": "📚 KB References: {refs}{more}",
    "▾ 思考过程（共 {count} 字 — 点击收起）": "▾ Reasoning ({count} chars — click to collapse)",
    "▸ 思考过程（已收起，共 {count} 字 — 点击展开）": (
        "▸ Reasoning (collapsed, {count} chars — click to expand)"
    ),
    "正在思考与检索知识库...": "Thinking and searching knowledge base...",
    "面对复杂任务时可能等待时间较长，请耐心等待": (
        "Complex tasks may take a bit longer—please be patient."
    ),
    "API 地址格式无效（必须以 http:// 或 https:// 开头）：{url}": (
        "Invalid API URL (must start with http:// or https://): {url}"
    ),
    "API Key 包含非法中文或全角字符，请检查后重新粘贴纯英文/数字密钥。": (
        "API Key contains non-ASCII characters (e.g. Chinese or full-width spaces). Please paste a valid ASCII key."
    ),
    "图片文件过大（超过 20 MB），请先压缩或截屏后再上传。": (
        "Image file is too large (> 20 MB). Please compress or take a screenshot instead."
    ),
}


def tr(text: str, **kwargs) -> str:
    """根据当前 QGIS 语言返回中文或英文文本，并按需格式化命名占位符（**kwargs）。"""
    template = text if is_chinese_locale() else ZH_TO_EN.get(text, text)
    if kwargs:
        return template.format(**kwargs)
    return template
