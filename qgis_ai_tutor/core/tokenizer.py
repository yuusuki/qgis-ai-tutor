# -*- coding: utf-8 -*-
"""Lightweight pure-Python Chinese/English tokenizer and GIS synonym expander.

Zero external dependencies so it runs out-of-the-box inside QGIS Python.
Shared by offline KB builder (tools/build_kb.py) and runtime search (kb_search.py).
"""

import re
from typing import List, Set

# Common Chinese/English stop-words to drop from search queries (keep in index)
STOP_WORDS: Set[str] = {
    "如何", "怎么", "怎样", "请问", "一下", "我想", "我要", "帮我", "能否", "可以",
    "什么", "哪里", "在哪", "为什么", "为啥", "怎么弄", "怎么做", "怎么用", "怎么办",
    "我的", "你的", "这个", "那个", "这些", "那些", "一个", "一些", "进行", "使用",
    "需要", "想要", "知道", "告诉", "没有", "不是", "还是", "或者", "以及", "并且",
    "应该", "如果", "但是", "因为", "所以", "非常", "比较", "详细", "步骤", "教程",
    "操作", "方法", "问题", "区别", "已有", "以内", "小于", "大于", "范围内", "比如",
    "qgis", "gis", "the", "and", "for", "with", "how", "what", "where", "from",
}

# Conversational Chinese scaffolding patterns used to split queries into clean phrases
# BEFORE n-gram extraction, preventing garbage cross-boundary tokens like "我想把", "表里的".
_RE_QUERY_SPLIT = re.compile(
    r"(?:我想把|我想|我要|请问|帮我|怎么把|怎么对|怎么给|怎么做|怎么用|怎么办|怎么|怎样|"
    r"如何把|如何对|如何用|如何做|如何在|如何|有什么区别|有哪些|里有多少个|有多少个|"
    r"并自己|并且把|并且|并在|里的|中的|上的|内的|的|把|将|给|对|在|里|中|上|和|与|及|或|"
    r"一张|一个|两个|每个|所有|没有|相关|信息|进行|使用|生成|制作|做出|找出|范围|区域|整体|高清)"
)

# Strict equivalence-only GIS synonyms (avoid broad cross-concept associations)
GIS_SYNONYMS = {
    "合并面": ["融合", "dissolve"],
    "融合": ["dissolve", "合并"],
    "裁切": ["裁剪", "clip"],
    "裁剪": ["clip", "按掩膜", "裁剪栅格"],
    "掩膜": ["按掩膜", "裁剪", "mask"],
    "缓冲区": ["buffer", "缓冲"],
    "坐标系": ["坐标参照系", "crs", "投影", "重投影"],
    "坐标参考系统": ["坐标参照系", "crs"],
    "投影": ["坐标参照系", "crs", "重投影", "reproject"],
    "重投影": ["reproject", "坐标参照系", "动态投影"],
    "出图": ["打印布局", "导出地图", "print layout"],
    "排版": ["打印布局", "地图排版", "layout"],
    "图例": ["图例项", "legend"],
    "比例尺": ["scale bar", "打印布局"],
    "指北针": ["north arrow", "打印布局"],
    "配色": ["符号化", "色带", "样式"],
    "渲染": ["符号化", "渲染器", "symbology"],
    "分级设色": ["分级渲染", "渐变", "符号化", "graduated"],
    "分类设色": ["分类渲染", "符号化", "categorized"],
    "标注": ["标签", "label"],
    "注记": ["标注", "标签", "annotation"],
    "属性表": ["attribute"],
    "字段计算": ["字段计算器", "表达式", "field calculator"],
    "面积": ["$area", "椭球测量", "字段计算器"],
    "长度": ["$length", "几何属性"],
    "属性连接": ["连接属性", "跨图层连接", "joins", "join"],
    "表连接": ["连接属性", "跨图层连接", "joins", "join"],
    "连接表": ["连接属性", "跨图层连接", "joins", "join"],
    "空间连接": ["按位置连接", "跨图层连接"],
    "按空间位置": ["按位置连接", "跨图层连接"],
    "底图": ["xyz", "瓦片", "wms", "wmts", "quickmapservices", "在线资源"],
    "在线底图": ["xyz", "瓦片", "wms", "wmts", "quickmapservices"],
    "高程": ["dem", "栅格", "山体阴影", "坡度", "等高线"],
    "等高线": ["contour", "等值线"],
    "坡度": ["slope", "地形"],
    "山体阴影": ["hillshade", "晕渲"],
    "栅格计算": ["栅格计算器", "raster calculator"],
    "插值": ["idw", "tin", "克里金", "interpolation"],
    "热力图": ["heatmap", "热力图渲染器"],
    "shp": ["shapefile", "矢量"],
    "gpkg": ["geopackage"],
    "csv": ["分隔文本", "导入分隔文本"],
    "经纬度": ["分隔文本", "点坐标", "epsg:4326"],
    "乱码": ["数据源编码", "字符编码", "编码", "utf-8"],
    "拓扑": ["拓扑检查", "拓扑检查器", "topology"],
    "无效几何": ["修复几何", "无效要素过滤", "几何有效性", "make_valid"],
    "数字化": ["数字化", "编辑", "添加要素", "捕捉"],
    "画多边形": ["数字化", "多边形", "创建矢量", "编辑"],
    "地理配准": ["地理配准器", "georeferencer", "控制点", "gcp"],
    "地图集": ["atlas", "打印布局"],
    "批量出图": ["地图集", "atlas"],
    "批量自动出图": ["地图集", "atlas"],
}

