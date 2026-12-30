# -*- coding: utf-8 -*-
"""插件主控类：负责把插件注册到 QGIS 的工具栏和菜单栏，并控制右侧聊天面板的显示与关闭。"""

from pathlib import Path  # Python 标准库：面向对象的路径处理工具（比拼字符串更安全、跨系统）

# qgis.PyQt 是 QGIS 内置的桌面图形界面（GUI）库，用来画按钮、图标、弹窗和停靠侧边栏
from qgis.PyQt.QtCore import Qt       # Qt 核心常量（这里用来指定侧边栏停靠在窗口右侧）
from qgis.PyQt.QtGui import QIcon     # 用来加载插件图标图片（icon.png）
from qgis.PyQt.QtWidgets import QAction  # 代表工具栏/菜单栏里的一个可点击按钮动作

from .core.i18n import tr                        # 本插件的中英文自动国际化翻译函数
from .ui.dock_widget import QgisAiTutorDockWidget  # 本插件自己写的右侧聊天面板界面


class QgisAiTutorPlugin:
    """QGIS Plugin Implementation for QGIS AI 教学助手."""

    def __init__(self, iface) -> None:
        self.iface = iface
        self.plugin_dir = Path(__file__).resolve().parent
        self.menu_name = tr("&QGIS AI 教学助手")
        self.action = None
        self.dock_widget = None

    def initGui(self) -> None:
        """QGIS 启用插件时自动调用：创建工具栏按钮和菜单栏入口。"""
        icon_path = self.plugin_dir / "icon.png"
        icon = QIcon(str(icon_path)) if icon_path.is_file() else QIcon()

        # 创建一个带勾选状态的按钮，点击时触发 toggle_dock 打开/隐藏侧边栏
        self.action = QAction(icon, tr("QGIS AI 教学助手"), self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setStatusTip(tr("打开或关闭 QGIS AI 教学助手侧边栏"))
        self.action.triggered.connect(self.toggle_dock)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.menu_name, self.action)

    def unload(self) -> None:
        """QGIS 关闭或卸载插件时自动调用：停止后台线程并清理界面按钮，防止内存泄漏。"""
        if self.dock_widget is not None:
            self.dock_widget.cleanup()
            self.iface.removeDockWidget(self.dock_widget)
            self.dock_widget.deleteLater()
            self.dock_widget = None

        if self.action is not None:
            self.iface.removePluginMenu(self.menu_name, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

    def toggle_dock(self, checked: bool = True) -> None:
        """显示或隐藏右侧的 AI 助手面板（首次点击时才真正创建面板，加快 QGIS 启动速度）。"""
        if self.dock_widget is None:
            self.dock_widget = QgisAiTutorDockWidget(
                self.iface, parent=self.iface.mainWindow()
            )
            self.dock_widget.visibilityChanged.connect(self._on_dock_visibility_changed)
            self.iface.addDockWidget(Qt.RightDockWidgetArea, self.dock_widget)
            self.dock_widget.show()
            self.dock_widget.raise_()
            return

        if checked:
            self.dock_widget.show()
            self.dock_widget.raise_()
        else:
            self.dock_widget.hide()

    def _on_dock_visibility_changed(self, visible: bool) -> None:
        """当用户点面板右上角叉号关闭侧边栏时，同步取消工具栏按钮的按下高亮状态。"""
        if self.action is not None:
            self.action.blockSignals(True)
            self.action.setChecked(visible)
            self.action.blockSignals(False)
