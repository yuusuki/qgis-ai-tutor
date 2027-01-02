# -*- coding: utf-8 -*-
"""插件设置弹窗界面：让用户选择服务商预设、填写 API Key、配置检索开关并一键测试连接。"""

# qgis.PyQt.QtCore 提供信号槽、后台线程、坐标点与对齐常量
from qgis.PyQt.QtCore import QPoint, Qt, QThread, pyqtSignal
# qgis.PyQt.QtWidgets 提供弹窗、输入框、下拉框、勾选框、按钮、表单布局和悬停提示气泡
from qgis.PyQt.QtWidgets import (
    QCheckBox,        # 勾选框（如是否启用知识库）
    QComboBox,        # 下拉选择框（服务商预设、模型列表）
    QDialog,          # 独立弹出窗口基类
    QDialogButtonBox, # 底部“保存/取消”标准按钮组
    QFormLayout,      # “标签: 控件”两列对齐的表单布局
    QGroupBox,        # 带标题的分组方框
    QHBoxLayout,      # 水平排列布局
    QLabel,           # 纯文字提示标签
    QLineEdit,        # 单行文本输入框（地址、API Key）
    QPushButton,      # 普通可点击按钮
    QSpinBox,         # 数字微调框（检索片段数）
    QToolButton,      # 小型图标/文字按钮（用来做圆形“!”提示按钮）
    QToolTip,         # 点击“!”时手动弹出悬停说明气泡
    QVBoxLayout,      # 垂直排列布局
    QWidget,          # 通用空白容器控件
)

from ..core.config import (
    PRESET_BY_KEY,
    PROVIDER_PRESETS,
    PluginSettings,
    load_settings,
    save_settings,
)
from ..core.i18n import tr  # 中英文自动国际化翻译函数
from ..core.llm_client import test_api_connection


def create_info_badge(tooltip_html: str, parent=None) -> QToolButton:
    """创建一个淡蓝色圆形“!”小按钮：鼠标悬停或直接点击时浮现参数解释弹窗。"""
    btn = QToolButton(parent)
    btn.setText("!")
    btn.setFixedSize(18, 18)
    btn.setCursor(Qt.WhatsThisCursor)
    btn.setFocusPolicy(Qt.NoFocus)
    btn.setToolTip(tooltip_html)
    btn.setStyleSheet(
        "QToolButton {"
        "  background-color: #e8f0fe;"
        "  color: #1a73e8;"
        "  border: 1px solid #a8c7fa;"
        "  border-radius: 9px;"
        "  font-weight: bold;"
        "  font-size: 12px;"
        "  padding: 0px;"
        "}"
        "QToolButton:hover {"
        "  background-color: #1a73e8;"
        "  color: #ffffff;"
        "  border-color: #1a73e8;"
        "}"
    )
    btn.clicked.connect(
        lambda: QToolTip.showText(btn.mapToGlobal(QPoint(0, btn.height())), tooltip_html, btn)
    )
    return btn


def _with_info(widget: QWidget, tooltip_html: str, stretch_widget: bool = True) -> QWidget:
    """Wrap a control with a trailing circular '!' info badge."""
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    if stretch_widget:
        row.addWidget(widget, 1)
    else:
        row.addWidget(widget)
    row.addWidget(create_info_badge(tooltip_html, box))
    if not stretch_widget:
        row.addStretch(1)
    return box


_ORPHAN_TEST_WORKERS: set = set()


class _ConnectionTestWorker(QThread):
    """后台测试连接线程：防止点击“测试连接”等待网络响应时把设置窗口卡死。"""

    done = pyqtSignal(bool, str)

    def __init__(self, settings: PluginSettings, parent=None) -> None:
        super().__init__(parent)
        self.settings = settings

    def run(self) -> None:
        ok, msg = test_api_connection(self.settings)
        self.done.emit(ok, msg)


