import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.tracing import investigation_tracing
from app.ai.workflow import build_graph
from app.core.config import get_settings
from app.db.session import get_engine
from app.models import Incident, Investigation, User
from app.services.incidents import get_incident
from app.services.knowledge import retrieve
from app.services.web_search import search

logger = logging.getLogger(__name__)


def transition(item: Investigation, status: str, **metadata):
    item.status = status
    item.status_history = [*item.status_history, {'status': status, 'at': datetime.now(timezone.utc).isoformat(), **metadata}]


def owned(db: Session, owner_id: UUID, investigation_id: UUID, lock=False) -> Investigation:
    statement = select(Investigation).join(Incident).where(Investigation.id == investigation_id, Incident.owner_id == owner_id)
    if lock:
        statement = statement.with_for_update(of=Investigation)
    item = db.scalar(statement)
    if item is None:
        raise HTTPException(404, 'Investigation not found')
    return item


def enforce_quota(db: Session, owner_id: UUID):
    # Serialize all starts/revisions per user to prevent concurrent quota bypass.
    db.execute(select(User).where(User.id == owner_id).with_for_update())
    if not get_settings().auth_enabled and get_settings().demo_mode:
        return  # Free precomputed interview demos can be repeated without a daily cap.
    today = datetime.now(timezone.utc).date().isoformat()
    histories = db.scalars(select(Investigation.status_history).join(Incident).where(Incident.owner_id == owner_id)).all()
    count = sum(1 for history in histories for event in history if event['status'] == 'pending' and event['at'].startswith(today))
    if count >= get_settings().max_investigations_per_day:
        raise HTTPException(429, 'Daily investigation limit reached (5 per UTC day, including revisions)')


def start(db: Session, owner_id: UUID, incident_id: UUID, allow_external_search: bool) -> Investigation:
    get_incident(db, owner_id, incident_id)
    enforce_quota(db, owner_id)
    active = db.scalar(select(Investigation.id).where(Investigation.incident_id == incident_id, Investigation.status.in_(['pending', 'running', 'awaiting_review'])))
    if active:
        raise HTTPException(409, 'This incident already has an active investigation')
    item = Investigation(incident_id=incident_id, status_history=[])
    transition(item, 'pending', allow_external_search=allow_external_search)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def run(investigation_id: UUID, session_factory=None):
    """BackgroundTasks are in-process: a crash can leave pending/running work unfinished."""
    factory = session_factory or (lambda: Session(get_engine(), expire_on_commit=False))
    with factory() as db:
        item = db.scalar(select(Investigation).where(Investigation.id == investigation_id).with_for_update())
        if not item or item.status != 'pending':
            return
        incident = db.get(Incident, item.incident_id)
        consent = bool(item.status_history[-1].get('allow_external_search', False))
        feedback = item.status_history[-1].get('feedback', '')
        previous = item.report
        transition(item, 'running')
        db.commit()
        try:
            def save(report):
                item.report = report
                transition(item, 'awaiting_review')
                db.commit()
            graph = build_graph(lambda query: retrieve(db, query, incident.owner_id), save, search)
            with investigation_tracing(str(item.id)):
                graph.invoke({'logs': incident.logs, 'owner_id': str(incident.owner_id), 'investigation_id': str(item.id), 'allow_external_search': consent, 'previous_report': previous, 'feedback': feedback}, config={'recursion_limit': 16, 'run_name': 'IncidentAI investigation'})
        except Exception:
            db.rollback()
            item = db.get(Investigation, investigation_id)
            transition(item, 'failed', error='Investigation failed. Check provider configuration and retry with a new investigation.')
            db.commit()
            logger.warning('Investigation failed: %s', investigation_id)
