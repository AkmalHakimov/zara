"""
ChromaDB vector store wrapper.

Why ChromaDB for MVP:
  - Pure Python, zero external server required
  - File-based persistence (just a directory)
  - Simple API: upsert / query
  - Handles its own embedding calls or accepts pre-computed vectors

Tradeoffs:
  - Not production-scale (hundreds of thousands of docs → use Qdrant)
  - No advanced filtering of Qdrant
  - Fine for personal vault (< 50k notes)
"""
from __future__ import annotations
from pathlib import Path
from typing import List, Optional

import chromadb
from chromadb.config import Settings

from zara import config
from zara.memory.models import VaultNote, RetrievedChunk
from zara.retrieval import embeddings


_COLLECTION_NAME = "zara_vault"

# ── Chunking ───────────────────────────────────────────────────────────────

def _chunk_note(note: VaultNote, chunk_size: int = 500, overlap: int = 50) -> List[tuple[str, dict]]:
    """
    Split a note into overlapping text chunks.
    Returns list of (chunk_text, metadata).
    """
    text  = note.content.strip()
    words = text.split()
    chunks = []
    i = 0
    chunk_idx = 0
    while i < len(words):
        chunk_words = words[i:i + chunk_size]
        chunk_text  = " ".join(chunk_words)
        meta = {
            "note_path":  note.path,
            "note_title": note.title,
            "chunk_idx":  chunk_idx,
            "source":     note.frontmatter.get("source", ""),
            "confidence": float(note.frontmatter.get("confidence", 0.5)),
            "tags":       ",".join(note.tags),
            "links":      ",".join(note.links),
        }
        if note.modified:
            meta["modified"] = note.modified.isoformat()
        chunks.append((chunk_text, meta))
        i += chunk_size - overlap
        chunk_idx += 1
    return chunks or [(text, {
        "note_path": note.path, "note_title": note.title,
        "chunk_idx": 0, "source": "", "confidence": 0.5,
        "tags": "", "links": "",
    })]


# ── VectorStore class ──────────────────────────────────────────────────────

class VectorStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        persist_dir = str(path or config.CHROMA_PATH)
        Path(persist_dir).mkdir(parents=True, exist_ok=True)
        self._client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )
        self._col = self._client.get_or_create_collection(
            name=_COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_note(self, note: VaultNote) -> int:
        """Chunk and upsert a note. Returns number of chunks stored."""
        chunks = _chunk_note(note)
        texts, metas, ids = [], [], []
        for idx, (text, meta) in enumerate(chunks):
            doc_id = f"{note.path}::chunk{idx}"
            texts.append(text)
            metas.append(meta)
            ids.append(doc_id)

        if not texts:
            return 0

        vectors = embeddings.embed(texts)
        self._col.upsert(
            ids=ids,
            embeddings=vectors,
            documents=texts,
            metadatas=metas,
        )
        return len(texts)

    def query(
        self,
        query_text: str,
        top_k: int = 10,
    ) -> List[RetrievedChunk]:
        """Query the vector store, returns scored chunks."""
        if self._col.count() == 0:
            return []

        query_vec = embeddings.embed([query_text])[0]
        results   = self._col.query(
            query_embeddings=[query_vec],
            n_results=min(top_k, self._col.count()),
            include=["documents", "metadatas", "distances"],
        )

        chunks = []
        docs      = results["documents"][0]
        metas     = results["metadatas"][0]
        distances = results["distances"][0]

        for doc, meta, dist in zip(docs, metas, distances):
            # cosine distance → similarity score (0-1)
            score = max(0.0, 1.0 - dist)
            chunks.append(RetrievedChunk(
                note_path=meta.get("note_path", ""),
                note_title=meta.get("note_title", ""),
                content=doc,
                score=score,
                source="vector",
                confidence=meta.get("confidence"),
                links=meta.get("links", "").split(",") if meta.get("links") else [],
            ))

        return chunks

    def delete_note(self, note_path: str) -> None:
        """Remove all chunks for a note path."""
        results = self._col.get(where={"note_path": note_path})
        if results["ids"]:
            self._col.delete(ids=results["ids"])

    def count(self) -> int:
        return self._col.count()
