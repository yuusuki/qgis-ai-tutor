# -*- coding: utf-8 -*-
"""单个独立聊天标签页界面（独立问答 / 制图方案各自实例化一个 ChatTab，聊天记录互不干扰）。

负责：展示聊天气泡、接收用户输入与 Ctrl+V 截图粘贴、上传图片缩略图预览、纯文本模型发图提醒、
实时读取磁盘上的提示词文件、启动后台线程发请求并流式刷新界面。
"""

import html     # Python 标准库：转义特殊符号，防止用户提问里的 < > 破坏气泡 HTML
import logging  # Python 标准库：记录提示词读取失败等异常日志
from dataclasses import dataclass, field  # Python 标准库：定义图片附件和单条聊天记录的数据结构
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# qgis.PyQt.QtCore：内存缓冲区（把图片转成字节流）、定时器（流式刷新节流）、URL 解析与信号
from qgis.PyQt.QtCore import QBuffer, QIODevice, Qt, QTimer, QUrl, pyqtSignal
# qgis.PyQt.QtGui：处理图片对象（QImage/QPixmap）、键盘事件和调用系统浏览器打开外链
from qgis.PyQt.QtGui import QDesktopServices, QImage, QKeyEvent, QPixmap
# qgis.PyQt.QtWidgets：文件选择弹窗、消息提示框、多行输入框、富文本浏览框和布局控件
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFileDialog,    # 选择本地图片的文件弹窗
    QFrame,         # 带边框的附件缩略图条容器
    QHBoxLayout,
    QLabel,
    QMessageBox,    # 警告/确认弹窗（未填 Key、纯文本模型发图提醒）
    QPlainTextEdit, # 底部多行文本输入框
    QPushButton,
    QSizePolicy,
    QTextBrowser,   # 上方聊天记录显示区（支持渲染 HTML 和点击链接）
    QVBoxLayout,
    QWidget,
)

from ..core.config import PluginSettings
from ..core.context_collector import collect_qgis_context
from ..core.i18n import is_chinese_locale, tr  # 中英文自动国际化支持
from ..core.kb_search import KBChunk, KnowledgeBaseSearcher
from ..core.llm_client import (
    LLMStreamWorker,
    encode_bytes_to_data_url,
)
from .markdown_renderer import markdown_to_html


# 卸载插件时若仍有后台线程阻塞在网络请求里，先将其从父控件剥离并暂存在此集合中，
# 等线程自然结束后自动释放，防止 Qt C++ 报 "QThread: Destroyed while thread is still running" 闪退。
_ORPHAN_WORKERS: set = set()
MAX_IMAGE_FILE_BYTES = 20 * 1024 * 1024  # 20 MB


def _exec_dialog(dialog) -> int:
    """兼容 PyQt5 与 PyQt6 的模态弹窗执行方式（PyQt6 已移除 exec_）。"""
    exec_fn = getattr(dialog, "exec", None) or dialog.exec_
    return exec_fn()


@dataclass
class AttachedImage:
    """暂存在内存中的待发送图片（包含文件名、Base64 数据地址和界面显示用的小缩略图）。"""

    name: str
    data_url: str
    pixmap: QPixmap


@dataclass
class ChatEntry:
    """Single message stored in a tab's conversation transcript."""

    role: str  # "user" | "assistant" | "system_notice"
    text: str
    image_names: List[str] = field(default_factory=list)
    kb_chunks: List[KBChunk] = field(default_factory=list)
    rewritten_query: str = ""
    reasoning: str = ""
    reasoning_expanded: bool = True       # 思考中默认展开，正文开始输出后自动收起
    reasoning_user_toggled: bool = False  # 记录用户是否手动点过展开/收起
    status_text: str = ""
    _cached_html: str = ""                # 已完成消息的 HTML 渲染缓存，避免流式输出时重复解析历史
    _cached_sig: tuple = ()


