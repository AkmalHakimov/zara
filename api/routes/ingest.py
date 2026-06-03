"""POST /api/ingest – file upload"""
from __future__ import annotations
import tempfile
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, File, UploadFile

from api.deps import get_pipeline_dep
from zara.core.pipeline import Pipeline

router = APIRouter()


@router.post("/ingest")
async def ingest_file(
    file: UploadFile = File(...),
    pipeline: Pipeline = Depends(get_pipeline_dep),
):
    suffix = Path(file.filename or "upload.txt").suffix or ".txt"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp_path = Path(tmp.name)

    async with aiofiles.open(tmp_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    try:
        result = pipeline.process_file(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    return {"filename": file.filename, **result}
