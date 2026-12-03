from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.workspace import workspace_user
from app.db.session import get_db
from app.models import Investigation, User
from app.schemas.investigation import InvestigationResponse, InvestigationStart, ReviewRequest
from app.services.reviews import review
from app.services import investigations
from app.services.incidents import get_incident

router = APIRouter(prefix='/api/v1', tags=['investigations'])


@router.post('/incidents/{incident_id}/investigations', response_model=InvestigationResponse, status_code=202)
def start(incident_id: UUID, data: InvestigationStart, background: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(workspace_user)):
    item = investigations.start(db, user.id, incident_id, data.allow_external_search)
    background.add_task(investigations.run, item.id)
    return item


@router.get('/investigations/{investigation_id}', response_model=InvestigationResponse)
def get(investigation_id: UUID, db: Session = Depends(get_db), user: User = Depends(workspace_user)):
    return investigations.owned(db, user.id, investigation_id)


@router.get('/incidents/{incident_id}/investigations', response_model=list[InvestigationResponse])
def history(incident_id: UUID, db: Session = Depends(get_db), user: User = Depends(workspace_user)):
    get_incident(db, user.id, incident_id)
    return db.scalars(select(Investigation).where(Investigation.incident_id == incident_id).order_by(Investigation.created_at.desc()).limit(100)).all()


@router.post('/investigations/{investigation_id}/review', response_model=InvestigationResponse)
def review_report(investigation_id: UUID, data: ReviewRequest, background: BackgroundTasks, db: Session = Depends(get_db), user: User = Depends(workspace_user)):
    item = review(db, user.id, investigation_id, data)
    if data.decision == 'request_revision':
        background.add_task(investigations.run, item.id)
    return item
