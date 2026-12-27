# -*- coding: utf-8 -*-
"""Main QGIS plugin class managing toolbar action, menu entry, and dock lifecycle."""

from pathlib import Path

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .ui.dock_widget import QgisAiTutorDockWidget


class QgisAiTutorPlugin:
    """QGIS Plugin Implementation for QGIS AI 教学助手."""

    def __init__(self, iface) -> None:
        self.iface = iface
        self.plugin_dir = Path(__file__).resolve().parent
        self.menu_name = "&QGIS AI 教学助手"
        self.action = None
        self.dock_widget = None

    def initGui(self) -> None:
        """Create menu entries and toolbar icons inside the QGIS GUI."""
        icon_path = self.plugin_dir / "icon.png"
        icon = QIcon(str(icon_path)) if icon_path.is_file() else QIcon()

        self.action = QAction(icon, "QGIS AI 教学助手", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setStatusTip("打开或关闭 QGIS AI 教学助手侧边栏")
        self.action.triggered.connect(self.toggle_dock)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu(self.menu_name, self.action)

    def unload(self) -> None:
        """Remove plugin menu item, toolbar icon, and dock widget."""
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
        """Show or hide the AI Tutor dock panel."""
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
        if self.action is not None:
            self.action.blockSignals(True)
            self.action.setChecked(visible)
            self.action.blockSignals(False)
