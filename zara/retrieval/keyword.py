"""
SQLite FTS5 keyword index for BM25-style keyword search.

SQLite is built into Python – no extra dependencies.
FTS5 gives us BM25 ranking out of the box.
"""
from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import List, Optional

from zara import config
from zara.memory.models import VaultNote, RetrievedChunk


class KeywordIndex:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        path = db_path or config.SQLITE_PATH
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(path), check_same_thread=False)
        self._setup()

    def _setup(self) -> None:
        self._con.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts
            USING fts5(
                note_path UNINDEXED,
                note_title,
                content,
                tags,
                links UNINDEXED,
                tokenize='porter ascii'
            )
        """)
        # Regular table for metadata
        self._con.execute("""
            CREATE TABLE IF NOT EXISTS notes_meta (
                note_path TEXT PRIMARY KEY,
                note_title TEXT,
                confidence REAL,
                modified TEXT
            )
        """)
        self._con.commit()

    def upsert_note(self, note: VaultNote) -> None:
        """Insert or replace a note in the FTS index."""
        # Remove existing entry
        self._con.execute("DELETE FROM notes_fts WHERE note_path = ?", (note.path,))
        self._con.execute("DELETE FROM notes_meta WHERE note_path = ?", (note.path,))

        self._con.execute(
            "INSERT INTO notes_fts(note_path, note_title, content, tags, links) VALUES (?,?,?,?,?)",
            (
                note.path,
                note.title,
                note.content[:5000],  # FTS limit
                " ".join(note.tags),
                " ".join(note.links),
            ),
        )
        self._con.execute(
            "INSERT INTO notes_meta(note_path, note_title, confidence, modified) VALUES (?,?,?,?)",
            (
                note.path,
                note.title,
                float(note.frontmatter.get("confidence", 0.5)),
                note.modified.isoformat() if note.modified else None,
            ),
        )
        self._con.commit()

    def search(self, query: str, top_k: int = 10) -> List[RetrievedChunk]:
        """BM25 keyword search via FTS5."""
        if not query.strip():
            return []

        # Sanitise query for FTS5
        safe_query = query.replace('"', '').replace("'", "''")
        try:
            rows = self._con.execute(
                """
                SELECT f.note_path, f.note_title, f.content, f.links,
                       bm25(notes_fts) as bm25_score,
                       m.confidence
                FROM notes_fts f
                LEFT JOIN notes_meta m ON f.note_path = m.note_path
                WHERE notes_fts MATCH ?
                ORDER BY bm25_score
                LIMIT ?
                """,
                (safe_query, top_k),
            ).fetchall()
        except sqlite3.OperationalError:
            return []

        chunks = []
        for path, title, content, links_str, bm25_score, confidence in rows:
            # bm25 returns negative scores in SQLite; negate and normalise
            score = min(1.0, max(0.0, -bm25_score / 10.0))
            chunks.append(RetrievedChunk(
                note_path=path or "",
                note_title=title or "",
                content=content or "",
                score=score,
                source="keyword",
                confidence=confidence,
                links=links_str.split() if links_str else [],
            ))

        return chunks

    def delete_note(self, note_path: str) -> None:
        self._con.execute("DELETE FROM notes_fts WHERE note_path = ?", (note_path,))
        self._con.execute("DELETE FROM notes_meta WHERE note_path = ?", (note_path,))
        self._con.commit()

    def count(self) -> int:
        return self._con.execute("SELECT COUNT(*) FROM notes_meta").fetchone()[0]