_RE_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_RE_ALNUM = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_\-\.:]*")


def tokenize_for_index(text: str) -> str:
    """Convert text into space-separated tokens suitable for SQLite FTS5 unicode61.

    - English/numeric terms are lowercased and kept intact (plus split on separators).
    - Chinese runs are split into bigrams and trigrams (or unigrams for 1-char runs).
    """
    if not text:
        return ""

    tokens: List[str] = []

    for match in _RE_ALNUM.finditer(text):
        word = match.group(0).lower().strip("._-:")
        if len(word) >= 2:
            tokens.append(word)
            parts = re.split(r"[:_\-\.]+", word)
            if len(parts) > 1:
                for part in parts:
                    if len(part) >= 2:
                        tokens.append(part)

    for match in _RE_CJK_RUN.finditer(text):
        run = match.group(0)
        length = len(run)
        if length == 1:
            tokens.append(run)
        else:
            for i in range(length - 1):
                tokens.append(run[i : i + 2])
            if length >= 3:
                for i in range(length - 2):
                    tokens.append(run[i : i + 3])

    return " ".join(tokens)


def extract_query_terms(query: str, max_terms: int = 64) -> List[str]:
    """Extract deduplicated search tokens from a user query, with GIS synonym expansion.

    Order of priority (prevents long-sentence truncation and synonym flooding):
    1. Direct English/alphanumeric tokens from the user's query
    2. Clean Chinese 2-gram/3-gram tokens after splitting on conversational filler
    3. Targeted equivalence synonyms for matched GIS triggers
    """
    if not query:
        return []

    query_lower = query.lower()
    terms: List[str] = []
    seen: Set[str] = set()

    def _add(tok: str) -> None:
        tok = tok.strip().lower()
        if not tok or tok in seen or tok in STOP_WORDS:
            return
        clean = re.sub(r'["\'\*\(\)\^\:\+\-]', "", tok)
        if not clean or clean in seen or clean in STOP_WORDS:
            return
        seen.add(clean)
        terms.append(clean)

    # 1. Direct English / alphanumeric tokens (highest precision)
    for match in _RE_ALNUM.finditer(query_lower):
        word = match.group(0).strip("._-:")
        if len(word) >= 2:
            _add(word)
            for part in re.split(r"[:_\-\.]+", word):
                if len(part) >= 2:
                    _add(part)

    # 2. Clean Chinese phrases after removing conversational scaffolding
    cleaned_query = _RE_QUERY_SPLIT.sub(" ", query)
    for match in _RE_CJK_RUN.finditer(cleaned_query):
        run = match.group(0)
        length = len(run)
        if length == 1:
            continue
        if length <= 4:
            # Short clean phrase: add trigrams (if >=3) and bigrams
            if length >= 3:
                for i in range(length - 2):
                    _add(run[i : i + 3])
            for i in range(length - 1):
                _add(run[i : i + 2])
        else:
            # Longer phrase: add non-overlapping + sliding bigrams & trigrams
            for i in range(length - 1):
                _add(run[i : i + 2])
            for i in range(length - 2):
                _add(run[i : i + 3])

    # 3. Domain equivalence synonym expansion (appended after original query terms)
    for trigger, expansions in GIS_SYNONYMS.items():
        if trigger in query_lower:
            for exp in expansions:
                # For short Chinese phrases in synonym dict, add their index tokens
                for sub_tok in tokenize_for_index(exp).split():
                    _add(sub_tok)

    return terms[:max_terms]
