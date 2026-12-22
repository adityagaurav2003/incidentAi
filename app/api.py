from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai.tracing import investigation_tracing
from app.db import get_db
from app.models import Investigation
from app.schemas import (
    HealthResponse,
    IncidentCreate,
    IncidentPage,
    IncidentResponse,
    InvestigationResponse,
    InvestigationStart,
    InvestigationStatus,
    ReviewRequest,
    Severity,
)
from app.services import incidents, investigations
from app.services.ocr import MAX_BYTES, extract

router = APIRouter(prefix='/api/v1')


# Incidents


@router.post('/incidents', response_model=IncidentResponse, status_code=201, tags=['incidents'])
def create_incident(data: IncidentCreate, db: Session = Depends(get_db)):
    return incidents.create_incident(db, data)


@router.get('/incidents', response_model=IncidentPage, tags=['incidents'])
def list_incidents(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    severity: Severity | None = None,
    status: InvestigationStatus | None = None,
    db: Session = Depends(get_db),
):
    return incidents.list_incidents(db, limit, offset, severity, status)


@router.get('/incidents/{incident_id}', response_model=IncidentResponse, tags=['incidents'])
def get_incident(incident_id: UUID, db: Session = Depends(get_db)):
    return incidents.get_incident(db, incident_id)


@router.delete('/incidents/{incident_id}', status_code=204, tags=['incidents'])
def delete_incident(incident_id: UUID, db: Session = Depends(get_db)):
    incidents.delete_incident(db, incident_id)


# Investigations


@router.post(
    '/incidents/{incident_id}/investigations',
    response_model=InvestigationResponse,
    status_code=202,
    tags=['investigations'],
)
def start(incident_id: UUID, data: InvestigationStart, background: BackgroundTasks, db: Session = Depends(get_db)):
    item = investigations.start(db, incident_id, data.allow_external_search)
    background.add_task(investigations.run, item.id)
    return item


@router.get('/investigations/{investigation_id}', response_model=InvestigationResponse, tags=['investigations'])
def get(investigation_id: UUID, db: Session = Depends(get_db)):
    item = investigations.get_investigation(db, investigation_id)
    if item.status in investigations.IN_FLIGHT and investigations.recover_stale(db, investigation_id=item.id):
        db.refresh(item)  # Polling clients see the interruption instead of spinning forever.
    return item


@router.get(
    '/incidents/{incident_id}/investigations', response_model=list[InvestigationResponse], tags=['investigations']
)
def history(incident_id: UUID, db: Session = Depends(get_db)):
    incidents.get_incident(db, incident_id)
    query = select(Investigation).where(Investigation.incident_id == incident_id)
    return db.scalars(query.order_by(Investigation.created_at.desc()).limit(100)).all()


@router.post('/investigations/{investigation_id}/review', response_model=InvestigationResponse, tags=['investigations'])
def review_report(
    investigation_id: UUID, data: ReviewRequest, background: BackgroundTasks, db: Session = Depends(get_db)
):
    item = investigations.review(db, investigation_id, data)
    if data.decision == 'request_revision':
        background.add_task(investigations.run, item.id)
    return item


# OCR


class OCRResponse(BaseModel):
    text: str
    warning: str | None = None


@router.post('/ocr/extract', response_model=OCRResponse, tags=['OCR'])
async def extract_screenshot(file: UploadFile = File(...)):
    try:
        data = await file.read(MAX_BYTES + 1)
        with investigation_tracing(str(uuid4())):
            return await run_in_threadpool(extract, data)
    finally:
        await file.close()


# Health


@router.get('/health', response_model=HealthResponse, tags=['health'])
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text('SELECT 1'))
    except SQLAlchemyError:
        raise HTTPException(503, 'Database unavailable') from None
    return HealthResponse()
