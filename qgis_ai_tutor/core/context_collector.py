# -*- coding: utf-8 -*-
"""Read-only QGIS project context collector.

Inspects current QGIS version, locale, project CRS, active layer, and loaded layers
(geometry type, CRS, fields, feature count, raster bands) without modifying any state.
"""

from typing import List, Optional

try:
    from qgis.core import (
        Qgis,
        QgsMapLayerType,
        QgsProject,
        QgsRasterLayer,
        QgsVectorLayer,
        QgsWkbTypes,
    )
    from qgis.PyQt.QtCore import QSettings

    HAS_QGIS = True
except ImportError:
    HAS_QGIS = False


def _format_crs(crs) -> str:
    if crs is None or not crs.isValid():
        return "未定义/无效 CRS"
    authid = crs.authid()
    desc = crs.description()
    is_geo = "地理坐标系(度)" if crs.isGeographic() else "投影坐标系(米/平面)"
    if authid and desc:
        return f"{authid} ({desc}, {is_geo})"
    return authid or desc or "未知 CRS"


def collect_qgis_context(
    iface=None,
    max_layers: int = 20,
    max_fields_per_layer: int = 18,
) -> str:
    """Return a concise, read-only summary of the active QGIS session and project."""
    if not HAS_QGIS:
        return "（当前未运行在 QGIS 环境中，无法读取工程上下文）"

    lines: List[str] = ["【当前 QGIS 工程实时上下文（只读）】"]

    # 1. Software version & UI language
    try:
        version_str = Qgis.QGIS_VERSION
    except Exception:
        version_str = "未知版本"
    try:
        locale = QSettings().value("locale/userLocale", "zh_Hans")
    except Exception:
        locale = "zh_Hans"
    lines.append(f"- QGIS 版本: {version_str} | 界面语言: {locale}")

    # 2. Project metadata
    project = QgsProject.instance()
    if project is None:
        lines.append("- 当前无打开工程")
        return "\n".join(lines)

    proj_title = project.title() or project.baseName() or "未命名工程"
    proj_crs = _format_crs(project.crs())
    lines.append(f"- 工程名称: {proj_title}")
    lines.append(f"- 工程坐标系 (CRS): {proj_crs}")

    # 3. Active layer
    active_layer = None
    if iface is not None:
        try:
            active_layer = iface.activeLayer()
        except Exception:
            active_layer = None

    if active_layer is not None:
        lines.append(f"- 当前选中图层: 「{active_layer.name()}」")
    else:
        lines.append("- 当前选中图层: 无")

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
    lines.append(f"- 已加载图层总数: {total_layers}")

    if total_layers == 0:
        lines.append("  （当前工程尚未加载任何图层）")
        return "\n".join(lines)

    for idx, (layer, is_visible) in enumerate(layers[:max_layers], start=1):
        vis_tag = "可见" if is_visible else "隐藏"
        active_tag = " ★当前选中" if (active_layer is not None and layer.id() == active_layer.id()) else ""
        crs_str = _format_crs(layer.crs())

        if isinstance(layer, QgsVectorLayer):
            geom_str = QgsWkbTypes.displayString(layer.wkbType()) or "矢量"
            feat_count = layer.featureCount()
            sel_count = layer.selectedFeatureCount()
            provider = layer.providerType()
            fields = layer.fields()
            field_items = [f"{f.name()}({f.typeName()})" for f in list(fields)[:max_fields_per_layer]]
            field_str = ", ".join(field_items) if field_items else "无字段"
            if len(fields) > max_fields_per_layer:
                field_str += f" ...等共 {len(fields)} 个字段"
            sel_info = f", 已选中 {sel_count} 个要素" if sel_count > 0 else ""
            lines.append(
                f"  {idx}. [矢量/{geom_str}] 「{layer.name()}」({vis_tag}{active_tag})\n"
                f"     - CRS: {crs_str} | 格式: {provider} | 要素数: {feat_count}{sel_info}\n"
                f"     - 字段: {field_str}"
            )
        elif isinstance(layer, QgsRasterLayer):
            provider = layer.providerType()
            band_count = layer.bandCount()
            px_x = layer.rasterUnitsPerPixelX()
            px_y = layer.rasterUnitsPerPixelY()
            res_str = f"{px_x:.4g} x {px_y:.4g}" if px_x and px_y else "动态/瓦片"
            lines.append(
                f"  {idx}. [栅格] 「{layer.name()}」({vis_tag}{active_tag})\n"
                f"     - CRS: {crs_str} | 来源: {provider} | 波段数: {band_count} | 像元大小: {res_str}"
            )
        else:
            layer_type = getattr(layer, "type", lambda: None)()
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

    if total_layers > max_layers:
        lines.append(f"  ...其余 {total_layers - max_layers} 个图层已省略")

    return "\n".join(lines)
