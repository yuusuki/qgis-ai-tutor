# -*- coding: utf-8 -*-
"""QGIS AI Tutor plugin entrypoint."""


def classFactory(iface):
    """Load QgisAiTutorPlugin class from plugin.py."""
    from .plugin import QgisAiTutorPlugin

    return QgisAiTutorPlugin(iface)
