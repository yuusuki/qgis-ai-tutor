# -*- coding: utf-8 -*-
"""本地零依赖知识库检索引擎（基于 SQLite FTS5 全文检索）。

负责在插件内置的 qgis_kb.db 中毫秒级查出与当前问题最相关的 QGIS 手册和工具箱片段，
支持：关键词列 5 倍高权重、按模式分配用户手册/培训手册比例、第 13 章表达式降权、低分噪声过滤。
"""

import sqlite3  # Python 标准库：内置轻量级本地数据库引擎，直接读写单文件 .db 数据库
from dataclasses import dataclass  # Python 标准库：定义存放单条检索结果的数据类
from pathlib import Path           # Python 标准库：文件路径处理
from typing import Dict, List, Optional, Tuple  # Python 标准库：类型标注

from .i18n import is_chinese_locale, tr  # 中英文自动国际化支持
from .tokenizer import extract_query_terms  # 本插件的分词器，把提问切分成检索词


@dataclass
class KBChunk:
    """表示从知识库里查出来的一条手册片段（包含来源、章节路径、正文和相关性得分）。"""

    chunk_id: int
    source_type: str  # "user_manual" | "training_manual"
    doc_name: str
    title: str
    section_path: str
    keywords: str
    difficulty: str
    content: str
    score: float

    @property
    def source_label(self) -> str:
        if self.source_type == "training_manual":
            return tr("培训手册")
        return tr("用户手册")


# Mode-specific retrieval quotas: (training_manual_count, user_manual_count)
MODE_QUOTAS: Dict[str, Tuple[int, int]] = {
    "qa": (2, 6),           # 独立问答：优先用户手册与工具箱路径，辅以培训手册
    "cartography": (4, 4),  # 制图方案：两库均衡召回
}

# Keywords indicating the user genuinely wants Expression Engine / formula docs
_EXPRESSION_INTENT_HINTS = (
    "表达式",
    "函数",
    "公式",
    "字段计算",
    "计算器",
    "语法",
    "$",
    "expression",
    "case when",
    "aggregate",
    "字符串",
    "正则",
)

# Minimum absolute BM25 score and relative ratio to top hit to keep a chunk
MIN_ABS_SCORE = 12.0
MIN_REL_RATIO = 0.22
EXPR_CHAPTER_DEMOTION = 0.42


def _has_expression_intent(query: str) -> bool:
    """判断用户是否在主动询问公式/表达式/字段计算器；如果不是，后面会对第 13 章表达式函数降权。"""
    q = (query or "").lower()
    return any(h in q for h in _EXPRESSION_INTENT_HINTS)


