"""A fake Immich machine learning that records raw requests, and a caller for the service in front of it."""

import asyncio
import contextlib

import aiohttp

from hu_search.config import Settings
from hu_search.proxy import keep, make_runner

OK = b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 11\r\n\r\n{"clip":[]}'


class FakeML:
    """``reply``: raw bytes to answer with, or None to accept and never answer."""

    def __init__(self, reply: bytes | None = OK, reads: bool = True):
        self.reply = reply
        self.reads = reads  # False: accept and read nothing, as a frozen process does
        self.requests = []  # (head, body)
        self.received = 0  # body bytes so far
        self.gone = asyncio.Event()  # the service closed a connection that was never answered

    async def handle(self, reader, writer):
        try:
            if not self.reads:
                await asyncio.Event().wait()
            head = await reader.readuntil(b'\r\n\r\n')
            body = await self.body(head, reader)
            self.requests.append((head, body))
            if self.reply is None:
                await reader.read()
                self.gone.set()
            else:
                writer.write(self.reply)
                await writer.drain()
        finally:
            writer.close()

    async def body(self, head, reader):
        length = header(head, 'content-length')
        body = bytearray()
        if length is None:  # chunked
            while size := int(await reader.readline(), 16):
                body += await reader.readexactly(size)
                self.received = len(body)
                await reader.readexactly(2)
            await reader.readexactly(2)
            return bytes(body)
        while len(body) < int(length):
            chunk = await reader.read(int(length) - len(body))
            if not chunk:
                break
            body += chunk
            self.received = len(body)
        return bytes(body)


def header(head: bytes, name: str) -> str | None:
    for line in head.decode('latin-1').split('\r\n')[1:]:
        key, _, value = line.partition(':')
        if key.lower() == name:
            return value.strip()
    return None


@contextlib.asynccontextmanager
async def listening(fake: FakeML):
    server = await asyncio.start_server(fake.handle, '127.0.0.1', 0)
    try:
        yield f'http://127.0.0.1:{server.sockets[0].getsockname()[1]}'
    finally:
        server.close()
        server.close_clients()


@contextlib.asynccontextmanager
async def service(ml_url: str, rewrite=keep, **limits):
    """The service as it runs, with short limits. Yields (session, base URL)."""
    short = {'text_limit': 0.3, 'connect_limit': 0.3, 'search_limit': 0.5, 'photo_limit': 1.5} | limits
    runner = make_runner(Settings(ml_url=ml_url, **short), rewrite)
    await runner.setup()
    try:
        await aiohttp.web.TCPSite(runner, '127.0.0.1', 0).start()
        url = f'http://127.0.0.1:{runner.addresses[0][1]}'
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), auto_decompress=False) as s:
            yield s, url
    finally:
        await runner.cleanup()


def form(boundary: str = 'b0undary', **parts: bytes) -> tuple[bytes, dict]:
    """A multipart body laid out like the one Node's fetch sends, and its headers."""
    body = bytearray()
    for name, value in parts.items():
        filename = '; filename="blob"\r\nContent-Type: application/octet-stream' if name == 'image' else ''
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"{filename}\r\n\r\n'.encode()
        body += value + b'\r\n'
    body += f'--{boundary}--\r\n'.encode()
    return bytes(body), {'Content-Type': f'multipart/form-data; boundary={boundary}'}


ENTRIES = b'{"clip":{"textual":{"modelName":"some-model","options":{"language":"hu"}}}}'
SEARCH = form(entries=ENTRIES, text='kutya a hóban'.encode())
