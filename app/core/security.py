from datetime import datetime, timedelta, timezone
from uuid import UUID
import secrets

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from app.core.config import get_settings
from app.db.session import get_db
from app.models import User

password_hasher = PasswordHash.recommended()
dummy_hash = password_hasher.hash('dummy-login-timing-comparison')
bearer = HTTPBearer(auto_error=False)
WORKSPACE_USER_ID = UUID('00000000-0000-4000-8000-000000000001')


def workspace_user(db: Session) -> User:
    """One stable internal owner keeps existing FK/history services working."""
    user = db.get(User, WORKSPACE_USER_ID)
    if user is None:
        db.execute(insert(User).values(
            id=WORKSPACE_USER_ID, email='workspace@incidentai.local', role='user',
            password_hash=password_hasher.hash(secrets.token_urlsafe(48)),
        ).on_conflict_do_nothing(index_elements=['id']))
        db.commit()
        user = db.get(User, WORKSPACE_USER_ID)
    return user


def create_token(user_id: UUID) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode({
        'sub': str(user_id), 'iat': now,
        'exp': now + timedelta(minutes=settings.access_token_expire_minutes),
        'iss': 'incidentai', 'aud': 'incidentai-api',
    }, settings.jwt_secret.get_secret_value(), algorithm='HS256')


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not get_settings().auth_enabled:
        return workspace_user(db)
    unauthorized = HTTPException(401, 'Invalid or expired authentication token', headers={'WWW-Authenticate': 'Bearer'})
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials, get_settings().jwt_secret.get_secret_value(),
            algorithms=['HS256'], issuer='incidentai', audience='incidentai-api',
            options={'require': ['sub', 'exp', 'iat', 'iss', 'aud']},
        )
        user_id = UUID(payload['sub'])
    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise unauthorized from None
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user


def require_role(*roles: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, 'Insufficient permissions')
        return user
    return dependency
