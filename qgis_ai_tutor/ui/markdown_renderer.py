# -*- coding: utf-8 -*-
"""零依赖 Markdown 转 HTML 渲染器。

Qt 的聊天显示框（QTextBrowser）原生识别 HTML，这里用纯 Python 正则把大模型输出的
Markdown（标题、加粗、列表、代码块、表格、引用）转成带样式的 HTML 展示出来。
"""

import html  # Python 标准库：把 < > & 等特殊符号转义，防止正文内容破坏 HTML 结构
import re    # Python 标准库：正则表达式，用来匹配各类 Markdown 语法标记
from typing import List


def _format_inline(text: str) -> str:
    """处理单行内的局部格式：行内代码 `code`、超链接 [字](url)、加粗 **字** 和斜体 *字*。"""
    # Protect inline code first
    code_spans: List[str] = []

    def _replace_code(match: re.Match) -> str:
        code_spans.append(match.group(1))
        return f"\x00CODE{len(code_spans) - 1}\x00"

    text = re.sub(r"`([^`]+)`", _replace_code, text)

    # Links [label](url)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s\)]+)\)",
        r'<a href="\2" style="color:#1a73e8;text-decoration:none;">\1</a>',
        text,
    )
    # Bold **text** or __text__
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text)
    # Italic *text*
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)

    # Restore inline code spans
    for idx, code in enumerate(code_spans):
        styled = (
            '<code style="background-color:#eef1f5;padding:1px 4px;'
            'border-radius:3px;font-family:Consolas,monospace;font-size:92%;">'
            f"{code}</code>"
        )
        text = text.replace(f"\x00CODE{idx}\x00", styled)

    return text


def markdown_to_html(md_text: str) -> str:
    """逐行扫描整段 Markdown 文本，转换成适合在聊天气泡里渲染的 HTML（兼容流式未闭合代码块）。"""
    if not md_text:
        return ""

    lines = md_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: List[str] = []
    in_code_block = False
    code_lines: List[str] = []
    in_ul = False
    in_ol = False
    in_table = False
    table_rows: List[List[str]] = []

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _flush_table() -> None:
        nonlocal in_table, table_rows
        if not in_table or not table_rows:
            in_table = False
            table_rows = []
            return
        html_tbl = [
            '<table cellspacing="0" cellpadding="4" '
            'style="border-collapse:collapse;margin:6px 0;width:100%;font-size:92%;">'
        ]
        for row_idx, cells in enumerate(table_rows):
            # Skip separator row like |---|---|
            if row_idx == 1 and all(re.match(r"^:?-{2,}:?$", c.strip()) for c in cells):
                continue
            tag = "th" if row_idx == 0 else "td"
            bg = "#eef2f7" if row_idx == 0 else ("#ffffff" if row_idx % 2 == 1 else "#fafbfc")
            html_tbl.append("<tr>")
            for cell in cells:
                escaped = _format_inline(html.escape(cell.strip()))
                html_tbl.append(
                    f'<{tag} style="border:1px solid #d0d7de;background:{bg};'
                    f'text-align:left;padding:4px 6px;">{escaped}</{tag}>'
                )
            html_tbl.append("</tr>")
        html_tbl.append("</table>")
        out.append("".join(html_tbl))
        in_table = False
        table_rows = []

    for line in lines:
        stripped = line.strip()

        # Fenced code block ```
        if stripped.startswith("```"):
            _close_lists()
            _flush_table()
            if not in_code_block:
                in_code_block = True
                code_lines = []
            else:
                escaped_code = html.escape("\n".join(code_lines))
                out.append(
                    '<pre style="background-color:#f3f5f8;border:1px solid #dce1e7;'
                    'border-radius:4px;padding:8px;margin:6px 0;'
                    'font-family:Consolas,monospace;font-size:90%;white-space:pre-wrap;">'
                    f"{escaped_code}</pre>"
                )
                in_code_block = False
                code_lines = []
            continue

        if in_code_block:
            code_lines.append(line)
            continue

        # Table rows | a | b |
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            _close_lists()
            in_table = True
            cells = [c for c in stripped.strip("|").split("|")]
            table_rows.append(cells)
            continue
        else:
            _flush_table()

        # Blank line
        if not stripped:
            _close_lists()
            out.append("<div style='height:4px;'></div>")
            continue

        # Horizontal rule
        if re.match(r"^[-*_]{3,}$", stripped):
            _close_lists()
            out.append("<hr style='border:none;border-top:1px solid #d8dee4;margin:8px 0;'/>")
            continue

        # Headings # to ####
        h_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if h_match:
            _close_lists()
            level = len(h_match.group(1))
            size_map = {1: "118%", 2: "112%", 3: "106%", 4: "102%"}
            content = _format_inline(html.escape(h_match.group(2).strip()))
            out.append(
                f'<div style="font-weight:bold;font-size:{size_map[level]};'
                f'color:#1f2328;margin:8px 0 4px 0;">{content}</div>'
            )
            continue

        # Blockquote > ...
        if stripped.startswith(">"):
            _close_lists()
            content = _format_inline(html.escape(stripped.lstrip(">").strip()))
            out.append(
                '<div style="border-left:3px solid #4a90d9;padding:3px 8px;'
                'margin:4px 0;color:#4a5568;background-color:#f6f8fa;">'
                f"{content}</div>"
            )
            continue

        # Unordered list
        ul_match = re.match(r"^[-*+]\s+(.+)$", stripped)
        if ul_match:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append('<ul style="margin:4px 0 4px 16px;padding-left:8px;">')
                in_ul = True
            content = _format_inline(html.escape(ul_match.group(1)))
            out.append(f"<li style='margin:2px 0;'>{content}</li>")
            continue

        # Ordered list
        ol_match = re.match(r"^\d+[.)]\s+(.+)$", stripped)
        if ol_match:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append('<ol style="margin:4px 0 4px 18px;padding-left:8px;">')
                in_ol = True
            content = _format_inline(html.escape(ol_match.group(1)))
            out.append(f"<li style='margin:2px 0;'>{content}</li>")
            continue

        # Normal paragraph line
        _close_lists()
        content = _format_inline(html.escape(line))
        out.append(f"<div style='margin:2px 0;line-height:1.5;'>{content}</div>")

    # Flush unclosed blocks (common during live streaming!)
    if in_code_block and code_lines:
        escaped_code = html.escape("\n".join(code_lines))
        out.append(
            '<pre style="background-color:#f3f5f8;border:1px solid #dce1e7;'
            'border-radius:4px;padding:8px;margin:6px 0;'
            'font-family:Consolas,monospace;font-size:90%;white-space:pre-wrap;">'
            f"{escaped_code}</pre>"
        )
    _close_lists()
    _flush_table()

    return "".join(out)
