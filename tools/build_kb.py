# -*- coding: utf-8 -*-
"""Offline builder script to compile the QGIS Chinese RAG knowledge base into SQLite FTS5.

Usage:
    # Download directly from GitHub and build qgis_ai_tutor/data/qgis_kb.db:
    python tools/build_kb.py

    # Or build from a local clone of QGIS-AI-RAG-knowledge-base-language_chinese:
    python tools/build_kb.py --source /path/to/QGIS-AI-RAG-knowledge-base-language_chinese
"""

import argparse
import io
import os
import re
import sqlite3
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from qgis_ai_tutor.core.tokenizer import tokenize_for_index  # noqa: E402

DEFAULT_REPO_ZIP_URL = (
    "https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese/"
    "archive/refs/heads/main.zip"
)
DEFAULT_OUTPUT_DB = ROOT_DIR / "qgis_ai_tutor" / "data" / "qgis_kb.db"
DEFAULT_SUPPLEMENT_DIR = ROOT_DIR / "docs_补充"

# High-SNR core UI & workflow filter: drop niche/advanced chapters and pure reference noise
EXCLUDED_USER_MANUAL_PREFIXES = (
    "18 ",  # 网格数据处理
    "19 ",  # 矢量瓦片
    "20 ",  # 点云数据处理
    "21 ",  # 3D Tiles
    "23 ",  # OGC 服务与协议
    "24 ",  # GPS 数据处理
    "25 ",  # 认证系统
    "26 ",  # GRASS GIS 集成
)
EXCLUDED_TRAINING_MANUAL_PREFIXES = (
    "12 ",  # GRASS 应用
)


def is_excluded_file(source_type: str, filename: str) -> bool:
    """Return True if a whole chapter file should be skipped in slim core mode."""
    if source_type == "user_manual":
        return filename.startswith(EXCLUDED_USER_MANUAL_PREFIXES)
    if source_type == "training_manual":
        return filename.startswith(EXCLUDED_TRAINING_MANUAL_PREFIXES)
    return False


def is_excluded_chunk(chunk: Dict[str, str]) -> bool:
    """Drop pure reference/developer sub-sections that pollute GUI operation retrieval."""
    doc = chunk.get("doc_name", "")
    path = chunk.get("section_path", "")
    title = chunk.get("title", "")
    combined = f"{path} {title}"

    # Chapter 13: keep 13.1 (Expression Builder GUI & use cases), drop 13.2 (function list)
    if doc.startswith("13 ") and ("13.2" in combined):
        return True

    # Chapter 27: drop Python scripting / custom algorithm development sections (27.7 ~ 27.9)
    if doc.startswith("27 ") and any(tag in combined for tag in ("27.7", "27.8", "27.9")):
        return True

    return False

# Match the user manual metadata quote line:
# > 文档 05 入门指南 ｜ 路径 5.1 安装 QGIS ｜ 关键词：安装 QGIS、安装包、...
_RE_META_LINE = re.compile(
    r"^>\s*文档\s*(?P<doc>[^｜|]+?)\s*[｜|]\s*路径\s*(?P<path>[^｜|]+?)\s*[｜|]\s*关键词[：:]\s*(?P<keywords>.+)$"
)
_RE_STARS = re.compile(r"[★☆]{3}")


