from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import require_role
from app.db.session import get_db
from app.models import User
from app.schemas.api import HealthResponse, IncidentCreate, IncidentPage, IncidentResponse, InvestigationStatus, LoginRequest, RegisterRequest, Severity, TokenResponse, UserResponse
from app.services import auth, incidents

router = APIRouter(prefix='/api/v1')
auth_router = APIRouter(prefix='/api/v1/auth', tags=['auth'])
authorized_user = require_role('user', 'admin')


@auth_router.post('/register', response_model=UserResponse, status_code=201)
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    return auth.register(db, data)


@auth_router.post('/login', response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    return auth.login(db, data)


@router.post('/incidents', response_model=IncidentResponse, status_code=201, tags=['incidents'])
def create_incident(data: IncidentCreate, db: Session = Depends(get_db), user: User = Depends(authorized_user)):
    return incidents.create_incident(db, user.id, data)


@router.get('/incidents', response_model=IncidentPage, tags=['incidents'])
def list_incidents(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0), severity: Severity | None = None, status: InvestigationStatus | None = None, db: Session = Depends(get_db), user: User = Depends(authorized_user)):
    return incidents.list_incidents(db, user.id, limit, offset, severity, status)


@router.get('/incidents/{incident_id}', response_model=IncidentResponse, tags=['incidents'])
def get_incident(incident_id: UUID, db: Session = Depends(get_db), user: User = Depends(authorized_user)):
    return incidents.get_incident(db, user.id, incident_id)


@router.get('/health', response_model=HealthResponse, tags=['health'])
def health(db: Session = Depends(get_db)):
    try:
        db.execute(text('SELECT 1'))
    except SQLAlchemyError:
        raise HTTPException(503, 'Database unavailable') from None
    return HealthResponse()
