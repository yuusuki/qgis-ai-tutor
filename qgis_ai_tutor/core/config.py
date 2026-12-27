# -*- coding: utf-8 -*-
"""Configuration, provider presets, and QSettings persistence for QGIS AI Tutor."""

from dataclasses import dataclass
from typing import Dict, List, Tuple

try:
    from qgis.PyQt.QtCore import QSettings
except ImportError:
    QSettings = None


@dataclass(frozen=True)
class ProviderPreset:
    """Pre-configured OpenAI-compatible API provider."""

    key: str
    label: str
    base_url: str
    default_model: str
    suggested_models: Tuple[str, ...]
    vision_models: Tuple[str, ...]  # lowercase substrings or exact names supporting vision
    api_key_optional: bool = False
    hint: str = ""


PROVIDER_PRESETS: List[ProviderPreset] = [
    ProviderPreset(
        key="deepseek",
        label="DeepSeek (深度求索)",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        suggested_models=("deepseek-chat", "deepseek-reasoner"),
        vision_models=(),
        hint="性价比极高，但官方模型目前为纯文本接口（不支持发送图片）。",
    ),
    ProviderPreset(
        key="siliconflow",
        label="硅基流动 (SiliconFlow)",
        base_url="https://api.siliconflow.cn/v1",
        default_model="Qwen/Qwen2.5-72B-Instruct",
        suggested_models=(
            "Qwen/Qwen2.5-72B-Instruct",
            "deepseek-ai/DeepSeek-V3",
            "Qwen/Qwen2.5-VL-72B-Instruct",
            "THUDM/GLM-4.1V-9B-Thinking",
        ),
        vision_models=("vl", "4v", "vision", "qvq"),
        hint="国内聚合平台，同时提供纯文本和带 VL 的视觉多模态模型。",
    ),
    ProviderPreset(
        key="dashscope",
        label="阿里云百炼 (通义千问)",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_model="qwen-plus",
        suggested_models=("qwen-plus", "qwen-max", "qwen-vl-max", "qwen-vl-plus"),
        vision_models=("qwen-vl", "qvq", "omni"),
        hint="支持中文极佳；需要发送截图/参考图时请选择 qwen-vl-max 或 qwen-vl-plus。",
    ),
    ProviderPreset(
        key="zhipu",
        label="智谱清言 (GLM)",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        default_model="glm-4-flash",
        suggested_models=("glm-4-flash", "glm-4-plus", "glm-4v-flash", "glm-4v-plus"),
        vision_models=("4v", "vision"),
        hint="glm-4-flash 与 glm-4v-flash 适合学生低成本体验。",
    ),
    ProviderPreset(
        key="moonshot",
        label="Kimi (Moonshot)",
        base_url="https://api.moonshot.cn/v1",
        default_model="moonshot-v1-8k",
        suggested_models=("moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-8k-vision-preview"),
        vision_models=("vision",),
        hint="长文本能力强；发图请选用带 vision 的模型。",
    ),
    ProviderPreset(
        key="openai",
        label="OpenAI",
        base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        suggested_models=("gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"),
        vision_models=("gpt-4o", "gpt-4.1", "gpt-4-turbo", "o1", "o3", "o4"),
        hint="GPT-4o 系列原生支持文本与图片多模态分析。",
    ),
    ProviderPreset(
        key="ollama",
        label="本地 Ollama",
        base_url="http://localhost:11434/v1",
        default_model="qwen2.5:7b",
        suggested_models=("qwen2.5:7b", "qwen2.5vl:7b", "deepseek-r1:8b", "llama3.2-vision"),
        vision_models=("vl", "vision", "llava", "minicpm-v"),
        api_key_optional=True,
        hint="本地离线部署无需 API Key（可留空或填 ollama）。",
    ),
    ProviderPreset(
        key="custom",
        label="自定义 OpenAI 兼容接口",
        base_url="",
        default_model="",
        suggested_models=(),
        vision_models=("vl", "vision", "4o", "4v", "claude-3", "gemini", "gpt-4.1"),
        hint="支持任意兼容 /chat/completions 协议的中转站或学校自建服务。",
    ),
]

PRESET_BY_KEY: Dict[str, ProviderPreset] = {p.key: p for p in PROVIDER_PRESETS}

# Generic vision keywords used as heuristic when user enters a custom model name
_GENERIC_VISION_HINTS = (
    "vl",
    "vision",
    "4v",
    "gpt-4o",
    "gpt-4.1",
    "gpt-5",
    "gemini",
    "claude-3",
    "claude-sonnet",
    "claude-opus",
    "llava",
    "omni",
    "qvq",
)

SETTINGS_PREFIX = "QgisAiTutor"


@dataclass
class PluginSettings:
    """User-configurable plugin settings."""

    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    model: str = "deepseek-chat"
    use_kb: bool = True
    enable_query_rewrite: bool = True
    kb_top_k: int = 4
    include_qgis_context: bool = True
    timeout_sec: int = 240

    def is_configured(self) -> bool:
        preset = PRESET_BY_KEY.get(self.provider)
        key_optional = preset.api_key_optional if preset else False
        has_key = bool(self.api_key.strip()) or key_optional
        return bool(self.base_url.strip()) and bool(self.model.strip()) and has_key

    def supports_vision(self) -> bool:
        """Heuristic check for whether the selected provider/model supports image inputs."""
        model_lower = (self.model or "").strip().lower()
        if not model_lower:
            return False

        preset = PRESET_BY_KEY.get(self.provider)
        if preset and preset.key == "deepseek":
            # Official DeepSeek API models are text-only
            return False

        if preset and preset.vision_models:
            for hint in preset.vision_models:
                if hint in model_lower:
                    return True

        for hint in _GENERIC_VISION_HINTS:
            if hint in model_lower:
                return True
        return False


def _to_bool(val, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() in ("1", "true", "yes", "on")
    if val is None:
        return default
    return bool(val)


def load_settings() -> PluginSettings:
    """Load settings from QGIS QSettings."""
    if QSettings is None:
        return PluginSettings()
    qs = QSettings()
    qs.beginGroup(SETTINGS_PREFIX)
    try:
        return PluginSettings(
            provider=str(qs.value("provider", "deepseek")),
            base_url=str(qs.value("base_url", "https://api.deepseek.com/v1")),
            api_key=str(qs.value("api_key", "")),
            model=str(qs.value("model", "deepseek-chat")),
            use_kb=_to_bool(qs.value("use_kb", True), True),
            enable_query_rewrite=_to_bool(qs.value("enable_query_rewrite", True), True),
            kb_top_k=int(qs.value("kb_top_k", 4)),
            include_qgis_context=_to_bool(qs.value("include_qgis_context", True), True),
            timeout_sec=max(180, int(qs.value("timeout_sec", 240))),
        )
    finally:
        qs.endGroup()


def save_settings(settings: PluginSettings) -> None:
    """Persist settings into QGIS QSettings."""
    if QSettings is None:
        return
    qs = QSettings()
    qs.beginGroup(SETTINGS_PREFIX)
    try:
        qs.setValue("provider", settings.provider)
        qs.setValue("base_url", settings.base_url.strip())
        qs.setValue("api_key", settings.api_key.strip())
        qs.setValue("model", settings.model.strip())
        qs.setValue("use_kb", bool(settings.use_kb))
        qs.setValue("enable_query_rewrite", bool(settings.enable_query_rewrite))
        qs.setValue("kb_top_k", int(settings.kb_top_k))
        qs.setValue("include_qgis_context", bool(settings.include_qgis_context))
        qs.setValue("timeout_sec", int(settings.timeout_sec))
    finally:
        qs.endGroup()
