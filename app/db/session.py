from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True, connect_args={'connect_timeout': 5})


def get_db():
    factory = sessionmaker(bind=get_engine(), class_=Session, expire_on_commit=False)
    with factory() as session:
        yield session
