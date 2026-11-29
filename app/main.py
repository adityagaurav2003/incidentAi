from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.openapi.utils import get_openapi
from pathlib import Path

from app.api.routes import router, auth_router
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
    unlimited_demo = settings.demo_mode and not settings.auth_enabled
    return {'auth_enabled': settings.auth_enabled, 'demo_mode': settings.demo_mode, 'web_search_enabled': settings.web_search_enabled and not settings.demo_mode, 'daily_limit': None if unlimited_demo else settings.max_investigations_per_day}


def create_app() -> FastAPI:
    application = FastAPI(title='IncidentAI', version='1.0.0', lifespan=lifespan)
    install_error_handlers(application)
    application.add_middleware(RequestSafeguards)
    application.include_router(router)
    application.include_router(investigation_router)
    application.include_router(ocr_router)
    if get_settings().auth_enabled:
        application.include_router(auth_router)
    application.mount('/static', StaticFiles(directory=static_dir), name='static')
    application.add_api_route('/', dashboard, include_in_schema=False)
    application.add_api_route('/api/v1/config', public_config, tags=['configuration'])

    def openapi():
        if application.openapi_schema is None:
            schema = get_openapi(title=application.title, version=application.version, routes=application.routes)
            if not get_settings().auth_enabled:
                schema.get('components', {}).pop('securitySchemes', None)
                for path in schema['paths'].values():
                    for operation in path.values():
                        operation.pop('security', None)
            application.openapi_schema = schema
        return application.openapi_schema
    application.openapi = openapi
    return application


app = create_app()
