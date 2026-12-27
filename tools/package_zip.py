# -*- coding: utf-8 -*-
"""插件一键打包脚本（开发者工具）。

作用：把 qgis_ai_tutor/ 文件夹干净地打包成 dist/qgis_ai_tutor.zip（自动剔除 __pycache__
等缓存文件），生成的 ZIP 可直接发给同学在 QGIS 的“从 ZIP 安装”里安装。
运行方式：python tools/package_zip.py
"""

import struct   # Python 标准库：把整数按二进制大端格式打包（用于纯代码生成 PNG 图片文件头）
import zipfile  # Python 标准库：创建高压缩率的 .zip 插件安装包
import zlib     # Python 标准库：PNG 图片像素数据压缩与 CRC 校验计算
from pathlib import Path  # Python 标准库：递归遍历插件目录中的所有文件

ROOT_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = ROOT_DIR / "qgis_ai_tutor"
DIST_DIR = ROOT_DIR / "dist"
OUTPUT_ZIP = DIST_DIR / "qgis_ai_tutor.zip"

EXCLUDE_DIRS = {"__pycache__", ".git", ".pytest_cache", ".mypy_cache"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".bak", ".tmp"}


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    """按 PNG 图片规范封装单个数据块（长度 + 类型 + 内容 + 校验码）。"""
    chunk = chunk_type + data
    crc = zlib.crc32(chunk) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk + struct.pack(">I", crc)


def generate_default_icon(icon_path: Path, size: int = 64) -> None:
    """若插件目录缺少 icon.png，用纯标准库逐像素生成一张 64x64 的 QGIS 绿色星形图标。"""
    rows = []
    cx, cy = size / 2.0, size / 2.0
    radius = size * 0.44

    for y in range(size):
        row = bytearray([0])  # filter type 0
        for x in range(size):
            dx = x - cx
            dy = y - cy
            dist = (dx * dx + dy * dy) ** 0.5

            # Background circle: QGIS-inspired green gradient (#589632 -> #2e7d32)
            if dist <= radius:
                t = y / float(size)
                r = int(88 * (1 - t) + 34 * t)
                g = int(160 * (1 - t) + 125 * t)
                b = int(60 * (1 - t) + 75 * t)
                a = 255

                # White compass/AI sparkle star in the center
                nx = abs(dx) / radius
                ny = abs(dy) / radius
                if (nx < 0.14 and ny < 0.56) or (ny < 0.14 and nx < 0.56) or (nx + ny < 0.34):
                    r, g, b = 255, 255, 255
                # Subtle golden accent ring
                elif radius - 2.2 <= dist <= radius:
                    r, g, b = 238, 195, 65
            else:
                r, g, b, a = 0, 0, 0, 0

            row.extend((r, g, b, a))
        rows.append(bytes(row))

    raw_data = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw_data, level=9))
        + _png_chunk(b"IEND", b"")
    )
    icon_path.write_bytes(png_bytes)


def build_zip() -> Path:
    """检查图标与知识库是否就绪，把 qgis_ai_tutor/ 压缩为 dist/qgis_ai_tutor.zip。"""
    icon_path = PLUGIN_DIR / "icon.png"
    if not icon_path.is_file():
        generate_default_icon(icon_path)
        print(f"Generated default icon: {icon_path}")

    kb_path = PLUGIN_DIR / "data" / "qgis_kb.db"
    if not kb_path.is_file():
        raise FileNotFoundError(
            f"Missing knowledge base file: {kb_path}\n"
            "Please run `python tools/build_kb.py` first."
        )

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    if OUTPUT_ZIP.exists():
        OUTPUT_ZIP.unlink()

    file_count = 0
    with zipfile.ZipFile(OUTPUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(PLUGIN_DIR.rglob("*")):
            if path.is_dir():
                continue
            if any(part in EXCLUDE_DIRS for part in path.parts):
                continue
            if path.suffix.lower() in EXCLUDE_SUFFIXES:
                continue
            arcname = path.relative_to(ROOT_DIR).as_posix()
            zf.write(path, arcname)
            file_count += 1

    size_mb = OUTPUT_ZIP.stat().st_size / (1024 * 1024)
    print(f"Packaged {file_count} files -> {OUTPUT_ZIP} ({size_mb:.2f} MB)")
    return OUTPUT_ZIP


if __name__ == "__main__":
    build_zip()
