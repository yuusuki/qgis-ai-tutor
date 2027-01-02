# -*- coding: utf-8 -*-
"""异步流式大模型通信模块（兼容 OpenAI 协议，纯 Python 标准库实现）。

所有网络请求都放在 Qt 后台线程（QThread）里运行，避免发请求时把 QGIS 主界面卡死。
根据标签页模式自动切换两种检索路线：
- 独立问答（路线 A）：先轻量调用模型判断是否查库并改写关键词 -> 本地查库 -> 流式输出回答。
- 制图方案（路线 B）：把本地知识库注册成 Function Calling 工具，由模型自主决定查几次、查什么，
  全程真流式 SSE 输出；若遇到不支持工具调用的模型，自动无感降级回路线 A。
"""

import base64           # Python 标准库：把图片二进制字节编码成 Base64 字符串，方便通过 JSON 发给多模态模型
import json             # Python 标准库：把 Python 字典转成 JSON 文本发送，或把接口返回的 JSON 解析回字典
import re               # Python 标准库：正则表达式，用来清洗模型返回的路由标识（如 NONE）和脱敏密钥
import socket           # Python 标准库：识别底层 socket.timeout 超时异常
import ssl              # Python 标准库：HTTPS 加密连接证书上下文
import urllib.error     # Python 标准库：捕获网络断连或 HTTP 400/401/500 等报错
import urllib.parse     # Python 标准库：解析和校验 URL 协议，仅放行 http/https
import urllib.request   # Python 标准库：直接发送 HTTP/HTTPS 网络请求（替代第三方 requests/openai 库）
from typing import Any, Dict, List, Optional, Tuple

# QThread 用于把耗时的网络请求放到后台线程；pyqtSignal 用于把后台收到的文字实时安全地传回界面刷新
from qgis.PyQt.QtCore import QThread, pyqtSignal

from .config import PluginSettings
from .i18n import is_chinese_locale, tr  # 中英文自动国际化支持
from .kb_search import KBChunk, KnowledgeBaseSearcher


_REWRITE_ROUTER_SYSTEM_PROMPT = (
    "你是 QGIS 3.34/3.44 中文知识库的检索路由与关键词转译器。\n"
    "请先判断用户当前提问是否需要查询《QGIS 中文用户手册》《培训手册》或《处理工具箱路径速查》：\n"
    "- 如果只是寒暄（如你好、谢谢）、纯 GIS 理论科普（不涉及具体 QGIS 按钮/工具操作），"
    "或仅针对上一轮已给出的步骤做简单口头解释，不需要查软件路径，请严格只输出：NONE\n"
    "- 如果涉及具体 QGIS 操作、菜单/按钮位置、处理工具箱算法名、参数设置、报错排查或制图步骤，"
    "请把用户提问（结合最近对话上下文）转译为 4 到 8 个精准的 QGIS 标准中文或英文检索关键词，"
    "用空格分隔，不要输出任何解释、标点、编号或换行。\n"
    "优先使用 QGIS 官方中文术语（如：连接属性、属性连接、导入分隔文本、符号化、分类渲染、分级渲染、"
    "打印布局、图例项、比例尺、导出地图、坐标参照系、重投影图层、缓冲区、融合、裁剪、按掩膜图层裁剪栅格、"
    "IDW插值、修正几何图形、字段计算器、数据源编码、地理配准器、地图集、栅格计算器、山体阴影、坡度、拓扑检查器）。"
)

_REWRITE_ROUTER_SYSTEM_PROMPT_EN = (
    "You are a search router and keyword rewriter for the built-in QGIS 3.34/3.44 knowledge base.\n"
    "First decide whether the user's question requires looking up the QGIS User Manual, Training Manual, "
    "or Processing Toolbox path reference:\n"
    "- If it is just small talk (e.g., hello, thanks), pure GIS theory (no specific QGIS button/tool steps), "
    "or a simple verbal clarification of steps already given in the previous turn, output strictly: NONE\n"
    "- If it involves specific QGIS operations, menu/button locations, Processing Toolbox algorithm names, "
    "parameters, error troubleshooting, or cartography steps, rewrite the question (using recent context) into "
    "4 to 8 precise QGIS search keywords separated by spaces. Do not output any explanation, punctuation, "
    "numbering, or newlines.\n"
    "Because the bundled knowledge base is primarily in Chinese with English QGIS terms, include official "
    "Chinese and/or English QGIS terms (e.g., Reproject layer 重投影图层, Clip raster by mask layer 按掩膜图层裁剪栅格, "
    "Print Layout 打印布局, Symbology 符号化, Field Calculator 字段计算器, Buffer 缓冲区, Dissolve 融合, Hillshade 山体阴影)."
)

