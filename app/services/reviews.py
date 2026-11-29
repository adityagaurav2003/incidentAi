import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import Incident, ReviewDecision
from app.schemas.investigation import ReviewRequest
from app.services.investigations import enforce_quota, owned, transition
from app.services.knowledge import ingest


def review(db: Session, owner_id: UUID, investigation_id: UUID, request: ReviewRequest):
    item = owned(db, owner_id, investigation_id, lock=True)
    if item.status != 'awaiting_review':
        raise HTTPException(409, 'Only reports awaiting review can be reviewed')
    if request.decision == 'request_revision':
        if item.revision_count >= 2:
            raise HTTPException(409, 'Maximum of two revisions reached')
        if not request.notes.strip():
            raise HTTPException(422, 'Reviewer notes are required for a revision')
        enforce_quota(db, owner_id)
        item.revision_count += 1
        # External search requires explicit consent on the original start request.
        consent = bool(item.status_history[0].get('allow_external_search', False))
        transition(item, 'pending', feedback=request.notes, allow_external_search=consent)
    elif request.decision == 'approve':
        incident = db.get(Incident, item.incident_id)
        transition(item, 'approved')
        try:
            prefix = 'demo-incident' if item.report.get('mode') == 'demo' else 'incident'
            ingest(db, incident.title, f'{prefix}:{incident.id}:investigation:{item.id}', f'Approved investigation for {incident.service}: {incident.title}\n' + json.dumps(item.report, ensure_ascii=False), owner_id, incident.id)
        except Exception:
            db.rollback()
            raise HTTPException(503, 'Could not index the report. Approval was not saved; retry later.') from None
    else:
        transition(item, 'rejected')
    db.add(ReviewDecision(investigation_id=item.id, reviewer_id=owner_id, decision=request.decision, notes=request.notes))
    db.commit()
    db.refresh(item)
    return item
