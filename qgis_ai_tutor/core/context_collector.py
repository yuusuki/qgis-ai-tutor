# -*- coding: utf-8 -*-
"""QGIS 工程上下文只读采集器。

在用户提问时，自动读取当前 QGIS 版本、工程坐标系、选中图层和所有已加载图层的名称/类型/字段，
整理成一段简洁文本附带给大模型，让它能结合学生手头的真实数据给出操作步骤（纯只读，不修改工程）。
"""

from typing import List, Optional  # Python 标准库：类型标注

from .i18n import get_qgis_locale, is_chinese_locale  # 读取 QGIS 界面语言并判断是否使用中文输出

try:
    # qgis.core 是 QGIS 暴露给 Python 的核心接口，用来读取工程、图层、坐标系和几何类型信息
    from qgis.core import (
        Qgis,            # 获取当前 QGIS 软件版本号
        QgsMapLayerType, # 区分图层大类（矢量、栅格、点云、网格等）
        QgsProject,      # 代表当前打开的 QGIS 工程文件
        QgsRasterLayer,  # 栅格图层类型（如 DEM、遥感影像）
        QgsVectorLayer,  # 矢量图层类型（如点、线、面 shp/gpkg）
        QgsWkbTypes,     # 把底层几何枚举转成可读文字（如 Point / MultiPolygon）
    )
    from qgis.PyQt.QtCore import QSettings  # 用来读取当前 QGIS 的界面语言设置

    HAS_QGIS = True
except ImportError:
    HAS_QGIS = False


def _format_crs(crs, zh: bool = True) -> str:
    """把 QGIS 坐标系对象整理成易读文本，例如 'EPSG:4326 (WGS 84, 地理坐标系(度))'。"""
    if crs is None or not crs.isValid():
        return "未定义/无效 CRS" if zh else "Undefined/Invalid CRS"
    authid = crs.authid()
    desc = crs.description()
    if zh:
        is_geo = "地理坐标系(度)" if crs.isGeographic() else "投影坐标系(米/平面)"
        unknown = "未知 CRS"
    else:
        is_geo = "Geographic CRS (degrees)" if crs.isGeographic() else "Projected CRS (meters/planar)"
        unknown = "Unknown CRS"
    if authid and desc:
        return f"{authid} ({desc}, {is_geo})"
    return authid or desc or unknown


