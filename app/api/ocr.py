from uuid import uuid4

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.ai.tracing import investigation_tracing
from app.core.workspace import workspace_user
from app.services.ocr import MAX_BYTES, extract

router = APIRouter(prefix='/api/v1/ocr', tags=['OCR'], dependencies=[Depends(workspace_user)])


class OCRResponse(BaseModel):
    text: str
    warning: str | None = None


@router.post('/extract', response_model=OCRResponse)
async def extract_screenshot(file: UploadFile = File(...)):
    try:
        data = await file.read(MAX_BYTES + 1)
        with investigation_tracing(str(uuid4())):
            return await run_in_threadpool(extract, data)
    finally:
        await file.close()
