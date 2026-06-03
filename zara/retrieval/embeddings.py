"""
Embedding generation.
Supports: OpenAI (default) | local sentence-transformers.
"""
from __future__ import annotations
from typing import List
from zara import config


def _openai_embed(texts: List[str]) -> List[List[float]]:
    from openai import OpenAI
    client = OpenAI(api_key=config.OPENAI_API_KEY)
    response = client.embeddings.create(
        model=config.EMBEDDING_MODEL,
        input=texts,
    )
    return [item.embedding for item in response.data]


_local_model = None

def _local_embed(texts: List[str]) -> List[List[float]]:
    global _local_model
    if _local_model is None:
        from sentence_transformers import SentenceTransformer
        _local_model = SentenceTransformer("all-MiniLM-L6-v2")
    vecs = _local_model.encode(texts, convert_to_numpy=True)
    return vecs.tolist()


def embed(texts: List[str]) -> List[List[float]]:
    """Return embeddings for a list of texts."""
    if not texts:
        return []
    if config.EMBEDDING_PROVIDER == "local":
        return _local_embed(texts)
    return _openai_embed(texts)


def embed_one(text: str) -> List[float]:
    return embed([text])[0]