def collect_qgis_context(
    iface=None,
    max_layers: int = 20,
    max_fields_per_layer: int = 18,
) -> str:
    """采集当前 QGIS 工程的只读摘要文本；图层或字段过多时自动截断，防止浪费大模型 Token。"""
    zh = is_chinese_locale()
    if not HAS_QGIS:
        return (
            "（当前未运行在 QGIS 环境中，无法读取工程上下文）"
            if zh
            else "(Not running inside QGIS; unable to read project context)"
        )

    lines: List[str] = [
        "【当前 QGIS 工程实时上下文（只读）】"
        if zh
        else "[Current QGIS Project Context (Read-Only)]"
    ]

    # 1. Software version & UI language
    try:
        version_str = Qgis.QGIS_VERSION
    except Exception:
        version_str = "未知版本" if zh else "Unknown version"
    locale = get_qgis_locale()
    if zh:
        lines.append(f"- QGIS 版本: {version_str} | 界面语言: {locale}")
    else:
        lines.append(f"- QGIS Version: {version_str} | UI Language: {locale}")

    # 2. Project metadata
    project = QgsProject.instance()
    if project is None:
        lines.append("- 当前无打开工程" if zh else "- No open project")
        return "\n".join(lines)

    proj_title = project.title() or project.baseName() or ("未命名工程" if zh else "Untitled Project")
    proj_crs = _format_crs(project.crs(), zh=zh)
    if zh:
        lines.append(f"- 工程名称: {proj_title}")
        lines.append(f"- 工程坐标系 (CRS): {proj_crs}")
    else:
        lines.append(f"- Project Name: {proj_title}")
        lines.append(f"- Project CRS: {proj_crs}")

    # 3. Active layer
    active_layer = None
    if iface is not None:
        try:
            active_layer = iface.activeLayer()
        except Exception:
            active_layer = None

    if active_layer is not None:
        lines.append(
            f"- 当前选中图层: 「{active_layer.name()}」"
            if zh
            else f'- Active Layer: "{active_layer.name()}"'
        )
    else:
        lines.append("- 当前选中图层: 无" if zh else "- Active Layer: None")

    # 4. Loaded layers (in layer-tree order when possible)
    layers = []
    try:
        root = project.layerTreeRoot()
        if root is not None:
            for tree_layer in root.findLayers():
                lyr = tree_layer.layer()
                if lyr is not None:
                    layers.append((lyr, tree_layer.isVisible()))
    except Exception:
        layers = [(lyr, True) for lyr in project.mapLayers().values()]

    total_layers = len(layers)
    lines.append(
        f"- 已加载图层总数: {total_layers}"
        if zh
        else f"- Total Loaded Layers: {total_layers}"
    )

    if total_layers == 0:
        lines.append(
            "  （当前工程尚未加载任何图层）"
            if zh
            else "  (No layers loaded in the current project)"
        )
        return "\n".join(lines)

    for idx, (layer, is_visible) in enumerate(layers[:max_layers], start=1):
        if zh:
            vis_tag = "可见" if is_visible else "隐藏"
            active_tag = " ★当前选中" if (active_layer is not None and layer.id() == active_layer.id()) else ""
        else:
            vis_tag = "Visible" if is_visible else "Hidden"
            active_tag = " ★Active" if (active_layer is not None and layer.id() == active_layer.id()) else ""
        crs_str = _format_crs(layer.crs(), zh=zh)

        if isinstance(layer, QgsVectorLayer):
            geom_str = QgsWkbTypes.displayString(layer.wkbType()) or ("矢量" if zh else "Vector")
            feat_count = layer.featureCount()
            sel_count = layer.selectedFeatureCount()
            provider = layer.providerType()
            fields = layer.fields()
            field_items = [f"{f.name()}({f.typeName()})" for f in list(fields)[:max_fields_per_layer]]
            if zh:
                field_str = ", ".join(field_items) if field_items else "无字段"
                if len(fields) > max_fields_per_layer:
                    field_str += f" ...等共 {len(fields)} 个字段"
                sel_info = f", 已选中 {sel_count} 个要素" if sel_count > 0 else ""
                lines.append(
                    f"  {idx}. [矢量/{geom_str}] 「{layer.name()}」({vis_tag}{active_tag})\n"
                    f"     - CRS: {crs_str} | 格式: {provider} | 要素数: {feat_count}{sel_info}\n"
                    f"     - 字段: {field_str}"
                )
            else:
                field_str = ", ".join(field_items) if field_items else "No fields"
                if len(fields) > max_fields_per_layer:
                    field_str += f" ... ({len(fields)} fields total)"
                sel_info = f", {sel_count} selected" if sel_count > 0 else ""
                lines.append(
                    f'  {idx}. [Vector/{geom_str}] "{layer.name()}" ({vis_tag}{active_tag})\n'
                    f"     - CRS: {crs_str} | Provider: {provider} | Features: {feat_count}{sel_info}\n"
                    f"     - Fields: {field_str}"
                )
        elif isinstance(layer, QgsRasterLayer):
            provider = layer.providerType()
            band_count = layer.bandCount()
            px_x = layer.rasterUnitsPerPixelX()
            px_y = layer.rasterUnitsPerPixelY()
            if zh:
                res_str = f"{px_x:.4g} x {px_y:.4g}" if px_x and px_y else "动态/瓦片"
                lines.append(
                    f"  {idx}. [栅格] 「{layer.name()}」({vis_tag}{active_tag})\n"
                    f"     - CRS: {crs_str} | 来源: {provider} | 波段数: {band_count} | 像元大小: {res_str}"
                )
            else:
                res_str = f"{px_x:.4g} x {px_y:.4g}" if px_x and px_y else "Dynamic/Tile"
                lines.append(
                    f'  {idx}. [Raster] "{layer.name()}" ({vis_tag}{active_tag})\n'
                    f"     - CRS: {crs_str} | Provider: {provider} | Bands: {band_count} | Pixel Size: {res_str}"
                )
        else:
            layer_type = getattr(layer, "type", lambda: None)()
            if zh:
                type_name = "其他图层"
                if layer_type == QgsMapLayerType.MeshLayer:
                    type_name = "网格"
                elif layer_type == QgsMapLayerType.VectorTileLayer:
                    type_name = "矢量瓦片"
                elif layer_type == QgsMapLayerType.PointCloudLayer:
                    type_name = "点云"
                lines.append(
                    f"  {idx}. [{type_name}] 「{layer.name()}」({vis_tag}{active_tag}) | CRS: {crs_str}"
                )
            else:
                type_name = "Other Layer"
                if layer_type == QgsMapLayerType.MeshLayer:
                    type_name = "Mesh"
                elif layer_type == QgsMapLayerType.VectorTileLayer:
                    type_name = "Vector Tile"
                elif layer_type == QgsMapLayerType.PointCloudLayer:
                    type_name = "Point Cloud"
                lines.append(
                    f'  {idx}. [{type_name}] "{layer.name()}" ({vis_tag}{active_tag}) | CRS: {crs_str}'
                )

    if total_layers > max_layers:
        lines.append(
            f"  ...其余 {total_layers - max_layers} 个图层已省略"
            if zh
            else f"  ...({total_layers - max_layers} more layer(s) omitted)"
        )

    return "\n".join(lines)