class ChatInputEdit(QPlainTextEdit):
    """自定义多行输入框：支持按 Enter 直接发送、Shift+Enter 换行，以及 Ctrl+V 直接粘贴剪贴板截图。"""

    send_requested = pyqtSignal()
    image_pasted = pyqtSignal(QImage)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if event.modifiers() & Qt.ShiftModifier:
                super().keyPressEvent(event)
            else:
                event.accept()
                self.send_requested.emit()
            return
        super().keyPressEvent(event)

    def insertFromMimeData(self, source) -> None:
        if source is not None and source.hasImage():
            img = source.imageData()
            if isinstance(img, QImage) and not img.isNull():
                self.image_pasted.emit(img)
                return
        super().insertFromMimeData(source)


def _qimage_to_compressed_data_url(image: QImage, max_side: int = 1600) -> str:
    """把过大的高分辨率截图等比缩小并压缩成 JPEG 的 Base64 字符串，节省上传流量和 Token。"""
    if image.width() > max_side or image.height() > max_side:
        image = image.scaled(
            max_side, max_side, Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    # JPEG is much smaller for photos/screenshots while preserving sharp text at q=85
    if image.save(buf, "JPEG", 85):
        raw = bytes(buf.data())
        return encode_bytes_to_data_url(raw, "image/jpeg")
    buf.close()
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "PNG")
    return encode_bytes_to_data_url(bytes(buf.data()), "image/png")


