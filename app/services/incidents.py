from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Incident, Investigation
from app.schemas.api import IncidentCreate, IncidentPage, InvestigationStatus, Severity


def create_incident(db: Session, owner_id: UUID, data: IncidentCreate) -> Incident:
    incident = Incident(owner_id=owner_id, **data.model_dump())
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident


def get_incident(db: Session, owner_id: UUID, incident_id: UUID) -> Incident:
    incident = db.scalar(select(Incident).where(Incident.id == incident_id, Incident.owner_id == owner_id))
    if incident is None:
        raise HTTPException(404, 'Incident not found')
    return incident


def delete_incident(db: Session, owner_id: UUID, incident_id: UUID) -> None:
    incident = get_incident(db, owner_id, incident_id)
    db.delete(incident)
    db.commit()


def list_incidents(db: Session, owner_id: UUID, limit: int, offset: int, severity: Severity | None, status: InvestigationStatus | None) -> IncidentPage:
    filters = [Incident.owner_id == owner_id]
    if severity:
        filters.append(Incident.severity == severity)
    if status:
        # EXISTS avoids duplicate incidents when several investigations match.
        filters.append(select(Investigation.id).where(Investigation.incident_id == Incident.id, Investigation.status == status).exists())
    total = db.scalar(select(func.count()).select_from(Incident).where(*filters))
    items = db.scalars(select(Incident).where(*filters).order_by(Incident.created_at.desc(), Incident.id.desc()).limit(limit).offset(offset)).all()
    return IncidentPage(items=items, total=total, limit=limit, offset=offset)
