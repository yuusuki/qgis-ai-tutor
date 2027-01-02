# -*- coding: utf-8 -*-
"""主停靠侧边栏界面（DockWidget）：整合顶部工程上下文开关、状态条、设置入口和两个独立模式标签页。"""

from pathlib import Path  # Python 标准库：定位本地知识库和 prompts/ 目录

# qgis.PyQt：Qt 图形界面组件，QDockWidget 是可停靠在 QGIS 左右两侧的面板容器
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,        # “附带当前工程上下文”勾选框
    QDialog,          # “预览上下文”只读弹窗
    QDialogButtonBox,
    QDockWidget,      # QGIS 右侧可停靠主面板
    QHBoxLayout,
    QLabel,           # 状态条文字（显示当前模型与知识库条数）
    QPlainTextEdit,   # 预览弹窗里的只读文本框
    QPushButton,      # “预览”“⚙ API 设置”按钮
    QTabWidget,       # 多标签页切换容器（承载“独立问答”和“制图方案”）
    QVBoxLayout,
    QWidget,
)

from ..core.config import PluginSettings, load_settings, save_settings
from ..core.context_collector import collect_qgis_context
from ..core.i18n import tr  # 中英文自动国际化翻译函数
from ..core.kb_search import KnowledgeBaseSearcher
from .chat_tab import ChatTab
from .settings_dialog import SettingsDialog, create_info_badge


class _ContextPreviewDialog(QDialog):
    """只读预览弹窗：让学生清楚看到勾选“附带当前工程上下文”后具体会发给大模型哪些图层信息。"""

    def __init__(self, context_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("当前 QGIS 工程上下文预览（只读）"))
        self.resize(520, 380)
        layout = QVBoxLayout(self)

        hint = QLabel(
            tr("勾选“附带当前工程上下文”后，以下信息会自动附带给大模型，帮助它结合你的真实图层进行指导：")
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#57606a;")
        layout.addWidget(hint)

        viewer = QPlainTextEdit()
        viewer.setReadOnly(True)
        viewer.setPlainText(context_text)
        viewer.setStyleSheet("font-family: Consolas, 'Microsoft YaHei UI', monospace; font-size: 13px;")
        layout.addWidget(viewer, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Close)
        btns.button(QDialogButtonBox.Close).setText(tr("关闭"))
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)


