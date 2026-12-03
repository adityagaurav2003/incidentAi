from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.api.routes import router
from app.api.investigations import router as investigation_router
from app.api.ocr import router as ocr_router
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.core.middleware import RequestSafeguards
from app.db.session import get_engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()  # Fail fast on missing secrets; migrations are an explicit operation.
    yield
    get_engine().dispose()


static_dir = Path(__file__).parent / 'static'


def dashboard():
    return FileResponse(static_dir / 'index.html')


def public_config():
    settings = get_settings()
    return {'tracing_enabled': settings.langsmith_tracing and bool(settings.langsmith_api_key.get_secret_value()), 'web_search_enabled': settings.web_search_enabled, 'daily_limit': settings.max_investigations_per_day}


def create_app() -> FastAPI:
    application = FastAPI(title='IncidentAI', version='1.0.0', lifespan=lifespan)
    install_error_handlers(application)
    application.add_middleware(RequestSafeguards)
    application.include_router(router)
    application.include_router(investigation_router)
    application.include_router(ocr_router)
    application.mount('/static', StaticFiles(directory=static_dir), name='static')
    application.add_api_route('/', dashboard, include_in_schema=False)
    application.add_api_route('/api/v1/config', public_config, tags=['configuration'])

    return application


app = create_app()
