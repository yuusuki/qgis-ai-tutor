# -*- coding: utf-8 -*-
"""Local SQLite FTS5 RAG search engine for QGIS AI Tutor.

Zero external dependencies: relies only on Python standard library sqlite3.
Features:
- Mode-aware dual-corpus weighting (user_manual vs training_manual)
- Weighted FTS5 BM25 fields (keywords=5.0, title=3.0, body=1.0)
- Intent-aware demotion of Chapter 13 (Expression Engine) for non-expression queries
- Minimum relevance score & relative ratio filtering to drop junk backfill
"""

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .tokenizer import extract_query_terms


@dataclass
class KBChunk:
    """Single retrieved knowledge base chunk."""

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
            return "培训手册"
        return "用户手册"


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
    q = (query or "").lower()
    return any(h in q for h in _EXPRESSION_INTENT_HINTS)


class KnowledgeBaseSearcher:
    """Read-only SQLite FTS5 knowledge base searcher."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        if db_path is None:
            db_path = Path(__file__).resolve().parent.parent / "data" / "qgis_kb.db"
        self.db_path = Path(db_path)

    def is_available(self) -> bool:
        return self.db_path.is_file() and self.db_path.stat().st_size > 0

    def get_stats(self) -> Dict[str, str]:
        """Return metadata stats stored in the SQLite database."""
        if not self.is_available():
            return {"status": "missing"}
        try:
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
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
        """Retrieve relevant chunks for `query` using mode-specific dual-corpus weighting."""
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
            conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True)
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

        # Order results by mode priority
        if mode == "teaching":
            results = selected_train + selected_user
        elif mode == "qa":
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
                    chunk.content[:max_chars_per_chunk].rstrip() + "\n...(内容已截断)"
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
        """Run BM25 weighted FTS5 query filtered by source_type.

        Column weights in chunks_fts:
            keywords_tok = 5.0
            title_tok    = 3.0
            body_tok     = 1.0
        """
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
        """Format retrieved chunks into a clean context block for the LLM."""
        if not chunks:
            return ""
        parts = [
            "以下是从内置 QGIS 中文知识库中检索到的参考资料（请优先依据这些准确的菜单路径与概念作答，不要编造不存在的菜单项）："
        ]
        for idx, chunk in enumerate(chunks, start=1):
            header = f"[参考 {idx} | {chunk.source_label} | {chunk.doc_name} - {chunk.section_path}]"
            parts.append(f"{header}\n{chunk.content}")
        return "\n\n---\n\n".join(parts)
