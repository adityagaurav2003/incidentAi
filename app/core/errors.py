import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI):
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, headers=exc.headers, content={'error': {'code': f'http_{exc.status_code}', 'message': str(exc.detail)}})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo submitted passwords, invite codes, or incident logs.
        details = [{'field': '.'.join(map(str, e['loc'])), 'message': e['msg'], 'type': e['type']} for e in exc.errors()]
        return JSONResponse(status_code=422, content={'error': {'code': 'validation_error', 'message': 'Request validation failed', 'details': details}})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        # Exception messages can include SQL parameters containing private logs.
        logger.error('Unhandled application error: %s', type(exc).__name__)
        return JSONResponse(status_code=500, content={'error': {'code': 'internal_error', 'message': 'An unexpected error occurred'}})