class SettingsDialog(QDialog):
    """设置弹窗主类：展示并读写大模型 API 与本地知识库检索参数。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("QGIS AI 教学助手 — 设置"))
        self.setMinimumWidth(520)
        self.setStyleSheet("QDialog { font-size: 13px; }")
        self._test_worker = None
        self._loading = True

        self._settings = load_settings()
        self._build_ui()
        self._populate_from_settings(self._settings)
        self._loading = False

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        # --- API Configuration Group ---
        api_group = QGroupBox(tr("大模型 API 配置（兼容 OpenAI 协议）"))
        api_form = QFormLayout(api_group)
        api_form.setSpacing(8)

        self.provider_combo = QComboBox()
        for preset in PROVIDER_PRESETS:
            self.provider_combo.addItem(tr(preset.label), preset.key)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        api_form.addRow(
            tr("服务商预设:"),
            _with_info(
                self.provider_combo,
                tr(
                    "<b>服务商预设</b><br/>"
                    "选择你购买或申请 API Key 的平台后，下方会自动填好对应的接口地址和常用模型，零基础同学无需手动查找地址。"
                ),
            ),
        )

        self.provider_hint_label = QLabel("")
        self.provider_hint_label.setWordWrap(True)
        self.provider_hint_label.setStyleSheet("color:#57606a;font-size:12px;")
        api_form.addRow("", self.provider_hint_label)

        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText(tr("例如：https://api.deepseek.com/v1"))
        api_form.addRow(
            "API Base URL:",
            _with_info(
                self.base_url_edit,
                tr(
                    "<b>API 接口地址</b><br/>"
                    "大模型服务商的 OpenAI 兼容请求地址。选好上方预设后会自动填充，一般无需改动；<br/>"
                    "如使用第三方中转站或学校自建接口，请在此填写对应地址（通常以 /v1 结尾）。"
                ),
            ),
        )

        key_container = QWidget()
        key_row = QHBoxLayout(key_container)
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(6)
        self.api_key_edit = QLineEdit()
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        self.api_key_edit.setPlaceholderText(tr("粘贴你的 API Key（仅保存在本机 QGIS 配置中）"))
        self.toggle_key_btn = QPushButton(tr("显示"))
        self.toggle_key_btn.setFixedWidth(52)
        self.toggle_key_btn.setCheckable(True)
        self.toggle_key_btn.toggled.connect(self._on_toggle_key_visibility)
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(self.toggle_key_btn)
        key_row.addWidget(
            create_info_badge(
                tr(
                    "<b>API Key（访问密钥）</b><br/>"
                    "你在大模型平台控制台创建的个人密钥（通常以 sk- 开头）。<br/>"
                    "密钥仅保存在你本机电脑的 QGIS 配置里，不会写入工程文件，也不会上传给任何第三方。"
                ),
                key_container,
            )
        )
        api_form.addRow("API Key:", key_container)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.NoInsert)
        api_form.addRow(
            tr("模型名称:"),
            _with_info(
                self.model_combo,
                tr(
                    "<b>模型名称</b><br/>"
                    "可从下拉列表选择，也可以直接手动输入该平台支持的任意最新模型 ID。<br/>"
                    "不同模型的速度、准确度与价格不同；如需发送截图或参考地图，请选用具备识图能力的模型。"
                ),
            ),
        )

        self.vision_badge = QLabel(tr("请注意：若想发图请使用有识图能力的模型"))
        self.vision_badge.setWordWrap(True)
        self.vision_badge.setStyleSheet("color:#9a6700;font-size:12px;")
        api_form.addRow(tr("图片支持:"), self.vision_badge)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton(tr("测试连接"))
        self.test_btn.clicked.connect(self._on_test_clicked)
        self.test_status_label = QLabel("")
        self.test_status_label.setTextFormat(Qt.PlainText)
        self.test_status_label.setWordWrap(True)
        test_row.addWidget(self.test_btn)
        test_row.addWidget(self.test_status_label, 1)
        api_form.addRow("", test_row)

        layout.addWidget(api_group)

        # --- RAG Options Group ---
        rag_group = QGroupBox(tr("知识库检索参数"))
        rag_form = QFormLayout(rag_group)
        rag_form.setSpacing(8)

        self.use_kb_check = QCheckBox(tr("启用内置 QGIS 中文知识库检索（推荐开启）"))
        rag_form.addRow(
            "",
            _with_info(
                self.use_kb_check,
                tr(
                    "<b>内置本地知识库</b><br/>"
                    "开启后，插件会在本地离线检索 QGIS 中文手册与处理工具箱路径，大幅减少 AI 编造菜单位置或套用 ArcGIS 菜单的情况。<br/>"
                    "关闭后将直接由大模型依靠自身通用知识作答。"
                ),
                stretch_widget=False,
            ),
        )

        self.rewrite_check = QCheckBox(tr("启用智能检索路由与词改写（推荐）"))
        rag_form.addRow(
            "",
            _with_info(
                self.rewrite_check,
                tr(
                    "<b>智能检索路由与词改写</b><br/>"
                    "• <b>独立问答模式</b>：由 AI 先判断是否需要查库（闲聊或纯概念自动跳过），需要时把大白话翻译成专业 QGIS 术语再查库。<br/>"
                    "• <b>制图方案模式</b>：由 AI 通过工具调用自主决定查库时机与次数（不支持工具调用的模型会自动降级）。<br/>"
                    "关闭后将直接用原话查本地库（速度稍快，但对零基础大白话理解较弱）。"
                ),
                stretch_widget=False,
            ),
        )

        self.kb_top_k_spin = QSpinBox()
        self.kb_top_k_spin.setRange(1, 10)
        self.kb_top_k_spin.setSuffix(tr(" 条片段"))
        rag_form.addRow(
            tr("每次检索片段数:"),
            _with_info(
                self.kb_top_k_spin,
                tr(
                    "<b>每次检索返回片段数（默认 4 条）</b><br/>"
                    "控制每次查本地知识库最多给 AI 参考多少条手册片段。<br/>"
                    "• <b>调小（2~4 条）</b>：更省 Token、回答更聚焦、不容易被无关内容干扰。<br/>"
                    "• <b>调大（6~10 条）</b>：覆盖面更广，但单次提问消耗的 Token 会略微增加。"
                ),
                stretch_widget=False,
            ),
        )

        layout.addWidget(rag_group)

        # --- Attribution Footer ---
        footer = QLabel(
            tr(
                "内置知识库源自 GitHub: yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese (CC BY-SA 4.0)\n"
                "对话上下文默认完整保留，仅在点击“清空对话”时重置；提示词文件位于插件 prompts/ 目录。"
            )
        )
        footer.setWordWrap(True)
        footer.setStyleSheet("color:#6e7781;font-size:12px;padding-top:4px;")
        layout.addWidget(footer)

        # --- Dialog Buttons ---
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText(tr("保存设置"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("取消"))
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _populate_from_settings(self, s: PluginSettings) -> None:
        idx = self.provider_combo.findData(s.provider)
        if idx < 0:
            idx = self.provider_combo.findData("custom")
        self.provider_combo.setCurrentIndex(max(0, idx))

        preset = PRESET_BY_KEY.get(s.provider)
        self._refresh_model_suggestions(preset)
        self.provider_hint_label.setText(tr(preset.hint) if preset else "")

        self.base_url_edit.setText(s.base_url)
        self.api_key_edit.setText(s.api_key)
        self.model_combo.setCurrentText(s.model)

        self.use_kb_check.setChecked(s.use_kb)
        self.rewrite_check.setChecked(s.enable_query_rewrite)
        self.kb_top_k_spin.setValue(s.kb_top_k)

    def _refresh_model_suggestions(self, preset) -> None:
        current = self.model_combo.currentText()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        if preset:
            for m in preset.suggested_models:
                self.model_combo.addItem(m)
        if current:
            self.model_combo.setCurrentText(current)
        self.model_combo.blockSignals(False)

    def _on_provider_changed(self) -> None:
        if self._loading:
            return
        key = self.provider_combo.currentData()
        preset = PRESET_BY_KEY.get(key)
        if not preset:
            return
        self.provider_hint_label.setText(tr(preset.hint))
        if preset.base_url:
            self.base_url_edit.setText(preset.base_url)
        self._refresh_model_suggestions(preset)
        if preset.default_model:
            self.model_combo.setCurrentText(preset.default_model)

    def _on_toggle_key_visibility(self, checked: bool) -> None:
        self.api_key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self.toggle_key_btn.setText(tr("隐藏") if checked else tr("显示"))

    def _collect_current_settings(self) -> PluginSettings:
        return PluginSettings(
            provider=str(self.provider_combo.currentData() or "custom"),
            base_url=self.base_url_edit.text().strip(),
            api_key=self.api_key_edit.text().strip(),
            model=self.model_combo.currentText().strip(),
            use_kb=self.use_kb_check.isChecked(),
            enable_query_rewrite=self.rewrite_check.isChecked(),
            kb_top_k=int(self.kb_top_k_spin.value()),
            include_qgis_context=self._settings.include_qgis_context,
            timeout_sec=self._settings.timeout_sec,
        )

    def _on_test_clicked(self) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            return
        s = self._collect_current_settings()
        self.test_btn.setEnabled(False)
        self.test_status_label.setText(tr("正在测试连接，请稍候..."))
        self.test_status_label.setStyleSheet("color:#57606a;")

        self._test_worker = _ConnectionTestWorker(s, self)
        self._test_worker.done.connect(self._on_test_done)
        self._test_worker.finished.connect(self._on_test_worker_finished)
        self._test_worker.start()

    def _on_test_worker_finished(self) -> None:
        worker = self.sender()
        if worker is self._test_worker:
            self._test_worker = None
        if worker is not None:
            worker.deleteLater()

    def _detach_test_worker(self) -> None:
        """弹窗关闭时若连接测试仍在等待网络返回，安全剥离线程防止 Qt 销毁运行中 QThread 闪退。"""
        worker = self._test_worker
        if worker is None:
            return
        self._test_worker = None
        if worker.isRunning():
            for sig in (worker.done, worker.finished):
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    continue
            worker.setParent(None)
            _ORPHAN_TEST_WORKERS.add(worker)

            def _cleanup(w=worker) -> None:
                _ORPHAN_TEST_WORKERS.discard(w)
                w.deleteLater()

            worker.finished.connect(_cleanup)
            if not worker.isRunning():
                _cleanup()
        else:
            worker.deleteLater()

    def closeEvent(self, event) -> None:
        self._detach_test_worker()
        super().closeEvent(event)

    def reject(self) -> None:
        self._detach_test_worker()
        super().reject()

    def _on_test_done(self, ok: bool, msg: str) -> None:
        self.test_btn.setEnabled(True)
        self.test_status_label.setText(msg)
        if ok:
            self.test_status_label.setStyleSheet("color:#1a7f37;")
        else:
            self.test_status_label.setStyleSheet("color:#cf222e;")

    def _on_save(self) -> None:
        self._detach_test_worker()
        new_settings = self._collect_current_settings()
        save_settings(new_settings)
        self._settings = new_settings
        self.accept()

    def get_settings(self) -> PluginSettings:
        return self._settings