def parse_markdown_chunks(
    content: str, source_type: str, filename: str
) -> List[Dict[str, str]]:
    """Split a Markdown file by '### ' delimiter and extract structured metadata."""
    # Normalize line endings
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    # Split on lines starting with '### '
    raw_sections = re.split(r"(?m)^###\s+", content)

    doc_title = Path(filename).stem.rstrip("_").strip()
    chunks: List[Dict[str, str]] = []

    for section in raw_sections:
        section = section.strip()
        if not section:
            continue

        lines = section.split("\n")
        heading = lines[0].strip()
        rest_lines = lines[1:]

        # Skip empty or boilerplate-only sections
        if not heading or len(section) < 15:
            continue

        doc_name = doc_title
        section_path = heading
        keywords = ""
        difficulty = ""
        body_lines: List[str] = []

        if source_type == "training_manual":
            star_match = _RE_STARS.search(heading)
            if star_match:
                difficulty = star_match.group(0)

        for idx, line in enumerate(rest_lines):
            stripped = line.strip()
            if idx < 4 and source_type == "user_manual":
                m = _RE_META_LINE.match(stripped)
                if m:
                    doc_name = m.group("doc").strip()
                    section_path = m.group("path").strip()
                    keywords = m.group("keywords").strip()
                    continue
            body_lines.append(line)

        body = "\n".join(body_lines).strip()
        if not body:
            body = heading

        # Reconstruct clean display content
        full_text = f"### {heading}\n{body}"

        chunks.append(
            {
                "source_type": source_type,
                "doc_name": doc_name,
                "title": heading,
                "section_path": section_path,
                "keywords": keywords,
                "difficulty": difficulty,
                "content": full_text,
            }
        )

    return chunks


def load_markdown_files_from_dir(source_dir: Path) -> List[Tuple[str, str, str]]:
    """Return list of (source_type, filename, text_content) from a local repo directory."""
    records: List[Tuple[str, str, str]] = []
    mapping = [
        ("user_manual", "docs_用户手册"),
        ("training_manual", "docs_培训手册"),
    ]
    for source_type, subdir_name in mapping:
        subdir = source_dir / subdir_name
        if not subdir.is_dir():
            raise FileNotFoundError(f"Directory not found: {subdir}")
        for md_file in sorted(subdir.glob("*.md")):
            text = md_file.read_text(encoding="utf-8")
            records.append((source_type, md_file.name, text))
    return records


