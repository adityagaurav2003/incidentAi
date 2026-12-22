"""Error handlers and request safeguards (body size limit, security headers)."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


def install_error_handlers(app: FastAPI):
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={'error': {'code': f'http_{exc.status_code}', 'message': str(exc.detail)}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Never echo submitted incident logs.
        details = [
            {'field': '.'.join(map(str, e['loc'])), 'message': e['msg'], 'type': e['type']} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={'error': {'code': 'validation_error', 'message': 'Request validation failed', 'details': details}},
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        # Exception messages can include SQL parameters containing private logs.
        logger.error('Unhandled application error: %s', type(exc).__name__)
        return JSONResponse(
            status_code=500, content={'error': {'code': 'internal_error', 'message': 'An unexpected error occurred'}}
        )


class RequestSafeguards:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope.get('path', '')
        if scope['method'] in {'POST', 'PUT', 'PATCH'}:
            limit = 6 * 1024 * 1024
            body = bytearray()
            while True:
                event = await receive()
                if event['type'] == 'http.disconnect':
                    return
                body.extend(event.get('body', b''))
                if len(body) > limit:
                    return await JSONResponse(
                        {'error': {'code': 'body_too_large', 'message': 'Request body exceeds the allowed size'}},
                        status_code=413,
                    )(scope, receive, send)
                if not event.get('more_body'):
                    break
            delivered = False
            original_receive = receive

            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
                return await original_receive()

            receive = replay

        async def secure_send(message):
            if message['type'] == 'http.response.start':
                headers = list(message.get('headers', []))
                headers += [
                    (b'x-content-type-options', b'nosniff'),
                    (b'x-frame-options', b'DENY'),
                    (b'referrer-policy', b'no-referrer'),
                    (b'cache-control', b'no-store'),
                ]
                if path == '/' or path.startswith('/static/'):
                    headers.append(
                        (
                            b'content-security-policy',
                            b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
                        )
                    )
                message['headers'] = headers
            await send(message)

        await self.app(scope, receive, secure_send)
