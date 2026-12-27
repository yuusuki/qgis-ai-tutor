# -*- coding: utf-8 -*-
"""插件总入口文件。

QGIS 在启动并启用本插件时，会固定调用这里的 classFactory(iface) 函数，
把 QGIS 主界面的控制对象 iface 传进来，用来创建插件主实例。
"""


def classFactory(iface):
    """QGIS 规定的插件加载入口：导入并返回主插件类 QgisAiTutorPlugin 的实例。"""
    from .plugin import QgisAiTutorPlugin

    return QgisAiTutorPlugin(iface)