class QgisAiTutorDockWidget(QDockWidget):
    """插件主侧边栏：统筹全局设置、本地知识库检索器实例，以及“独立问答 / 制图方案”两个标签页。"""

    def __init__(self, iface, parent=None) -> None:
        super().__init__(tr("QGIS AI 教学助手"), parent)
        self.iface = iface
        self.setObjectName("QgisAiTutorDockWidget")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)

        self._plugin_dir = Path(__file__).resolve().parent.parent
        self._settings: PluginSettings = load_settings()
        self._searcher = KnowledgeBaseSearcher(self._plugin_dir / "data" / "qgis_kb.db")
        self._tabs = []

        self._build_ui()
        self._refresh_status_bar()

    def _build_ui(self) -> None:
        container = QWidget()
        container.setStyleSheet("font-size: 13px;")
        root_layout = QVBoxLayout(container)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(6)

        # --- Top Toolbar ---
        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        self.ctx_check = QCheckBox(tr("附带当前工程上下文"))
        self.ctx_check.setChecked(self._settings.include_qgis_context)
        self.ctx_check.toggled.connect(self._on_context_toggled)
        top_row.addWidget(self.ctx_check)

        top_row.addWidget(
            create_info_badge(
                tr(
                    "<b>附带当前工程上下文（只读）</b><br/>"
                    "勾选后，提问时会自动把你当前打开的图层名、坐标系（CRS）、字段名和 QGIS 版本发给 AI，"
                    "让它结合你的真实数据给出精准步骤。<br/>"
                    "本功能为纯只读采集，绝不会修改你的图层或工程文件；点击右侧「预览」可随时查看发送内容。"
                ),
                container,
            )
        )

        self.preview_ctx_btn = QPushButton(tr("预览"))
        self.preview_ctx_btn.setMinimumWidth(44)
        self.preview_ctx_btn.setToolTip(tr("查看当前将被发送给 AI 的工程上下文内容"))
        self.preview_ctx_btn.clicked.connect(self._on_preview_context)
        top_row.addWidget(self.preview_ctx_btn)

        top_row.addStretch(1)

        self.settings_btn = QPushButton(tr("⚙ API 设置"))
        self.settings_btn.clicked.connect(self.open_settings_dialog)
        top_row.addWidget(self.settings_btn)

        root_layout.addLayout(top_row)

        # --- Status Strip ---
        self.status_label = QLabel("")
        self.status_label.setTextFormat(Qt.PlainText)
        self.status_label.setStyleSheet(
            "font-size:12px;color:#57606a;padding:3px 5px;"
            "background:#f6f8fa;border-radius:4px;"
        )
        root_layout.addWidget(self.status_label)

        # --- Two Independent Mode Tabs ---
        self.tab_widget = QTabWidget()
        prompts_dir = self._plugin_dir / "prompts"

        tab_specs = [
            (
                "qa",
                tr("💬 独立问答"),
                tr("欢迎来到 **独立问答** 模式！适合随时查询 QGIS 按钮位置、工具箱路径、参数含义或排查报错。"),
                tr("直接描述你遇到的操作问题、工具名或粘贴报错截图（Enter 发送，Shift+Enter 换行，支持 Ctrl+V 粘贴截图）..."),
                prompts_dir / "qa.txt",
            ),
            (
                "cartography",
                tr("🗺️ 制图方案"),
                tr("欢迎来到 **制图方案规划** 模式！告诉我你想做出一张什么样子的地图（也可以贴一张参考效果图），我会结合你的现有图层为你规划分步详细路径。"),
                tr("描述你想做的地图效果、目标主题或粘贴参考图..."),
                prompts_dir / "cartography.txt",
            ),
        ]

        for mode, label, welcome, placeholder, prompt_path in tab_specs:
            tab = ChatTab(
                mode=mode,
                title=label,
                welcome_text=welcome,
                placeholder_text=placeholder,
                prompt_path=prompt_path,
                searcher=self._searcher,
                get_settings=self.get_settings,
                is_context_enabled=self.is_context_enabled,
                iface=self.iface,
                parent=self,
            )
            tab.open_settings_requested.connect(self.open_settings_dialog)
            self._tabs.append(tab)
            self.tab_widget.addTab(tab, label)

        root_layout.addWidget(self.tab_widget, 1)
        self.setWidget(container)

    def get_settings(self) -> PluginSettings:
        return self._settings

    def is_context_enabled(self) -> bool:
        return self.ctx_check.isChecked()

    def _on_context_toggled(self, checked: bool) -> None:
        self._settings.include_qgis_context = checked
        save_settings(self._settings)

    def _on_preview_context(self) -> None:
        ctx = collect_qgis_context(self.iface)
        dlg = _ContextPreviewDialog(ctx, self)
        exec_fn = getattr(dlg, "exec", None) or dlg.exec_
        exec_fn()

    def open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self)
        exec_fn = getattr(dlg, "exec", None) or dlg.exec_
        if exec_fn() == QDialog.Accepted:
            self._settings = dlg.get_settings()
            self._settings.include_qgis_context = self.ctx_check.isChecked()
            self._refresh_status_bar()

    def _refresh_status_bar(self) -> None:
        stats = self._searcher.get_stats()
        if stats.get("status") == "ok":
            kb_text = tr("📚 知识库就绪（{count} 条）", count=stats.get("total_chunks", "?"))
        else:
            kb_text = tr("⚠️ 未找到知识库索引")

        if self._settings.is_configured():
            vision_tag = tr("｜支持发图") if self._settings.supports_vision() else tr("｜纯文本")
            model_text = f"🤖 {self._settings.model}{vision_tag}"
            self.settings_btn.setStyleSheet("")
        else:
            model_text = tr("⚠️ 请先点击右上角「API 设置」填写 API Key")
            self.settings_btn.setStyleSheet(
                "QPushButton { background-color:#fff8c5; border:1px solid #d4a72c; "
                "border-radius:4px; padding:3px 8px; font-weight:bold; color:#7d4e00; }"
            )

        self.status_label.setText(f"{model_text}   •   {kb_text}")

    def cleanup(self) -> None:
        """Stop any running background workers on plugin unload."""
        for tab in self._tabs:
            tab.stop_worker()