class KnowledgeBaseSearcher:
    """只读本地知识库检索器：打开 qgis_kb.db 并执行加权全文检索。"""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            db_path = Path(__file__).resolve().parent.parent / "data" / "qgis_kb.db"
        self.db_path = Path(db_path)

    def is_available(self) -> bool:
        return self.db_path.is_file() and self.db_path.stat().st_size > 0

    def _ro_uri(self) -> str:
        """Build an RFC-8089 file URI so Windows paths containing '#' or '?' work reliably."""
        return f"{self.db_path.resolve().as_uri()}?mode=ro"

    def get_stats(self) -> Dict[str, str]:
        """Return metadata stats stored in the SQLite database."""
        if not self.is_available():
            return {"status": "missing"}
        try:
            conn = sqlite3.connect(self._ro_uri(), uri=True)
            try:
                cur = conn.cursor()
                rows = cur.execute("SELECT key, value FROM metadata;").fetchall()
                stats = {k: v for k, v in rows}
                stats["status"] = "ok"
                return stats
            finally:
                conn.close()
        except Exception as exc:
            return {"status": "error", "error": str(exc)}

    def search(
        self,
        query: str,
        mode: str = "qa",
        top_k: int = 8,
        max_chars_per_chunk: int = 1600,
    ) -> List[KBChunk]:
        """核心检索入口：分别查培训手册和用户手册，过滤低分噪声块，再按模式配比合并返回。"""
        if not self.is_available() or not query or not query.strip():
            return []

        terms = extract_query_terms(query)
        if not terms:
            return []

        fts_query = " OR ".join(f'"{t}"' for t in terms)
        train_quota, user_quota = MODE_QUOTAS.get(mode, (3, 5))

        total_quota = train_quota + user_quota
        if top_k != total_quota and top_k > 0:
            train_quota = max(1, round(top_k * train_quota / total_quota))
            user_quota = max(1, top_k - train_quota)

        demote_expr = not _has_expression_intent(query)

        try:
            conn = sqlite3.connect(self._ro_uri(), uri=True)
            try:
                # Over-fetch candidates so post-demotion re-ranking has plenty of good hits
                train_hits = self._search_source(
                    conn, fts_query, "training_manual", max(train_quota * 3, 12), demote_expr=False
                )
                user_hits = self._search_source(
                    conn, fts_query, "user_manual", max(user_quota * 4, 24), demote_expr=demote_expr
                )
            finally:
                conn.close()
        except Exception:
            return []

        # Compute global relevance threshold to drop unrelated junk backfill
        all_candidates = train_hits + user_hits
        if not all_candidates:
            return []

        global_top = max(c.score for c in all_candidates)
        score_floor = max(MIN_ABS_SCORE, global_top * MIN_REL_RATIO)

        train_valid = [c for c in train_hits if c.score >= score_floor]
        user_valid = [c for c in user_hits if c.score >= score_floor]

        # Take up to quota from each valid pool, backfill remaining slots ONLY from valid hits
        selected_train = train_valid[:train_quota]
        selected_user = user_valid[:user_quota]

        remaining = top_k - (len(selected_train) + len(selected_user))
        if remaining > 0:
            extra_user = user_valid[user_quota : user_quota + remaining]
            selected_user.extend(extra_user)
            remaining -= len(extra_user)
        if remaining > 0:
            extra_train = train_valid[train_quota : train_quota + remaining]
            selected_train.extend(extra_train)

        # Order results by mode priority ('qa' vs 'cartography')
        if mode == "qa":
            results = selected_user + selected_train
        else:
            merged: List[KBChunk] = []
            for idx in range(max(len(selected_train), len(selected_user))):
                if idx < len(selected_train):
                    merged.append(selected_train[idx])
                if idx < len(selected_user):
                    merged.append(selected_user[idx])
            results = merged[:top_k]

        for chunk in results:
            if len(chunk.content) > max_chars_per_chunk:
                chunk.content = (
                    chunk.content[:max_chars_per_chunk].rstrip() + tr("\n...(内容已截断)")
                )

        return results[:top_k]

    @staticmethod
    def _search_source(
        conn: sqlite3.Connection,
        fts_query: str,
        source_type: str,
        limit: int,
        demote_expr: bool = False,
    ) -> List[KBChunk]:
        """在单个语料来源内执行 SQLite FTS5 BM25 算分查询（关键词权重 5.0、标题 3.0、正文 1.0）。"""
        sql = """
            SELECT
                c.id,
                c.source_type,
                c.doc_name,
                c.title,
                c.section_path,
                c.keywords,
                c.difficulty,
                c.content,
                bm25(chunks_fts, 5.0, 3.0, 1.0) AS rank_score
            FROM chunks_fts
            JOIN chunks AS c ON chunks_fts.rowid = c.id
            WHERE chunks_fts MATCH ?
              AND c.source_type = ?
            ORDER BY rank_score ASC
            LIMIT ?;
        """
        rows = conn.execute(sql, (fts_query, source_type, limit)).fetchall()
        chunks: List[KBChunk] = []
        for row in rows:
            doc_name = row[2]
            raw_score = float(-row[8])
            if demote_expr and doc_name.startswith("13 "):
                raw_score *= EXPR_CHAPTER_DEMOTION
            chunks.append(
                KBChunk(
                    chunk_id=row[0],
                    source_type=row[1],
                    doc_name=doc_name,
                    title=row[3],
                    section_path=row[4],
                    keywords=row[5],
                    difficulty=row[6],
                    content=row[7],
                    score=raw_score,
                )
            )
        if demote_expr:
            chunks.sort(key=lambda c: c.score, reverse=True)
        return chunks

    @staticmethod
    def format_chunks_for_prompt(chunks: List[KBChunk]) -> str:
        """把查出来的多条知识库片段排版成清晰的参考资料段落，准备塞进大模型的系统提示词。"""
        if not chunks:
            return ""
        if is_chinese_locale():
            parts = [
                "以下是从内置 QGIS 中文知识库中检索到的参考资料（请优先依据这些准确的菜单路径与概念作答，不要编造不存在的菜单项）："
            ]
            for idx, chunk in enumerate(chunks, start=1):
                header = f"[参考 {idx} | {chunk.source_label} | {chunk.doc_name} - {chunk.section_path}]"
                parts.append(f"{header}\n{chunk.content}")
        else:
            parts = [
                "Below are reference excerpts retrieved from the built-in QGIS knowledge base "
                "(prioritize these accurate menu paths and concepts and do not fabricate non-existent menu items; "
                "translate Chinese UI terms into accurate English QGIS UI names where needed):"
            ]
            for idx, chunk in enumerate(chunks, start=1):
                header = f"[Ref {idx} | {chunk.source_label} | {chunk.doc_name} - {chunk.section_path}]"
                parts.append(f"{header}\n{chunk.content}")
        return "\n\n---\n\n".join(parts)