def load_markdown_files_from_github(zip_url: str) -> List[Tuple[str, str, str]]:
    """Download the GitHub repository ZIP into memory and read all Markdown files."""
    print(f"Downloading knowledge base archive from:\n  {zip_url}")
    req = urllib.request.Request(
        zip_url, headers={"User-Agent": "QGIS-AI-Tutor-KB-Builder/1.0"}
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    print(f"Downloaded {len(data) / 1024:.1f} KB")

    records: List[Tuple[str, str, str]] = []
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for info in sorted(zf.infolist(), key=lambda x: x.filename):
            if info.is_dir() or not info.filename.endswith(".md"):
                continue
            parts = info.filename.split("/")
            if len(parts) < 3:
                continue
            folder = parts[1]
            fname = parts[-1]
            if folder == "docs_用户手册":
                source_type = "user_manual"
            elif folder == "docs_培训手册":
                source_type = "training_manual"
            else:
                continue
            text = zf.read(info).decode("utf-8")
            records.append((source_type, fname, text))
    return records


def build_sqlite_db(
    records: List[Tuple[str, str, str]],
    output_db: Path,
    apply_filter: bool = True,
) -> None:
    """Parse all markdown files and write the SQLite FTS5 knowledge base."""
    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    all_chunks: List[Dict[str, str]] = []
    skipped_files = 0
    skipped_chunks = 0
    for source_type, fname, text in records:
        if apply_filter and is_excluded_file(source_type, fname):
            skipped_files += 1
            continue
        file_chunks = parse_markdown_chunks(text, source_type, fname)
        for ch in file_chunks:
            if apply_filter and is_excluded_chunk(ch):
                skipped_chunks += 1
                continue
            all_chunks.append(ch)

    user_count = sum(1 for c in all_chunks if c["source_type"] == "user_manual")
    train_count = sum(1 for c in all_chunks if c["source_type"] == "training_manual")
    filter_note = (
        f" [filtered out {skipped_files} files, {skipped_chunks} sub-chunks]"
        if apply_filter
        else " [full unfiltered]"
    )
    print(
        f"Parsed {len(all_chunks)} chunks total "
        f"(user_manual={user_count}, training_manual={train_count}){filter_note}"
    )

    conn = sqlite3.connect(str(output_db))
    try:
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=OFF;")
        cur.execute("PRAGMA synchronous=OFF;")

        cur.execute(
            """
            CREATE TABLE metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_type TEXT NOT NULL,
                doc_name TEXT NOT NULL,
                title TEXT NOT NULL,
                section_path TEXT NOT NULL,
                keywords TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                content TEXT NOT NULL
            );
            """
        )
        cur.execute("CREATE INDEX idx_chunks_source ON chunks(source_type);")

        # FTS5 table storing pre-tokenized keywords, title/path, and body
        cur.execute(
            """
            CREATE VIRTUAL TABLE chunks_fts USING fts5(
                keywords_tok,
                title_tok,
                body_tok,
                content='',
                tokenize='unicode61'
            );
            """
        )

        for chunk in all_chunks:
            cur.execute(
                """
                INSERT INTO chunks (
                    source_type, doc_name, title, section_path,
                    keywords, difficulty, content
                ) VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    chunk["source_type"],
                    chunk["doc_name"],
                    chunk["title"],
                    chunk["section_path"],
                    chunk["keywords"],
                    chunk["difficulty"],
                    chunk["content"],
                ),
            )
            row_id = cur.lastrowid

            keywords_tok = tokenize_for_index(chunk["keywords"])
            title_tok = tokenize_for_index(
                f"{chunk['doc_name']} {chunk['section_path']} {chunk['title']}"
            )
            body_tok = tokenize_for_index(chunk["content"])

            cur.execute(
                """
                INSERT INTO chunks_fts (rowid, keywords_tok, title_tok, body_tok)
                VALUES (?, ?, ?, ?);
                """,
                (row_id, keywords_tok, title_tok, body_tok),
            )

        cur.executemany(
            "INSERT INTO metadata (key, value) VALUES (?, ?);",
            [
                ("source_repo", "https://github.com/yuusuki/QGIS-AI-RAG-knowledge-base-language_chinese"),
                ("license", "CC BY-SA 4.0"),
                ("total_chunks", str(len(all_chunks))),
                ("user_manual_chunks", str(user_count)),
                ("training_manual_chunks", str(train_count)),
            ],
        )

        # Optimize FTS5 index & vacuum for minimal file size
        cur.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize');")
        conn.commit()
        cur.execute("VACUUM;")
        conn.commit()
    finally:
        conn.close()

    size_mb = output_db.stat().st_size / (1024 * 1024)
    print(f"Successfully built {output_db} ({size_mb:.2f} MB)")


def load_supplement_markdown_files(supplement_dir: Path) -> List[Tuple[str, str, str]]:
    """Load local supplemental Markdown files (indexed into user_manual corpus for high-weight keywords)."""
    records: List[Tuple[str, str, str]] = []
    if not supplement_dir.is_dir():
        return records
    for md_file in sorted(supplement_dir.glob("*.md")):
        text = md_file.read_text(encoding="utf-8")
        records.append(("user_manual", md_file.name, text))
    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build local SQLite FTS5 knowledge base for QGIS AI Tutor."
    )
    parser.add_argument(
        "--source",
        type=str,
        default="",
        help="Optional local path to cloned QGIS-AI-RAG-knowledge-base-language_chinese repo.",
    )
    parser.add_argument(
        "--url",
        type=str,
        default=DEFAULT_REPO_ZIP_URL,
        help="GitHub archive ZIP URL to download when --source is not set.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(DEFAULT_OUTPUT_DB),
        help="Output SQLite database path.",
    )
    parser.add_argument(
        "--supplement-dir",
        type=str,
        default=str(DEFAULT_SUPPLEMENT_DIR),
        help="Optional local folder of supplemental Markdown docs to merge into the KB.",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Disable core UI/path filter and index all chapters without filtering.",
    )
    args = parser.parse_args()

    if args.source:
        records = load_markdown_files_from_dir(Path(args.source))
    else:
        records = load_markdown_files_from_github(args.url)

    supp_records = load_supplement_markdown_files(Path(args.supplement_dir))
    if supp_records:
        print(f"Loaded {len(supp_records)} supplemental markdown file(s) from {args.supplement_dir}")
        records.extend(supp_records)

    build_sqlite_db(records, Path(args.output), apply_filter=not args.full)


if __name__ == "__main__":
    main()
