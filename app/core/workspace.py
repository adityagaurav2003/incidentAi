"""Stable owner for the single shared workspace; no accounts or credentials."""
from uuid import UUID

from fastapi import Depends
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import User

WORKSPACE_USER_ID = UUID('00000000-0000-4000-8000-000000000001')


def workspace_user(db: Session = Depends(get_db)) -> User:
    user = db.get(User, WORKSPACE_USER_ID)
    if user is None:
        db.execute(insert(User).values(id=WORKSPACE_USER_ID).on_conflict_do_nothing(index_elements=['id']))
        db.commit()
        user = db.get(User, WORKSPACE_USER_ID)
    return user
