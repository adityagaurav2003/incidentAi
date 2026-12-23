import logging
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.tracing import investigation_tracing
from app.ai.workflow import build_graph
from app.config import get_settings
from app.db import get_engine
from app.models import Incident, Investigation, ReviewDecision
from app.schemas import ReviewRequest
from app.services.incidents import get_incident
from app.services.knowledge import index_investigation, retrieve
from app.services.web_search import search

logger = logging.getLogger(__name__)

IN_FLIGHT = ('pending', 'running')
ACTIVE = (*IN_FLIGHT, 'awaiting_review')
INTERRUPTED = 'Investigation was interrupted (server restart or timeout). Start a new investigation to retry.'


class InvestigationAbandoned(Exception):
    """The row left 'running' (e.g. recovered as stale) while the worker was still busy."""


def transition(item: Investigation, status: str, **metadata):
    item.status = status
    item.status_history = [
        *item.status_history,
        {'status': status, 'at': datetime.now(timezone.utc).isoformat(), **metadata},
    ]


def get_investigation(db: Session, investigation_id: UUID, lock=False) -> Investigation:
    statement = select(Investigation).where(Investigation.id == investigation_id)
    if lock:
        statement = statement.with_for_update(of=Investigation)
    item = db.scalar(statement)
    if item is None:
        raise HTTPException(404, 'Investigation not found')
    return item


def recover_stale(db: Session, incident_id: UUID | None = None, investigation_id: UUID | None = None) -> int:
    """Fail pending/running investigations whose worker is gone.

    Work runs in-process, so a restart or crash leaves rows stuck in flight and
    the incident blocked by the 'one active investigation' rule. Anything in
    flight longer than the stale threshold cannot still be making progress (every
    provider call is bounded by timeouts), so it is marked failed and can be retried.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=get_settings().investigation_stale_after_minutes)
    statement = select(Investigation).where(Investigation.status.in_(IN_FLIGHT), Investigation.updated_at < cutoff)
    if incident_id:
        statement = statement.where(Investigation.incident_id == incident_id)
    if investigation_id:
        statement = statement.where(Investigation.id == investigation_id)
    stale = db.scalars(statement.with_for_update(skip_locked=True)).all()
    for item in stale:
        transition(item, 'failed', error=INTERRUPTED, error_code='interrupted')
        logger.warning(
            'Recovered stale investigation %s (was %s since %s)',
            item.id,
            item.status_history[-2]['status'],
            item.updated_at,
        )
    if stale:
        db.commit()
    return len(stale)


def start(db: Session, incident_id: UUID, allow_external_search: bool) -> Investigation:
    get_incident(db, incident_id)
    recover_stale(db, incident_id=incident_id)
    active = db.scalar(
        select(Investigation.id).where(Investigation.incident_id == incident_id, Investigation.status.in_(ACTIVE))
    )
    if active:
        raise HTTPException(409, 'This incident already has an active investigation')
    item = Investigation(incident_id=incident_id, status_history=[])
    transition(item, 'pending', allow_external_search=allow_external_search)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def describe_failure(error: Exception) -> tuple[str, str]:
    """Map an exception to a stable code and a user-safe message (no provider text or secrets)."""
    name = type(error).__name__
    text = str(error)
    if name in {'AuthenticationError', 'PermissionDeniedError'}:
        return 'provider_auth', 'The AI provider rejected the API key. Check OPENAI_API_KEY and retry.'
    if name == 'LengthFinishReasonError':
        return (
            'output_too_long',
            'The report exceeded MAX_OUTPUT_TOKENS before it was complete. Increase MAX_OUTPUT_TOKENS (e.g. 2500) and retry.',
        )
    if name == 'RateLimitError':
        return 'provider_rate_limit', 'The AI provider rate limit or billing quota was reached. Wait and retry.'
    if name in {'APITimeoutError', 'Timeout', 'ReadTimeout', 'ConnectTimeout', 'TimeoutError'}:
        return 'provider_timeout', 'The AI provider did not respond in time. Retry with a new investigation.'
    if name in {'APIConnectionError', 'ConnectError', 'ConnectionError'}:
        return 'provider_unreachable', 'The AI provider could not be reached. Check network access and retry.'
    if name in {'NotFoundError', 'BadRequestError'}:
        return 'provider_request', 'The AI provider rejected the request. Check CHAT_MODEL / EMBEDDING_MODEL settings.'
    if 'not configured' in text or 'API key is required' in text:
        return 'not_configured', 'OpenAI is not configured. Set OPENAI_API_KEY and retry.'
    if 'invalid structured output' in text:
        return 'invalid_model_output', 'The model returned an invalid report twice. Retry with a new investigation.'
    if name in {'OperationalError', 'DBAPIError', 'InterfaceError'}:
        return 'database', 'A database error interrupted the investigation. Retry with a new investigation.'
    return 'internal', 'Investigation failed unexpectedly. Check the server logs for this investigation ID and retry.'


def run(investigation_id: UUID, session_factory=None):
    """BackgroundTasks are in-process; recover_stale() cleans up after a crash."""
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
                db.refresh(item, with_for_update=True)
                if item.status != 'running':
                    raise InvestigationAbandoned(item.status)
                item.report = report
                transition(item, 'awaiting_review')
                index_investigation(db, incident, item)
                db.commit()

            graph = build_graph(lambda query: retrieve(db, query), save, search)
            with investigation_tracing(str(item.id)):
                graph.invoke(
                    {
                        'incident': {
                            'title': incident.title,
                            'service': incident.service,
                            'severity': incident.severity,
                            'description': incident.description or '',
                        },
                        'logs': incident.logs,
                        'investigation_id': str(item.id),
                        'allow_external_search': consent,
                        'previous_report': previous,
                        'feedback': feedback,
                    },
                    config={'recursion_limit': 16, 'run_name': 'IncidentAI investigation'},
                )
        except InvestigationAbandoned as abandoned:
            db.rollback()
            logger.warning(
                'Investigation %s finished after it was marked %s; result discarded', investigation_id, abandoned
            )
        except Exception as error:
            db.rollback()
            code, message = describe_failure(error)
            # Full traceback goes to server logs only; the stored message is user-safe.
            logger.exception('Investigation %s failed [%s]', investigation_id, code)
            item = db.get(Investigation, investigation_id)
            if item is not None and item.status == 'running':
                transition(item, 'failed', error=message, error_code=code, error_type=type(error).__name__)
                db.commit()


def review(db: Session, investigation_id: UUID, request: ReviewRequest):
    item = get_investigation(db, investigation_id, lock=True)
    if item.status != 'awaiting_review':
        raise HTTPException(409, 'Only reports awaiting review can be reviewed')
    if request.decision == 'request_revision':
        if item.revision_count >= 2:
            raise HTTPException(409, 'Maximum of two revisions reached')
        if not request.notes.strip():
            raise HTTPException(422, 'Reviewer notes are required for a revision')
        item.revision_count += 1
        # External search requires explicit consent on the original start request.
        consent = bool(item.status_history[0].get('allow_external_search', False))
        transition(item, 'pending', feedback=request.notes, allow_external_search=consent)
    elif request.decision == 'approve':
        incident = db.get(Incident, item.incident_id)
        transition(item, 'approved')
        try:
            index_investigation(db, incident, item)
        except Exception:
            db.rollback()
            raise HTTPException(503, 'Could not index the report. Approval was not saved; retry later.') from None
    else:
        transition(item, 'rejected')
    db.add(ReviewDecision(investigation_id=item.id, decision=request.decision, notes=request.notes))
    db.commit()
    db.refresh(item)
    return item
