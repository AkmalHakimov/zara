"""Shared dependencies for FastAPI routes."""
from __future__ import annotations
from zara.core.pipeline import get_pipeline, Pipeline


def get_pipeline_dep() -> Pipeline:
    return get_pipeline()
