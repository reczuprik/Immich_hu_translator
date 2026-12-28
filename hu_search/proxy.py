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
from hu_search.form import replaced, text_span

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

# (body, content type) of a search -> the body to forward
Rewrite = Callable[[bytes, str], Awaitable[bytes]]


async def keep(body: bytes, content_type: str) -> bytes:
    return body


def translated_by(translate: Callable[[str], Awaitable[str | None]]) -> Rewrite:
    """``translate`` gives the English text, or None to leave the search as it is."""

    async def rewrite(body: bytes, content_type: str) -> bytes:
        span = text_span(body, content_type)
        english = await translate(body[slice(*span)].decode())
        # the outcome only: it shows searches arrive, and the text is private
        log.info('search: %s', 'left as typed' if english is None else 'translated')
        return body if english is None else replaced(body, span, english)

    return rewrite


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
                data = await self.rewritten(start, content_type)
        else:
            data = rest_after(start, request.content)
            if request.content_length is not None:
                headers.append(('Content-Length', str(request.content_length)))
        return await self.forward(data, headers, request.query_string, limit)

    async def rewritten(self, body: bytes, content_type: str) -> bytes:
        """Any failure in text handling forwards the original (SF1)."""
        try:
            async with asyncio.timeout(self.settings.text_limit):
                return await self.rewrite(body, content_type)
        except Exception as failure:
            # the type only: a message could quote the search text
            log.warning('text handling failed (%s), original forwarded', type(failure).__name__)
            return body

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
