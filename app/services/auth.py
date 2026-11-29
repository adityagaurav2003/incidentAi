import secrets

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_token, dummy_hash, password_hasher
from app.models import User
from app.schemas.api import LoginRequest, RegisterRequest, TokenResponse


def register(db: Session, data: RegisterRequest) -> User:
    expected = get_settings().registration_invite_code.get_secret_value()
    if not secrets.compare_digest(data.invite_code.encode(), expected.encode()):
        raise HTTPException(403, 'Invalid invitation code')
    user = User(email=str(data.email).lower(), password_hash=password_hasher.hash(data.password), role='user')
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Email already registered') from None
    db.refresh(user)
    return user


def login(db: Session, data: LoginRequest) -> TokenResponse:
    user = db.scalar(select(User).where(User.email == str(data.email).lower()))
    valid = password_hasher.verify(data.password, user.password_hash if user else dummy_hash)
    if user is None or not valid:
        raise HTTPException(401, 'Invalid email or password', headers={'WWW-Authenticate': 'Bearer'})
    return TokenResponse(access_token=create_token(user.id), expires_in=get_settings().access_token_expire_minutes * 60)
