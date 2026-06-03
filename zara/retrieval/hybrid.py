"""
Hybrid retrieval: merge vector + keyword results with RRF (Reciprocal Rank Fusion).

RRF formula: score(d) = Σ 1/(k + rank_i(d))  where k=60
This avoids score-scale incompatibility between BM25 and cosine similarity.
"""
from __future__ import annotations
from typing import List, Optional, Dict

from zara import config
from zara.memory.models import RetrievedChunk
from zara.retrieval.vector_store import VectorStore
from zara.retrieval.keyword import KeywordIndex

_RRF_K = 60


def _rrf_merge(
    vector_chunks: List[RetrievedChunk],
    keyword_chunks: List[RetrievedChunk],
    vector_weight: float = 0.6,
    keyword_weight: float = 0.4,
) -> List[RetrievedChunk]:
    """
    Merge two ranked lists using weighted RRF.
    Returns deduplicated list sorted by fused score descending.
    """
    scores: Dict[str, float] = {}
    index:  Dict[str, RetrievedChunk] = {}

    for rank, chunk in enumerate(vector_chunks):
        key = chunk.note_path + "::" + chunk.content[:50]
        scores[key] = scores.get(key, 0.0) + vector_weight / (_RRF_K + rank + 1)
        index[key]  = chunk

    for rank, chunk in enumerate(keyword_chunks):
        key = chunk.note_path + "::" + chunk.content[:50]
        scores[key] = scores.get(key, 0.0) + keyword_weight / (_RRF_K + rank + 1)
        if key not in index:
            index[key] = chunk
        else:
            # Tag as hybrid
            index[key].source = "hybrid"

    # Build sorted result list
    sorted_keys = sorted(scores, key=lambda k: scores[k], reverse=True)
    result = []
    for key in sorted_keys:
        chunk = index[key]
        chunk.score = scores[key]
        if chunk.source == "vector" and key in [
            k for k, c in index.items() if c.source == "keyword"
        ]:
            chunk.source = "hybrid"
        result.append(chunk)

    return result


class HybridRetriever:
    def __init__(
        self,
        vector_store: VectorStore,
        keyword_index: KeywordIndex,
    ) -> None:
        self._vs = vector_store
        self._ki = keyword_index

    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
        vector_weight: float = 0.6,
        keyword_weight: float = 0.4,
    ) -> List[RetrievedChunk]:
        """
        Run hybrid retrieval and return merged ranked results.
        """
        k = top_k or config.RETRIEVAL_TOP_K

        vector_results  = self._vs.query(query, top_k=k)
        keyword_results = self._ki.search(query, top_k=k)

        merged = _rrf_merge(
            vector_results, keyword_results,
            vector_weight=vector_weight,
            keyword_weight=keyword_weight,
        )

        return merged[:k]