class ChatTab(QWidget):
    """单个模式标签页主控件：管理该标签页的独立对话历史、附件栏、发送/停止按钮和消息渲染。"""

    open_settings_requested = pyqtSignal()

    def __init__(
        self,
        mode: str,
        title: str,
        welcome_text: str,
        placeholder_text: str,
        prompt_path: Path,
        searcher: KnowledgeBaseSearcher,
        get_settings: Callable[[], PluginSettings],
        is_context_enabled: Callable[[], bool],
        iface=None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self.title = title
        self.welcome_text = welcome_text
        self.prompt_path = prompt_path
        self.searcher = searcher
        self.get_settings = get_settings
        self.is_context_enabled = is_context_enabled
        self.iface = iface

        self._entries: List[ChatEntry] = []
        self._attachments: List[AttachedImage] = []
        self._worker: Optional[LLMStreamWorker] = None
        self._streaming_entry: Optional[ChatEntry] = None
        self._paste_counter = 0

        # 流式渲染节流定时器（每 50ms 最多重绘一次，消除逐 Token 全量重排造成的界面卡顿）
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(50)
        self._render_timer.timeout.connect(lambda: self._render_transcript(scroll_bottom=True))

        self._build_ui(placeholder_text)
        self._render_transcript()

    def _build_ui(self, placeholder_text: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # --- Chat Transcript Area ---
        self.transcript = QTextBrowser()
        self.transcript.setOpenLinks(False)
        self.transcript.anchorClicked.connect(self._on_anchor_clicked)
        self.transcript.setStyleSheet(
            "QTextBrowser {"
            "  background-color: #ffffff;"
            "  border: 1px solid #d0d7de;"
            "  border-radius: 6px;"
            "  padding: 6px;"
            "  font-family: 'Microsoft YaHei UI', 'Segoe UI', sans-serif;"
            "  font-size: 14px;"
            "}"
        )
        layout.addWidget(self.transcript, 1)

        # --- Attachment Preview Strip (hidden when empty) ---
        self.attach_container = QFrame()
        self.attach_container.setStyleSheet(
            "QFrame { background-color: #f6f8fa; border: 1px solid #d8dee4; border-radius: 4px; }"
        )
        self.attach_layout = QHBoxLayout(self.attach_container)
        self.attach_layout.setContentsMargins(6, 4, 6, 4)
        self.attach_layout.setSpacing(6)
        self.attach_container.setVisible(False)
        layout.addWidget(self.attach_container)

        # --- Input Box ---
        self.input_edit = ChatInputEdit()
        self.input_edit.setPlaceholderText(placeholder_text)
        self.input_edit.setMaximumHeight(92)
        self.input_edit.setMinimumHeight(56)
        self.input_edit.setStyleSheet(
            "QPlainTextEdit {"
            "  border: 1px solid #c8d1da;"
            "  border-radius: 6px;"
            "  padding: 5px;"
            "  font-family: 'Microsoft YaHei UI', 'Segoe UI', sans-serif;"
            "  font-size: 14px;"
            "}"
            "QPlainTextEdit:focus { border: 1px solid #1a73e8; }"
        )
        self.input_edit.send_requested.connect(self._on_send_or_stop)
        self.input_edit.image_pasted.connect(self._on_image_pasted)
        layout.addWidget(self.input_edit)

        # --- Bottom Action Bar ---
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)

        self.add_img_btn = QPushButton(tr("📎 图片"))
        self.add_img_btn.setToolTip(tr("上传参考地图或报错截图（也支持直接在输入框按 Ctrl+V 粘贴截图）"))
        self.add_img_btn.clicked.connect(self._on_pick_image)
        btn_row.addWidget(self.add_img_btn)

        self.clear_btn = QPushButton(tr("清空对话"))
        self.clear_btn.setToolTip(tr("清空当前标签页的聊天记录（不影响其他标签页）"))
        self.clear_btn.clicked.connect(self._on_clear_chat)
        btn_row.addWidget(self.clear_btn)

        btn_row.addStretch(1)

        self.send_btn = QPushButton(tr("发送"))
        self.send_btn.setMinimumWidth(78)
        self.send_btn.setStyleSheet(
            "QPushButton {"
            "  background-color: #1a73e8; color: white; font-weight: bold;"
            "  border: none; border-radius: 5px; padding: 5px 14px;"
            "}"
            "QPushButton:hover { background-color: #1558b0; }"
        )
        self.send_btn.clicked.connect(self._on_send_or_stop)
        btn_row.addWidget(self.send_btn)

        layout.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Prompt loading
    # ------------------------------------------------------------------
    def _load_system_prompt(self) -> str:
        """每次发送前直接从磁盘读取对应的提示词 .txt 文件（英文界面自动优先读取 *_en.txt），无需重启 QGIS 即可生效。"""
        candidates: List[Path] = []
        if not is_chinese_locale():
            en_path = self.prompt_path.with_name(
                f"{self.prompt_path.stem}_en{self.prompt_path.suffix}"
            )
            candidates.append(en_path)
        candidates.append(self.prompt_path)

        for path in candidates:
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8").strip()
                    if text:
                        return text
                except OSError as exc:
                    logging.getLogger(__name__).warning(
                        "Failed to read prompt file %s: %s", path, exc
                    )
        return tr("你是一位专业的 QGIS 中文教学与制图助手，请清晰分步回答用户问题。")

    # ------------------------------------------------------------------
    # Image Attachments
    # ------------------------------------------------------------------
    def _on_pick_image(self) -> None:
        if len(self._attachments) >= 3:
            QMessageBox.information(self, tr("提示"), tr("单条消息最多附带 3 张图片。"))
            return
        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr("选择参考地图或报错截图"),
            "",
            tr("图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)"),
        )
        for path_str in files:
            if len(self._attachments) >= 3:
                break
            img_path = Path(path_str)
            try:
                if img_path.stat().st_size > MAX_IMAGE_FILE_BYTES:
                    QMessageBox.warning(
                        self,
                        tr("提示"),
                        tr("图片文件过大（超过 20 MB），请先压缩或截屏后再上传。"),
                    )
                    continue
            except OSError:
                continue
            img = QImage(path_str)
            if img.isNull():
                continue
            self._add_qimage_attachment(img, img_path.name)

    def _on_image_pasted(self, image: QImage) -> None:
        if len(self._attachments) >= 3:
            QMessageBox.information(self, tr("提示"), tr("单条消息最多附带 3 张图片。"))
            return
        self._paste_counter += 1
        self._add_qimage_attachment(image, tr("粘贴截图_{n}.jpg", n=self._paste_counter))

    def _add_qimage_attachment(self, image: QImage, name: str) -> None:
        data_url = _qimage_to_compressed_data_url(image)
        thumb = QPixmap.fromImage(
            image.scaled(42, 42, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        self._attachments.append(AttachedImage(name=name, data_url=data_url, pixmap=thumb))
        self._refresh_attachment_strip()

    def _remove_attachment(self, index: int) -> None:
        if 0 <= index < len(self._attachments):
            self._attachments.pop(index)
            self._refresh_attachment_strip()

    def _clear_attachments(self) -> None:
        self._attachments.clear()
        self._refresh_attachment_strip()

    def _refresh_attachment_strip(self) -> None:
        while self.attach_layout.count():
            item = self.attach_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not self._attachments:
            self.attach_container.setVisible(False)
            return

        for idx, att in enumerate(self._attachments):
            chip = QFrame()
            chip.setStyleSheet(
                "QFrame { background:#ffffff; border:1px solid #d0d7de; border-radius:4px; }"
            )
            chip_l = QHBoxLayout(chip)
            chip_l.setContentsMargins(4, 2, 4, 2)
            chip_l.setSpacing(4)

            thumb_lbl = QLabel()
            thumb_lbl.setPixmap(att.pixmap)
            chip_l.addWidget(thumb_lbl)

            name_lbl = QLabel(att.name if len(att.name) <= 14 else att.name[:11] + "...")
            name_lbl.setStyleSheet("border:none;font-size:12px;color:#24292f;")
            chip_l.addWidget(name_lbl)

            rm_btn = QPushButton("×")
            rm_btn.setFixedSize(18, 18)
            rm_btn.setStyleSheet(
                "QPushButton { border:none; color:#cf222e; font-weight:bold; }"
                "QPushButton:hover { background:#ffebe9; border-radius:9px; }"
            )
            rm_btn.clicked.connect(lambda _checked=False, i=idx: self._remove_attachment(i))
            chip_l.addWidget(rm_btn)

            self.attach_layout.addWidget(chip)

        self.attach_layout.addStretch(1)
        self.attach_container.setVisible(True)

    # ------------------------------------------------------------------
    # Send / Stop Flow
    # ------------------------------------------------------------------
    def _is_busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()

    def _set_busy(self, busy: bool) -> None:
        self.add_img_btn.setEnabled(not busy)
        self.clear_btn.setEnabled(not busy)
        if busy:
            self.send_btn.setText(tr("停止"))
            self.send_btn.setStyleSheet(
                "QPushButton {"
                "  background-color: #cf222e; color: white; font-weight: bold;"
                "  border: none; border-radius: 5px; padding: 5px 14px;"
                "}"
                "QPushButton:hover { background-color: #a40e26; }"
            )
        else:
            self.send_btn.setText(tr("发送"))
            self.send_btn.setStyleSheet(
                "QPushButton {"
                "  background-color: #1a73e8; color: white; font-weight: bold;"
                "  border: none; border-radius: 5px; padding: 5px 14px;"
                "}"
                "QPushButton:hover { background-color: #1558b0; }"
            )

    def _on_send_or_stop(self) -> None:
        """发送/停止按钮主逻辑：检查配置与发图兼容性 -> 采集工程上下文 -> 启动后台流式对话线程。"""
        if self._is_busy():
            if self._worker is not None:
                self._worker.request_stop()
            return

        user_text = self.input_edit.toPlainText().strip()
        if not user_text and not self._attachments:
            return

        settings = self.get_settings()
        if not settings.is_configured():
            reply = QMessageBox.question(
                self,
                tr("尚未配置 API Key"),
                tr("请先配置大模型 API Key 后再提问。是否现在打开设置？"),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if reply == QMessageBox.Yes:
                self.open_settings_requested.emit()
            return

        # Friendly vision capability guard
        attachments_to_send = list(self._attachments)
        if attachments_to_send and not settings.supports_vision():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(tr("当前模型可能不支持图片"))
            box.setText(
                tr(
                    "你当前配置的模型是 <b>{model}</b>，它通常是纯文本模型。\n"
                    "如果直接发送图片，API 可能会报错。",
                    model=html.escape(settings.model),
                )
            )
            box.setInformativeText(tr("请选择处理方式："))
            btn_switch = box.addButton(tr("打开设置切换视觉模型"), QMessageBox.ActionRole)
            btn_strip = box.addButton(tr("移除图片仅发文字"), QMessageBox.AcceptRole)
            btn_force = box.addButton(tr("仍然尝试发送"), QMessageBox.DestructiveRole)
            box.addButton(tr("取消"), QMessageBox.RejectRole)
            _exec_dialog(box)

            clicked = box.clickedButton()
            if clicked == btn_switch:
                self.open_settings_requested.emit()
                return
            elif clicked == btn_strip:
                attachments_to_send = []
                self._clear_attachments()
                if not user_text:
                    return
            elif clicked == btn_force:
                pass
            else:
                return

        if not user_text and attachments_to_send:
            user_text = tr("请帮我分析这张图片，并结合 QGIS 给出具体操作指导。")

        # 1. Collect read-only QGIS project context on UI thread (fast & thread-safe)
        qgis_context = ""
        if self.is_context_enabled():
            qgis_context = collect_qgis_context(self.iface)

        # 2. Snapshot recent text history before appending current turn
        history_messages: List[Dict[str, str]] = []
        for idx, entry in enumerate(self._entries):
            if entry.role in ("user", "assistant") and entry.text.strip():
                history_messages.append({"role": entry.role, "content": entry.text})

        system_prompt = self._load_system_prompt()

        # 3. Append user message & placeholder assistant entry to transcript
        self._entries.append(
            ChatEntry(
                role="user",
                text=user_text,
                image_names=[a.name for a in attachments_to_send],
            )
        )
        self._streaming_entry = ChatEntry(
            role="assistant",
            text="",
            status_text=tr("正在分析问题并连接模型..."),
        )
        self._entries.append(self._streaming_entry)

        self.input_edit.clear()
        self._clear_attachments()
        self._render_transcript(scroll_bottom=True)

        # 4. Launch async worker (runs optional LLM query rewrite + KB search + streaming answer)
        self._set_busy(True)
        self._worker = LLMStreamWorker(
            settings=settings,
            system_prompt=system_prompt,
            user_text=user_text,
            image_data_urls=[a.data_url for a in attachments_to_send],
            history_messages=history_messages,
            qgis_context=qgis_context,
            searcher=self.searcher,
            mode=self.mode,
            parent=self,
        )
        self._worker.status_changed.connect(self._on_status_changed)
        self._worker.kb_ready.connect(self._on_kb_ready)
        self._worker.stream_reset.connect(self._on_stream_reset)
        self._worker.chunk_received.connect(self._on_chunk_received)
        self._worker.reasoning_received.connect(self._on_reasoning_received)
        self._worker.finished_ok.connect(self._on_stream_finished)
        self._worker.error_occurred.connect(self._on_stream_error)
        self._worker.finished.connect(self._on_worker_thread_done)
        self._worker.start()

    def _schedule_render(self) -> None:
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_stream_reset(self) -> None:
        """路线 B 第 1 轮异常降级回路线 A 前清空已吐出的残缺文本，防止气泡内容重复污染。"""
        if self._streaming_entry is None:
            return
        self._streaming_entry.text = ""
        self._streaming_entry.reasoning = ""
        self._streaming_entry.reasoning_expanded = True
        self._streaming_entry.reasoning_user_toggled = False
        self._streaming_entry._cached_html = ""
        self._streaming_entry._cached_sig = ()
        self._render_transcript(scroll_bottom=True)

    def _on_status_changed(self, status_text: str) -> None:
        if self._streaming_entry is None:
            return
        self._streaming_entry.status_text = status_text
        self._render_transcript(scroll_bottom=True)

    def _on_kb_ready(self, kb_chunks: List[KBChunk], rewritten_query: str) -> None:
        if self._streaming_entry is None:
            return
        self._streaming_entry.kb_chunks = kb_chunks
        self._streaming_entry.rewritten_query = rewritten_query
        self._render_transcript(scroll_bottom=True)

    def _on_chunk_received(self, token: str) -> None:
        if self._streaming_entry is None:
            return
        # 正文开始输出时，若用户未手动干预，自动把长思考过程收起，保持画面清爽
        if (
            not self._streaming_entry.text
            and token.strip()
            and self._streaming_entry.reasoning.strip()
            and not self._streaming_entry.reasoning_user_toggled
        ):
            self._streaming_entry.reasoning_expanded = False
        self._streaming_entry.text += token
        self._schedule_render()

    def _on_reasoning_received(self, token: str) -> None:
        if self._streaming_entry is None:
            return
        self._streaming_entry.reasoning += token
        self._schedule_render()

    def _on_worker_thread_done(self) -> None:
        worker = self.sender()
        if worker is self._worker:
            self._worker = None
        if worker is not None:
            worker.deleteLater()

    def _on_stream_finished(self, full_text: str) -> None:
        self._render_timer.stop()
        if self._streaming_entry is not None:
            self._streaming_entry.status_text = ""
            if full_text and not self._streaming_entry.text:
                self._streaming_entry.text = full_text
            elif not self._streaming_entry.text.strip():
                self._streaming_entry.text = tr("（已停止生成或模型返回空内容）")
            if (
                self._streaming_entry.reasoning.strip()
                and not self._streaming_entry.reasoning_user_toggled
            ):
                self._streaming_entry.reasoning_expanded = False
        self._streaming_entry = None
        self._set_busy(False)
        self._render_transcript(scroll_bottom=True)

    def _on_stream_error(self, err_msg: str) -> None:
        self._render_timer.stop()
        if self._streaming_entry is not None:
            self._streaming_entry.status_text = ""
            if self._streaming_entry.text.strip():
                self._streaming_entry.text += tr("\n\n> ⚠️ **中断错误**：{err_msg}", err_msg=err_msg)
            else:
                self._streaming_entry.role = "system_notice"
                self._streaming_entry.text = f"⚠️ {err_msg}"
        self._streaming_entry = None
        self._set_busy(False)
        self._render_transcript(scroll_bottom=True)

    def _on_clear_chat(self) -> None:
        if self._is_busy():
            return
        self._entries.clear()
        self._clear_attachments()
        self._render_transcript()

    def stop_worker(self) -> None:
        """卸载插件时安全停止后台线程；若仍在阻塞网络 I/O，则剥离父对象交由 finished 自清理，避免 Qt 崩溃。"""
        self._render_timer.stop()
        worker = self._worker
        if worker is None:
            return
        self._worker = None
        if worker.isRunning():
            worker.request_stop()
            if worker.wait(1000):
                worker.deleteLater()
                return
            # 仍在阻塞等待网络返回：断开指向即将销毁界面的信号，剥离父对象，结束后自动回收
            for sig in (
                worker.status_changed,
                worker.kb_ready,
                worker.stream_reset,
                worker.chunk_received,
                worker.reasoning_received,
                worker.finished_ok,
                worker.error_occurred,
                worker.finished,
            ):
                try:
                    sig.disconnect()
                except (TypeError, RuntimeError):
                    continue
            worker.setParent(None)
            _ORPHAN_WORKERS.add(worker)

            def _cleanup_orphan(w=worker) -> None:
                _ORPHAN_WORKERS.discard(w)
                w.deleteLater()

            worker.finished.connect(_cleanup_orphan)
            if not worker.isRunning():
                _cleanup_orphan()
        else:
            worker.deleteLater()

    def _on_anchor_clicked(self, url: QUrl) -> None:
        """拦截聊天区链接点击：内部 qgistutor://toggle-reasoning/<idx> 用于展开/收起思考过程，其余外链交给系统浏览器。"""
        if url.scheme() == "qgistutor" and url.host() == "toggle-reasoning":
            raw_idx = url.path().lstrip("/")
            try:
                idx = int(raw_idx)
            except ValueError:
                return
            if 0 <= idx < len(self._entries):
                entry = self._entries[idx]
                entry.reasoning_expanded = not entry.reasoning_expanded
                entry.reasoning_user_toggled = True
                self._render_transcript(scroll_bottom=False, preserve_scroll=True)
            return
        if url.scheme() in ("http", "https", "mailto"):
            QDesktopServices.openUrl(url)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _render_transcript(
        self, scroll_bottom: bool = False, preserve_scroll: bool = False
    ) -> None:
        """把当前标签页的全部消息列表拼成 HTML 刷新到聊天窗口，并保持自动滚到最底部。"""
        sb = self.transcript.verticalScrollBar()
        prev_scroll = sb.value()
        was_at_bottom = prev_scroll >= sb.maximum() - 24

        blocks: List[str] = [
            "<html><body style='margin:0;padding:2px;color:#24292f;'>"
        ]

        # Welcome card when empty
        if not self._entries:
            blocks.append(
                "<div style='background:#f0f6ff;border:1px solid #cce0ff;"
                "border-radius:8px;padding:10px 12px;margin:4px 0;line-height:1.6;'>"
                f"<div style='font-weight:bold;color:#1a73e8;margin-bottom:4px;'>{html.escape(self.title)}</div>"
                f"<div style='color:#334155;'>{markdown_to_html(self.welcome_text)}</div>"
                "</div>"
            )

        zh = is_chinese_locale()
        for idx, entry in enumerate(self._entries):
            is_live = entry is self._streaming_entry
            if not is_live:
                sig = (
                    idx,
                    entry.role,
                    entry.text,
                    entry.reasoning,
                    entry.reasoning_expanded,
                    entry.rewritten_query,
                    len(entry.kb_chunks),
                    zh,
                )
                if entry._cached_html and entry._cached_sig == sig:
                    blocks.append(entry._cached_html)
                    continue

            block_html = self._render_single_entry(idx, entry, zh)
            if not is_live:
                entry._cached_html = block_html
                entry._cached_sig = (
                    idx,
                    entry.role,
                    entry.text,
                    entry.reasoning,
                    entry.reasoning_expanded,
                    entry.rewritten_query,
                    len(entry.kb_chunks),
                    zh,
                )
            blocks.append(block_html)

        blocks.append("</body></html>")
        self.transcript.setHtml("".join(blocks))

        if preserve_scroll:
            sb.setValue(min(prev_scroll, sb.maximum()))
        elif scroll_bottom or was_at_bottom:
            sb.setValue(sb.maximum())

    def _render_single_entry(self, idx: int, entry: ChatEntry, zh: bool) -> str:
        """Render a single ChatEntry into an HTML bubble fragment."""
        if entry.role == "user":
            img_note = ""
            if entry.image_names:
                sep = "、" if zh else ", "
                names = sep.join(html.escape(n) for n in entry.image_names)
                img_note = (
                    "<div style='font-size:12px;color:#0969da;margin-bottom:4px;'>"
                    f"{tr('🖼️ 已附带图片：{names}', names=names)}</div>"
                )
            escaped = html.escape(entry.text).replace("\n", "<br/>")
            return (
                "<div style='background:#e8f0fe;border:1px solid #d2e3fc;"
                "border-radius:8px;padding:8px 10px;margin:8px 0 6px 18px;'>"
                f"<div style='font-size:12px;font-weight:bold;color:#174ea6;margin-bottom:3px;'>{html.escape(tr('你'))}</div>"
                f"{img_note}"
                f"<div style='line-height:1.5;'>{escaped}</div>"
                "</div>"
            )
        if entry.role == "system_notice":
            escaped = html.escape(entry.text).replace("\n", "<br/>")
            return (
                "<div style='background:#ffebe9;border:1px solid #ff8182;"
                "border-radius:6px;padding:8px 10px;margin:6px 0;color:#82071e;'>"
                f"{escaped}</div>"
            )

        # Assistant bubble
        kb_html = ""
        if entry.kb_chunks or entry.rewritten_query:
            meta_lines = []
            if entry.rewritten_query:
                if entry.rewritten_query == tr("模型判断无需检索知识库"):
                    meta_lines.append(
                        tr("🔍 检索决策：{decision}", decision=html.escape(entry.rewritten_query))
                    )
                elif entry.rewritten_query.startswith(tr("自主检索：")):
                    meta_lines.append(f"🔍 {html.escape(entry.rewritten_query)}")
                else:
                    meta_lines.append(
                        tr("🔍 检索词：{query}", query=html.escape(entry.rewritten_query))
                    )
            if entry.kb_chunks:
                ref_items = []
                for c in entry.kb_chunks[:5]:
                    ref_items.append(f"[{c.source_label}] {html.escape(c.section_path)}")
                more = (
                    tr(" 等 {count} 条", count=len(entry.kb_chunks))
                    if len(entry.kb_chunks) > 5
                    else ""
                )
                ref_sep = " ｜ " if zh else " | "
                meta_lines.append(
                    tr("📚 参考知识库：{refs}{more}", refs=ref_sep.join(ref_items), more=more)
                )
            kb_html = (
                "<div style='font-size:12px;color:#57606a;background:#f6f8fa;"
                "border-radius:4px;padding:4px 6px;margin-bottom:6px;line-height:1.45;'>"
                + "<br/>".join(meta_lines)
                + "</div>"
            )

        reasoning_html = ""
        reasoning_clean = entry.reasoning.strip()
        if reasoning_clean:
            char_cnt = len(reasoning_clean)
            if entry.reasoning_expanded:
                r_preview = html.escape(reasoning_clean).replace("\n", "<br/>")
                reasoning_html = (
                    "<div style='font-size:12px;color:#57606a;background:#f8f9fb;"
                    "border:1px solid #e1e4e8;border-left:3px solid #8b949e;"
                    "border-radius:4px;padding:5px 8px;margin-bottom:6px;'>"
                    f"<a href='qgistutor://toggle-reasoning/{idx}' "
                    "style='color:#4a5568;font-weight:bold;text-decoration:none;'>"
                    f"{tr('▾ 思考过程（共 {count} 字 — 点击收起）', count=char_cnt)}</a>"
                    f"<div style='margin-top:4px;color:#6e7781;line-height:1.45;'>{r_preview}</div>"
                    "</div>"
                )
            else:
                reasoning_html = (
                    "<div style='font-size:12px;background:#f6f8fa;"
                    "border:1px solid #e1e4e8;border-radius:4px;"
                    "padding:4px 8px;margin-bottom:6px;'>"
                    f"<a href='qgistutor://toggle-reasoning/{idx}' "
                    "style='color:#57606a;text-decoration:none;'>"
                    f"{tr('▸ 思考过程（已收起，共 {count} 字 — 点击展开）', count=char_cnt)}</a>"
                    "</div>"
                )

        if entry.text.strip():
            body_html = markdown_to_html(entry.text)
        else:
            stage = html.escape(entry.status_text or tr("正在思考与检索知识库..."))
            body_html = (
                "<div style='color:#57606a;line-height:1.55;'>"
                f"⏳ {stage}<br/>"
                "<span style='font-size:12px;color:#8b949e;'>"
                f"{html.escape(tr('面对复杂任务时可能等待时间较长，请耐心等待'))}</span>"
                "</div>"
            )

        return (
            "<div style='background:#ffffff;border:1px solid #e1e4e8;"
            "border-radius:8px;padding:8px 10px;margin:6px 12px 10px 0;'>"
            "<div style='font-size:12px;font-weight:bold;color:#1a7f37;margin-bottom:4px;'>"
            f"{html.escape(tr('QGIS AI 助教'))}</div>"
            f"{kb_html}{reasoning_html}"
            f"<div>{body_html}</div>"
            "</div>"
        )
