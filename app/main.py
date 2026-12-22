import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api import router
from app.config import get_settings
from app.db import get_engine
from app.middleware import RequestSafeguards, install_error_handlers
from app.services.investigations import recover_stale


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # Fail fast on missing secrets; migrations are an explicit operation.
    try:
        # Investigations orphaned by a previous crash/restart would otherwise block their incident forever.
        with Session(get_engine(), expire_on_commit=False) as db:
            recover_stale(db)
    except SQLAlchemyError:
        logging.getLogger(__name__).warning('Stale investigation recovery skipped: database unavailable', exc_info=True)
    yield
    get_engine().dispose()


static_dir = Path(__file__).parent / 'static'


def dashboard():
    return FileResponse(static_dir / 'index.html')


def public_config():
    settings = get_settings()
    return {
        'tracing_enabled': settings.langsmith_tracing and bool(settings.langsmith_api_key.get_secret_value()),
        'web_search_enabled': settings.web_search_enabled,
    }


def create_app() -> FastAPI:
    application = FastAPI(title='IncidentAI', version='1.0.0', lifespan=lifespan)
    install_error_handlers(application)
    application.add_middleware(RequestSafeguards)
    application.include_router(router)
    application.mount('/static', StaticFiles(directory=static_dir), name='static')
    application.add_api_route('/', dashboard, include_in_schema=False)
    application.add_api_route('/api/v1/config', public_config, tags=['configuration'])
    return application


app = create_app()
