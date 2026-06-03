"""Data models for Zara memory system."""
from __future__ import annotations
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field


class MemoryType(str, Enum):
    TASK       = "task"
    DECISION   = "decision"
    EVENT      = "event"
    FACT       = "fact"
    PREFERENCE = "preference"
    PROJECT    = "project"
    PERSON     = "person"
    GOAL       = "goal"
    STYLE      = "style"
    NOTE       = "note"


class MemoryLevel(str, Enum):
    RAW       = "raw"
    EXTRACTED = "extracted"
    TRUSTED   = "trusted"
    NOISE     = "noise"


class ExtractedMemory(BaseModel):
    type: MemoryType
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    links: List[str] = Field(default_factory=list)     # wikilink targets
    tags: List[str] = Field(default_factory=list)
    source: str = ""                                    # source file path
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    context_snippet: str = ""                           # original text excerpt


class ClassificationResult(BaseModel):
    should_store_raw: bool = True
    should_extract_memory: bool = True
    trusted_profile_update: bool = False
    is_noise: bool = False
    importance_score: float = Field(default=0.5, ge=0.0, le=1.0)
    memories: List[ExtractedMemory] = Field(default_factory=list)
    style_evidence: List[str] = Field(default_factory=list)  # raw phrases for style


class VaultNote(BaseModel):
    """Represents a note already stored in the vault."""
    path: str
    title: str
    content: str
    frontmatter: dict = Field(default_factory=dict)
    links: List[str] = Field(default_factory=list)       # outgoing [[wikilinks]]
    backlinks: List[str] = Field(default_factory=list)   # files that link here
    tags: List[str] = Field(default_factory=list)
    modified: Optional[datetime] = None


class RetrievedChunk(BaseModel):
    """A chunk returned by retrieval."""
    note_path: str
    note_title: str
    content: str
    score: float
    source: str = ""                # "vector" | "keyword" | "graph"
    confidence: Optional[float] = None
    timestamp: Optional[datetime] = None
    links: List[str] = Field(default_factory=list)


class ContextPacket(BaseModel):
    """Ready-to-send context for the LLM."""
    chunks: List[RetrievedChunk]
    token_count: int
    query: str
    citations: List[str] = Field(default_factory=list)
