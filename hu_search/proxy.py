"""The two endpoints Immich uses, in front of the real Immich machine learning service (ADR-0002).

Every wait has a limit. Images and answers are passed on byte for byte. Logs never contain request content.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from email.parser import BytesParser
from email.policy import HTTP

import aiohttp
from aiohttp import web

from hu_search.config import Settings

SEARCH_MAX_BYTES = 64 * 1024  # ADR-0002 point 2: a larger request is never a search
HOP_BY_HOP = frozenset(
    {
        'connection',
        'content-length',
        'expect',
        'host',
        'keep-alive',
        'proxy-authenticate',
        'proxy-authorization',
        'proxy-connection',
        'te',
        'trailer',
        'transfer-encoding',
        'upgrade',
    }
)
# aiohttp must not add headers the caller did not send
NOT_ADDED = ('Accept', 'Accept-Encoding', 'Content-Type', 'User-Agent')

log = logging.getLogger('hu_search')

# (body, content type) of a search -> what to forward. S5: a stub. S6: language, translation, new form.
Rewrite = Callable[[bytes, str], Awaitable[tuple[bytes, str]]]


async def keep(body: bytes, content_type: str) -> tuple[bytes, str]:
    return body, content_type


def is_search(body: bytes, content_type: str) -> bool:
    """A form with ``text`` and no ``image``. A request that cannot be read is not one (SF1)."""
    try:
        head = b'Content-Type: ' + content_type.encode('latin-1', 'replace') + b'\r\n\r\n'
        message = BytesParser(policy=HTTP).parsebytes(head + body)
        if not message.is_multipart():
            return False
        names = {part.get_param('name', header='content-disposition') for part in message.iter_parts()}
    except Exception as failure:
        log.warning('unreadable form (%s), forwarded as it is', type(failure).__name__)
        return False
    return 'text' in names and 'image' not in names


async def read_start(content: aiohttp.StreamReader) -> tuple[bytes, bool]:
    """The first bytes of a request, and whether that is all of it."""
    start = bytearray()
    while len(start) <= SEARCH_MAX_BYTES:
        chunk = await content.readany()
        if not chunk:
            return bytes(start), True
        start += chunk
    return bytes(start), False


async def rest_after(start: bytes, content: aiohttp.StreamReader) -> AsyncIterator[bytes]:
    yield start
    async for chunk in content.iter_any():
        yield chunk


def end_to_end(headers) -> list[tuple[str, str]]:
    return [(name, value) for name, value in headers.items() if name.lower() not in HOP_BY_HOP]


def answer(status: int, body: bytes = b'', headers=None) -> web.Response:
    response = web.Response(status=status, body=body, headers=headers)
    response.force_close()  # ADR-0002: connections are not reused
    return response


def error(status: int, reason: str) -> web.Response:
    log.warning('%s %s', status, reason)
    return answer(status, reason.encode(), {'Content-Type': 'text/plain; charset=utf-8'})


class Proxy:
    def __init__(self, settings: Settings, rewrite: Rewrite):
        self.settings = settings
        self.rewrite = rewrite
        self.predict_url = settings.ml_url.rstrip('/') + '/predict'

    async def session(self, app: web.Application) -> AsyncIterator[None]:
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=0, force_close=True),
            # the total limit depends on the request and is set around each call
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=self.settings.connect_limit),
            auto_decompress=False,
            trust_env=False,  # proxy variables are ignored (SF4)
            cookie_jar=aiohttp.DummyCookieJar(),
        ) as self.client:
            yield

    async def ping(self, request: web.Request) -> web.Response:
        return answer(200, b'pong', {'Content-Type': 'text/plain; charset=utf-8'})

    async def predict(self, request: web.Request) -> web.Response:
        try:
            async with asyncio.timeout(self.settings.photo_limit):
                start, whole = await read_start(request.content)
        except TimeoutError:
            return error(408, 'the request did not arrive in time')

        headers = end_to_end(request.headers)
        limit = self.settings.photo_limit
        if whole:
            data = start
            content_type = request.headers.get('Content-Type', '')
            if is_search(start, content_type):
                limit = self.settings.search_limit
                data, new_type = await self.rewritten(start, content_type)
                if new_type != content_type:
                    headers = [(n, v) for n, v in headers if n.lower() != 'content-type']
                    headers.append(('Content-Type', new_type))
        else:
            data = rest_after(start, request.content)
            if request.content_length is not None:
                headers.append(('Content-Length', str(request.content_length)))
        return await self.forward(data, headers, request.query_string, limit)

    async def rewritten(self, body: bytes, content_type: str) -> tuple[bytes, str]:
        """Any failure in text handling forwards the original (SF1)."""
        try:
            async with asyncio.timeout(self.settings.text_limit):
                return await self.rewrite(body, content_type)
        except Exception as failure:
            # the type only: a message could quote the search text
            log.warning('text handling failed (%s), original forwarded', type(failure).__name__)
            return body, content_type

    async def forward(self, data, headers, query: str, limit: float) -> web.Response:
        url = self.predict_url + (f'?{query}' if query else '')
        try:
            async with (
                asyncio.timeout(limit),
                self.client.post(
                    url, data=data, headers=headers, skip_auto_headers=NOT_ADDED, allow_redirects=False
                ) as upstream,
            ):
                if 300 <= upstream.status < 400:
                    # passed on, the caller would follow it to another address
                    return error(502, 'Immich ML answered with a redirect')
                body = await upstream.read()
                return answer(upstream.status, body, end_to_end(upstream.headers))
        except aiohttp.ConnectionTimeoutError:
            return error(502, 'cannot connect to Immich ML in time')
        except TimeoutError:
            return error(504, 'Immich ML did not answer in time')
        except (aiohttp.ClientError, OSError) as failure:
            return error(502, f'Immich ML failed ({type(failure).__name__})')


def make_runner(settings: Settings, rewrite: Rewrite = keep) -> web.AppRunner:
    proxy = Proxy(settings, rewrite)
    app = web.Application()
    app.cleanup_ctx.append(proxy.session)
    app.router.add_get('/ping', proxy.ping)
    app.router.add_post('/predict', proxy.predict)
    return web.AppRunner(
        app,
        access_log=None,
        auto_decompress=False,  # a compressed body is passed on as it is
        handler_cancellation=True,  # caller gone: stop waiting for Immich ML
        shutdown_timeout=5,
    )
