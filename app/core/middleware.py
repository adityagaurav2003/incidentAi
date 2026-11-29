"""Small single-process request safeguards; no external queue/cache required."""
from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from starlette.responses import JSONResponse

from app.core.config import get_settings


class RequestSafeguards:
    def __init__(self, app):
        self.app = app
        self.attempts = defaultdict(deque)
        self.lock = Lock()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope.get('path', '')
        auth = path.startswith('/api/v1/auth/')
        if auth and scope['method'] == 'POST':
            now = monotonic()
            address = (scope.get('client') or ('unknown',))[0]
            with self.lock:
                # Bound the table and prune inactive clients to avoid unbounded memory use.
                stale = [key for key, times in self.attempts.items() if not times or times[-1] <= now - 60]
                for key in stale:
                    del self.attempts[key]
                attempts = self.attempts[address]
                while attempts and attempts[0] <= now - 60:
                    attempts.popleft()
                blocked = len(attempts) >= get_settings().auth_requests_per_minute or len(self.attempts) > 10000
                if not blocked:
                    attempts.append(now)
            if blocked:
                return await JSONResponse({'error': {'code': 'rate_limit', 'message': 'Too many authentication requests; retry in one minute'}}, status_code=429, headers={'Retry-After': '60'})(scope, receive, send)
        if scope['method'] in {'POST', 'PUT', 'PATCH'}:
            limit = 16_384 if auth else 6 * 1024 * 1024
            body = bytearray()
            while True:
                event = await receive()
                if event['type'] == 'http.disconnect':
                    return
                body.extend(event.get('body', b''))
                if len(body) > limit:
                    return await JSONResponse({'error': {'code': 'body_too_large', 'message': 'Request body exceeds the allowed size'}}, status_code=413)(scope, receive, send)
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
                headers += [(b'x-content-type-options', b'nosniff'), (b'x-frame-options', b'DENY'), (b'referrer-policy', b'no-referrer'), (b'cache-control', b'no-store')]
                if path == '/' or path.startswith('/static/'):
                    headers.append((b'content-security-policy', b"default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"))
                message['headers'] = headers
            await send(message)
        await self.app(scope, receive, secure_send)