_SEARCH_KB_TOOL: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_qgis_kb",
        "description": (
            "检索本地内置的 QGIS 3.34/3.44 中文知识库（用户手册、培训手册、处理工具箱中文路径速查与高频实战指南）。"
            "在规划制图方案时，若需要核对准确的中文菜单路径、处理工具箱算法名称、关键参数或操作步骤，请调用本工具；"
            "复杂制图任务可按不同阶段分次或并行调用（例如先查重投影与裁剪，再查符号化与打印布局）。"
            "如果当前仅需寒暄、澄清需求或纯理论讨论，无需调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "4~8 个精准的 QGIS 中英文检索关键词，用空格分隔，例如：'按掩膜图层裁剪栅格 等值线 山体阴影 GDAL'",
                }
            },
            "required": ["query"],
        },
    },
}

_SEARCH_KB_TOOL_EN: Dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "search_qgis_kb",
        "description": (
            "Search the bundled offline QGIS 3.34/3.44 knowledge base (User Manual, Training Manual, "
            "Processing Toolbox path reference, and practical guides). Call this tool during cartography planning "
            "when you need to verify menu paths, Processing Toolbox algorithm names, parameters, or steps; "
            "complex tasks may call it across stages (e.g., reprojection & clipping first, then symbology & print layout). "
            "Skip calling it for small talk, requirement clarification, or pure theory."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": (
                        "4–8 precise QGIS keywords separated by spaces (English and/or Chinese QGIS terms work best "
                        "since the bundled KB is primarily in Chinese), e.g.: 'Clip raster by mask layer 裁剪栅格 Contour Hillshade GDAL'"
                    ),
                }
            },
            "required": ["query"],
        },
    },
}

MAX_TOOL_ROUNDS = 3


def build_chat_endpoint(base_url: str) -> str:
    """把用户填的 Base URL 规范拼接成标准的 /chat/completions 对话接口地址。"""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    if url.endswith("/chat/completions"):
        return url
    return f"{url}/chat/completions"


_RE_SECRET_KEY = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b")


def _mask_secrets(text: str) -> str:
    """对服务端报错回显中可能泄露的 sk-... 密钥进行脱敏掩码。"""
    if not text:
        return text
    return _RE_SECRET_KEY.sub(lambda m: m.group(0)[:6] + "***" + m.group(0)[-3:], text)


def _validate_http_url(url: str) -> str:
    """严格校验请求地址，仅允许 http/https 协议，防止意外打开 file:// 或 ftp://。"""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(
            tr("API 地址格式无效（必须以 http:// 或 https:// 开头）：{url}", url=url)
        )
    return url


class _SafeHttpRedirectHandler(urllib.request.HTTPRedirectHandler):
    """限制 301/302/307/308 重定向同样只能跳转到 http/https，防止重定向绕过协议检查。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_http_url(req: urllib.request.Request, timeout_sec: int):
    """通过带协议重定向校验与默认 TLS 证书验证的 opener 发起 HTTP/HTTPS 请求。"""
    _validate_http_url(req.full_url)
    ctx = ssl.create_default_context()
    opener = urllib.request.build_opener(
        _SafeHttpRedirectHandler(),
        urllib.request.HTTPSHandler(context=ctx),
    )
    return opener.open(req, timeout=timeout_sec)


def _is_timeout_exception(exc: BaseException) -> bool:
    """统一识别 TimeoutError、socket.timeout、ssl 读超时以及被 URLError 包装的连接超时。"""
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(
        exc.reason, (TimeoutError, socket.timeout)
    ):
        return True
    return "timed out" in str(exc).lower()


def _build_headers(settings: PluginSettings, accept: str = "application/json") -> Dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "Accept": accept,
        "User-Agent": "QGIS-AI-Tutor/1.0",
    }
    api_key = settings.api_key.strip()
    if api_key:
        try:
            api_key.encode("latin-1")
        except UnicodeEncodeError:
            raise ValueError(
                tr("API Key 包含非法中文或全角字符，请检查后重新粘贴纯英文/数字密钥。")
            )
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def encode_bytes_to_data_url(image_bytes: bytes, mime_type: str = "image/png") -> str:
    """Encode raw image bytes as a data URL."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{b64}"


def build_user_message(text: str, image_data_urls: Optional[List[str]] = None) -> Dict[str, Any]:
    """Build an OpenAI Chat Completions user message (plain text or multimodal list)."""
    if not image_data_urls:
        return {"role": "user", "content": text}

    content_parts: List[Dict[str, Any]] = []
    if text:
        content_parts.append({"type": "text", "text": text})
    for data_url in image_data_urls:
        content_parts.append(
            {
                "type": "image_url",
                "image_url": {"url": data_url},
            }
        )
    return {"role": "user", "content": content_parts}


def _extract_http_error_detail(err: urllib.error.HTTPError) -> str:
    try:
        body = err.read().decode("utf-8", errors="replace").strip()
    except OSError:
        return _mask_secrets(str(err))
    if not body:
        return _mask_secrets(str(err))
    try:
        parsed = json.loads(body)
    except (json.JSONDecodeError, ValueError, TypeError):
        return _mask_secrets(body[:400])
    if isinstance(parsed, dict) and "error" in parsed:
        e = parsed["error"]
        if isinstance(e, dict):
            return _mask_secrets(str(e.get("message") or body[:400]))
        return _mask_secrets(str(e))
    return _mask_secrets(body[:400])


def _post_json(
    endpoint: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    timeout_sec: int,
) -> Dict[str, Any]:
    safe_url = _validate_http_url(endpoint)
    req = urllib.request.Request(
        safe_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with _open_http_url(req, timeout_sec=timeout_sec) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def route_and_rewrite_query(
    settings: PluginSettings,
    user_text: str,
    recent_history: Optional[List[Dict[str, str]]] = None,
    timeout_sec: int = 30,
) -> Tuple[bool, str]:
    """路线 A 前置路由与改写：用独立极简上下文让模型决定是否查库（返回 NONE 则跳过），或输出标准检索词。"""
    endpoint = build_chat_endpoint(settings.base_url)
    if not endpoint or not settings.model.strip() or not user_text.strip():
        return True, ""

    zh = is_chinese_locale()
    context_lines: List[str] = []
    if recent_history:
        for msg in recent_history[-2:]:
            if zh:
                role_lbl = "用户" if msg.get("role") == "user" else "助教"
            else:
                role_lbl = "User" if msg.get("role") == "user" else "Assistant"
            snippet = (msg.get("content") or "").strip().replace("\n", " ")[:180]
            if snippet:
                context_lines.append(f"{role_lbl}: {snippet}" if not zh else f"{role_lbl}：{snippet}")

    if zh:
        if context_lines:
            prompt_user = (
                "最近对话摘要：\n"
                + "\n".join(context_lines)
                + f"\n\n当前用户提问：{user_text.strip()}\n请输出 NONE 或检索关键词："
            )
        else:
            prompt_user = f"当前用户提问：{user_text.strip()}\n请输出 NONE 或检索关键词："
        router_sys_prompt = _REWRITE_ROUTER_SYSTEM_PROMPT
    else:
        if context_lines:
            prompt_user = (
                "Recent conversation summary:\n"
                + "\n".join(context_lines)
                + f"\n\nCurrent user question: {user_text.strip()}\nOutput NONE or search keywords:"
            )
        else:
            prompt_user = f"Current user question: {user_text.strip()}\nOutput NONE or search keywords:"
        router_sys_prompt = _REWRITE_ROUTER_SYSTEM_PROMPT_EN

    payload: Dict[str, Any] = {
        "model": settings.model.strip(),
        "messages": [
            {"role": "system", "content": router_sys_prompt},
            {"role": "user", "content": prompt_user},
        ],
        "stream": False,
    }
    try:
        data = _post_json(endpoint, _build_headers(settings), payload, timeout_sec)
        choices = data.get("choices") or []
        if not choices:
            return True, ""
        msg = choices[0].get("message") or {}
        rewritten = (msg.get("content") or "").strip()
        rewritten = rewritten.splitlines()[0].strip() if rewritten else ""
        # Check for explicit NONE decision
        normalized = re.sub(r"[^a-zA-Z]", "", rewritten).upper()
        if normalized == "NONE":
            return False, ""
        if len(rewritten) > 160:
            rewritten = rewritten[:160].strip()
        return True, rewritten
    except Exception:
        return True, ""


def test_api_connection(settings: PluginSettings) -> Tuple[bool, str]:
    """设置弹窗“测试连接”按钮调用：发一条最简测试消息验证地址、API Key 和模型名是否可用。"""
    endpoint = build_chat_endpoint(settings.base_url)
    if not endpoint:
        return False, tr("请先填写有效的 API Base URL。")
    if not settings.model.strip():
        return False, tr("请先填写模型名称。")

    ping_text = "你好，请回复OK" if is_chinese_locale() else "Hello, please reply OK"
    payload = {
        "model": settings.model.strip(),
        "messages": [{"role": "user", "content": ping_text}],
        "stream": False,
    }
    try:
        data = _post_json(endpoint, _build_headers(settings), payload, timeout_sec=20)
        choices = data.get("choices") or []
        reply = ""
        if choices:
            msg = choices[0].get("message") or {}
            reply = (msg.get("content") or msg.get("reasoning_content") or "").strip()
        return True, tr("连接成功！模型返回：{reply}", reply=reply[:60] or tr("(空响应)"))
    except urllib.error.HTTPError as err:
        detail = _extract_http_error_detail(err)
        return False, tr("HTTP {code} 错误：{detail}", code=err.code, detail=detail)
    except urllib.error.URLError as err:
        return False, tr("网络连接失败：{reason}", reason=err.reason)
    except Exception as exc:
        return False, tr("测试失败：{exc}", exc=exc)


class LLMStreamWorker(QThread):
    """后台对话工作线程：负责串联“知识库检索 + 流式调用大模型”，并通过信号实时通知界面更新。"""

    status_changed = pyqtSignal(str)      # Live progress/waiting stage message
    kb_ready = pyqtSignal(list, str)      # (List[KBChunk], status_or_query_note)
    stream_reset = pyqtSignal()           # Emitted when Route B falls back to Route A so partial text is cleared
    chunk_received = pyqtSignal(str)      # Regular assistant text token
    reasoning_received = pyqtSignal(str)  # Optional reasoning token (e.g. DeepSeek-R1)
    finished_ok = pyqtSignal(str)         # Final full assistant text
    error_occurred = pyqtSignal(str)      # Human-readable error message

    def __init__(
        self,
        settings: PluginSettings,
        system_prompt: str,
        user_text: str,
        image_data_urls: Optional[List[str]] = None,
        history_messages: Optional[List[Dict[str, str]]] = None,
        qgis_context: str = "",
        searcher: Optional[KnowledgeBaseSearcher] = None,
        mode: str = "qa",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.system_prompt = system_prompt
        self.user_text = user_text
        self.image_data_urls = image_data_urls or []
        self.history_messages = history_messages or []
        self.qgis_context = qgis_context
        self.searcher = searcher
        self.mode = mode
        self._stop_requested = False
        self._active_resp = None

    def request_stop(self) -> None:
        self._stop_requested = True
        resp = self._active_resp
        if resp is not None:
            try:
                resp.close()
            except OSError:
                return

    def _assemble_messages(self, kb_chunks: Optional[List[KBChunk]] = None) -> List[Dict[str, Any]]:
        """按 OpenAI 协议拼装完整 messages 列表：[system(主提示词+工程上下文+知识库), 全部历史对话, 本轮提问]。"""
        system_parts = [self.system_prompt]
        if self.qgis_context:
            system_parts.append(self.qgis_context)
        if kb_chunks and self.searcher is not None:
            system_parts.append(self.searcher.format_chunks_for_prompt(kb_chunks))

        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": "\n\n====================\n\n".join(system_parts)}
        ]
        if self.history_messages:
            messages.extend(self.history_messages)
        messages.append(build_user_message(self.user_text, self.image_data_urls))
        return messages

    def run(self) -> None:
        endpoint = build_chat_endpoint(self.settings.base_url)
        if not endpoint:
            self.error_occurred.emit(tr("未配置有效的 API Base URL，请先在设置中完成配置。"))
            return

        kb_enabled = (
            self.settings.use_kb
            and self.searcher is not None
            and self.searcher.is_available()
        )

        # Route B for 'cartography' mode: Native Function Calling with automatic Route A fallback
        if self.mode == "cartography" and kb_enabled:
            handled = self._run_route_b_tool_calling(endpoint)
            if handled:
                return
            if self._stop_requested:
                self.finished_ok.emit("")
                return

        # Route A for 'qa' mode (and fallback when cartography model doesn't support tools)
        self._run_route_a_pipeline(endpoint, kb_enabled)

    # ------------------------------------------------------------------
    # Route A: Pre-flight LLM Router + Query Rewriter -> Local FTS5 -> Stream
    # ------------------------------------------------------------------
    def _run_route_a_pipeline(self, endpoint: str, kb_enabled: bool) -> None:
        kb_chunks: List[KBChunk] = []
        if kb_enabled and self.searcher is not None:
            need_search = True
            rewritten_query = ""

            if self.settings.enable_query_rewrite and not self._stop_requested:
                self.status_changed.emit(tr("正在分析问题并判断是否需要检索知识库..."))
                need_search, rewritten_query = route_and_rewrite_query(
                    settings=self.settings,
                    user_text=self.user_text,
                    recent_history=self.history_messages,
                )

            if self._stop_requested:
                self.finished_ok.emit("")
                return

            if not need_search:
                self.kb_ready.emit([], tr("模型判断无需检索知识库"))
                self.status_changed.emit(tr("无需检索知识库，正在生成回答..."))
            else:
                self.status_changed.emit(tr("正在检索本地 QGIS 知识库..."))
                search_query = (
                    f"{rewritten_query} {self.user_text}" if rewritten_query else self.user_text
                )
                kb_chunks = self.searcher.search(
                    query=search_query,
                    mode=self.mode,
                    top_k=self.settings.kb_top_k,
                )
                self.kb_ready.emit(kb_chunks, rewritten_query)
                self.status_changed.emit(
                    tr("已检索到 {count} 条参考资料，正在生成回答...", count=len(kb_chunks))
                )

        if self._stop_requested:
            self.finished_ok.emit("")
            return

        messages = self._assemble_messages(kb_chunks)
        self._stream_completion(endpoint, messages)

    # ------------------------------------------------------------------
    # Route B: Streaming Native Function Calling (`search_qgis_kb`)
    # ------------------------------------------------------------------
    def _stream_single_turn(
        self,
        endpoint: str,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[str, str, List[Dict[str, Any]]]:
        """执行单轮 SSE 流式请求：边收边推送正文与思考过程，同时自动拼装可能出现的工具调用参数。"""
        payload: Dict[str, Any] = {
            "model": self.settings.model.strip(),
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        safe_url = _validate_http_url(endpoint)
        headers = _build_headers(self.settings, accept="text/event-stream")
        req = urllib.request.Request(
            safe_url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        text_parts: List[str] = []
        reasoning_parts: List[str] = []
        tool_calls_by_idx: Dict[int, Dict[str, Any]] = {}

        with _open_http_url(req, timeout_sec=self.settings.timeout_sec) as resp:
            self._active_resp = resp
            try:
                content_type = (resp.headers.get("Content-Type") or "").lower()

                # Fallback if server ignored stream=True and returned plain JSON
                if "application/json" in content_type and "event-stream" not in content_type:
                    raw = resp.read().decode("utf-8", errors="replace")
                    data = json.loads(raw)
                    choices = data.get("choices") or []
                    if choices:
                        msg = choices[0].get("message") or {}
                        reasoning = msg.get("reasoning_content") or ""
                        if reasoning:
                            reasoning_parts.append(reasoning)
                            self.reasoning_received.emit(reasoning)
                        text = msg.get("content") or ""
                        if text:
                            text_parts.append(text)
                            self.chunk_received.emit(text)
                        tc_list = msg.get("tool_calls") or []
                        return "".join(text_parts), "".join(reasoning_parts), tc_list
                    return "", "", []

                for raw_line in resp:
                    if self._stop_requested:
                        break
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk_obj = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk_obj.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}

                    reasoning = delta.get("reasoning_content")
                    if reasoning:
                        reasoning_parts.append(reasoning)
                        self.reasoning_received.emit(reasoning)

                    content = delta.get("content")
                    if content:
                        text_parts.append(content)
                        self.chunk_received.emit(content)

                    for tc_delta in delta.get("tool_calls") or []:
                        idx = int(tc_delta.get("index", 0))
                        entry = tool_calls_by_idx.setdefault(
                            idx,
                            {
                                "id": "",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if tc_delta.get("id"):
                            entry["id"] = str(tc_delta["id"])
                        if tc_delta.get("type"):
                            entry["type"] = str(tc_delta["type"])
                        fn_delta = tc_delta.get("function") or {}
                        if fn_delta.get("name"):
                            entry["function"]["name"] += str(fn_delta["name"])
                        if fn_delta.get("arguments"):
                            entry["function"]["arguments"] += str(fn_delta["arguments"])
            finally:
                self._active_resp = None

        ordered_tool_calls = [
            tool_calls_by_idx[idx] for idx in sorted(tool_calls_by_idx.keys())
        ]
        return "".join(text_parts), "".join(reasoning_parts), ordered_tool_calls

    def _run_route_b_tool_calling(self, endpoint: str) -> bool:
        """Execute up to MAX_TOOL_ROUNDS of streaming autonomous tool-calling.

        Returns:
            True  if the turn was completely handled (answered, stopped, or hard auth/net error).
            False if the API rejected `tools` (HTTP 400/404/422/501) so caller falls back to Route A.
        """
        if self.searcher is None:
            return False
        messages = self._assemble_messages(kb_chunks=None)

        collected_chunks: List[KBChunk] = []
        seen_chunk_ids = set()
        executed_queries: List[str] = []

        search_kb_tool = _SEARCH_KB_TOOL if is_chinese_locale() else _SEARCH_KB_TOOL_EN

        for round_idx in range(MAX_TOOL_ROUNDS):
            if self._stop_requested:
                self.finished_ok.emit("")
                return True

            if round_idx == 0:
                self.status_changed.emit(tr("第 1 轮：模型正在分析制图需求并决定是否检索知识库..."))
            else:
                self.status_changed.emit(
                    tr(
                        "已完成 {queries} 次知识库检索，第 {round_num} 轮正在规划方案...",
                        queries=len(executed_queries),
                        round_num=round_idx + 1,
                    )
                )

            try:
                content, _reasoning, tool_calls = self._stream_single_turn(
                    endpoint, messages, tools=[search_kb_tool]
                )
            except ValueError as err:
                self.error_occurred.emit(str(err))
                return True
            except urllib.error.HTTPError as err:
                detail = _extract_http_error_detail(err)
                # If provider/model does not support Function Calling, fall back cleanly to Route A
                if err.code in (400, 404, 422, 501) and round_idx == 0:
                    self.stream_reset.emit()
                    self.status_changed.emit(tr("当前模型不支持工具调用，已自动切换至标准检索模式..."))
                    return False
                self._emit_http_error(err.code, detail)
                return True
            except Exception as exc:
                if self._stop_requested:
                    self.finished_ok.emit("")
                    return True
                if _is_timeout_exception(exc):
                    self.error_occurred.emit(
                        tr(
                            "模型响应超时（已等待 {timeout} 秒），请重试或切换更快的模型。",
                            timeout=self.settings.timeout_sec,
                        )
                    )
                    return True
                if isinstance(exc, urllib.error.URLError):
                    self.error_occurred.emit(
                        tr("网络连接失败，请检查网络或代理设置：{reason}", reason=exc.reason)
                    )
                    return True
                if round_idx == 0:
                    self.stream_reset.emit()
                    return False
                self.error_occurred.emit(tr("发生未预期错误：{exc}", exc=_mask_secrets(str(exc))))
                return True

            if self._stop_requested:
                self.finished_ok.emit(content)
                return True

            # Model decided NOT to call any (more) tools -> content was already streamed live!
            if not tool_calls:
                if not executed_queries:
                    self.kb_ready.emit([], tr("模型判断无需检索知识库"))
                self.finished_ok.emit(content)
                return True

            # Ensure paragraph separation if transitional text preceded tool_calls
            if content and not content.endswith("\n\n"):
                self.chunk_received.emit("\n\n" if not content.endswith("\n") else "\n")

            # Append assistant message with tool_calls
            messages.append(
                {
                    "role": "assistant",
                    "content": content or "",
                    "tool_calls": tool_calls,
                }
            )

            # Execute each search_qgis_kb tool call locally
            per_call_top_k = max(2, min(4, self.settings.kb_top_k))
            for call in tool_calls:
                call_id = call.get("id") or f"call_{round_idx}_{len(executed_queries)}"
                fn = call.get("function") or {}
                raw_args = fn.get("arguments") or "{}"
                query_str = ""
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                    if isinstance(parsed_args, dict):
                        query_str = str(parsed_args.get("query") or "").strip()
                except Exception:
                    query_str = str(raw_args).strip()

                if not query_str:
                    query_str = self.user_text

                executed_queries.append(query_str)
                self.status_changed.emit(tr("正在检索知识库：「{query}」...", query=query_str))
                hits = self.searcher.search(
                    query=query_str,
                    mode="cartography",
                    top_k=per_call_top_k,
                )
                for chunk in hits:
                    if chunk.chunk_id not in seen_chunk_ids:
                        seen_chunk_ids.add(chunk.chunk_id)
                        collected_chunks.append(chunk)

                tool_result_text = (
                    self.searcher.format_chunks_for_prompt(hits)
                    if hits
                    else tr("未在本地知识库中检索到与该关键词直接相关的片段，可尝试换一组 QGIS 官方术语或基于通用知识作答。")
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": tool_result_text,
                    }
                )

            sep = " ｜ " if is_chinese_locale() else " | "
            note = tr("自主检索：") + sep.join(executed_queries)
            self.kb_ready.emit(list(collected_chunks), note)

        # Hit MAX_TOOL_ROUNDS: stream final comprehensive plan without further tool calls
        self.status_changed.emit(tr("检索完成，正在整合最终分步制图方案..."))
        self._stream_completion(endpoint, messages)
        return True

    # ------------------------------------------------------------------
    # Standard SSE Streaming Completion
    # ------------------------------------------------------------------
    def _stream_completion(self, endpoint: str, messages: List[Dict[str, Any]]) -> None:
        try:
            full_text, _reasoning, _tools = self._stream_single_turn(
                endpoint, messages, tools=None
            )
            self.finished_ok.emit(full_text)
        except ValueError as err:
            self.error_occurred.emit(str(err))
        except urllib.error.HTTPError as err:
            self._emit_http_error(err.code, _extract_http_error_detail(err))
        except Exception as exc:
            if self._stop_requested:
                self.finished_ok.emit("")
                return
            if _is_timeout_exception(exc):
                self.error_occurred.emit(
                    tr(
                        "模型响应超时（已等待 {timeout} 秒），请重试或切换更快的模型。",
                        timeout=self.settings.timeout_sec,
                    )
                )
            elif isinstance(exc, urllib.error.URLError):
                self.error_occurred.emit(
                    tr("网络连接失败，请检查网络或代理设置：{reason}", reason=exc.reason)
                )
            else:
                self.error_occurred.emit(tr("发生未预期错误：{exc}", exc=_mask_secrets(str(exc))))

    def _emit_http_error(self, code: int, detail: str) -> None:
        if code == 401:
            self.error_occurred.emit(tr("API Key 无效或已过期 (HTTP 401)：{detail}", detail=detail))
        elif code == 400 and (
            "image" in detail.lower()
            or "vision" in detail.lower()
            or "multimodal" in detail.lower()
        ):
            self.error_occurred.emit(
                tr(
                    "当前模型不支持图片输入 (HTTP 400)，请移除图片或切换至视觉多模态模型。\n原始信息：{detail}",
                    detail=detail,
                )
            )
        else:
            self.error_occurred.emit(
                tr("API 请求失败 (HTTP {code})：{detail}", code=code, detail=detail)
            )
