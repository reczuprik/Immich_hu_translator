import asyncio
import gzip
import random

import aiohappyeyeballs
import pytest
from fake_ml import ENTRIES, OK, SEARCH, FakeML, form, header, listening, service

PHOTO = form(entries=ENTRIES, image=random.Random(1).randbytes(12 * 1024 * 1024))
SMALL_PHOTO = form(entries=ENTRIES, image=bytes(range(256)) * 100)


async def post(session, url, request):
    body, headers = request
    async with session.post(url + '/predict', data=body, headers=headers) as response:
        return response.status, await response.read(), response.headers


async def ping(session, url):
    async with asyncio.timeout(2):  # what Immich allows
        async with session.get(url + '/ping') as response:
            return response.status, await response.text()


@pytest.mark.req('SF2')
@pytest.mark.parametrize(
    'request_', [SEARCH, SMALL_PHOTO, PHOTO], ids=['search', 'small photo', '12 MB photo']
)
def test_request_arrives_byte_for_byte(request_):
    async def run():
        fake = FakeML()
        async with listening(fake) as ml, service(ml) as (session, url):
            status, body, _ = await post(session, url, request_)
        ((head, received),) = fake.requests
        assert received == request_[0]
        assert header(head, 'content-type') == request_[1]['Content-Type']
        assert header(head, 'content-length') == str(len(request_[0]))
        assert (status, body) == (200, b'{"clip":[]}')

    asyncio.run(run())


@pytest.mark.req('SF2')
def test_compressed_bodies_are_left_compressed_both_ways():
    packed = gzip.compress(b'some faces ' * 100)
    reply = b'HTTP/1.1 200 OK\r\nContent-Encoding: gzip\r\nContent-Length: %d\r\n\r\n%s' % (
        len(packed),
        packed,
    )

    async def run():
        fake = FakeML(reply)
        async with listening(fake) as ml, service(ml) as (session, url):
            sent = gzip.compress(SMALL_PHOTO[0])
            status, body, headers = await post(
                session, url, (sent, SMALL_PHOTO[1] | {'Content-Encoding': 'gzip'})
            )
        assert fake.requests[0][1] == sent
        assert (status, body, headers['Content-Encoding']) == (200, packed, 'gzip')

    asyncio.run(run())


@pytest.mark.req('SF2')
def test_large_request_is_streamed_not_collected():
    body, headers = PHOTO
    half = len(body) // 2

    async def run():
        fake = FakeML()

        async def in_two_halves():
            yield body[:half]
            async with asyncio.timeout(3):  # the first half must reach Immich ML before the second is sent
                while fake.received < half // 2:
                    await asyncio.sleep(0.01)
            yield body[half:]

        async with listening(fake) as ml, service(ml, photo_limit=5) as (session, url):
            status, _, _ = await post(session, url, (in_two_halves(), headers))
        assert status == 200
        assert fake.requests[0][1] == body  # sent chunked by the caller, unchanged

    asyncio.run(run())


@pytest.mark.req('SF3', 'SF5')
@pytest.mark.parametrize(
    'request_', [SEARCH, SMALL_PHOTO, PHOTO], ids=['search', 'small photo', '12 MB photo']
)
def test_hanging_upstream_ends_in_504_and_ping_still_answers(request_):
    async def run():
        fake = FakeML(reply=None)
        async with listening(fake) as ml, service(ml) as (session, url):
            waiting = asyncio.create_task(post(session, url, request_))
            await asyncio.sleep(0.2)
            assert not waiting.done()
            assert await ping(session, url) == (200, 'pong')
            async with asyncio.timeout(4):
                status, _, _ = await waiting
        assert status == 504

    asyncio.run(run())


@pytest.mark.req('SF3', 'SF5')
@pytest.mark.parametrize('request_', [SEARCH, PHOTO], ids=['search', '12 MB photo'])
def test_upstream_that_reads_nothing_ends_in_504(request_):
    async def run():
        async with listening(FakeML(reads=False)) as ml, service(ml) as (session, url):
            waiting = asyncio.create_task(post(session, url, request_))
            await asyncio.sleep(0.2)
            assert await ping(session, url) == (200, 'pong')
            async with asyncio.timeout(4):
                status, _, _ = await waiting
        assert status == 504

    asyncio.run(run())


@pytest.mark.req('SF3')
def test_search_has_the_shorter_limit():
    async def run():
        fake = FakeML(reply=None)
        async with listening(fake) as ml, service(ml, search_limit=0.2, photo_limit=1.2) as (session, url):
            loop = asyncio.get_running_loop()
            start = loop.time()
            await post(session, url, SEARCH)
            search = loop.time() - start
            await post(session, url, SMALL_PHOTO)
            photo = loop.time() - start - search
        assert search < 0.8 < 1.1 < photo

    asyncio.run(run())


@pytest.mark.req('SF3', 'SF5')
@pytest.mark.parametrize('request_', [SEARCH, PHOTO], ids=['search', '12 MB photo'])
def test_refused_upstream_ends_in_502_at_once(request_):
    async def run():
        async with listening(FakeML()) as ml:
            pass  # closed again: nothing listens there now
        async with service(ml, photo_limit=5, search_limit=5) as (session, url):
            async with asyncio.timeout(2):
                status, _, _ = await post(session, url, request_)
            assert await ping(session, url) == (200, 'pong')
        assert status == 502

    asyncio.run(run())


@pytest.mark.req('SF3')
def test_connect_has_its_own_limit(monkeypatch):
    real = aiohappyeyeballs.start_connection

    async def never_for_the_fake(addr_infos, **kwargs):
        if addr_infos[0][4][1] == 9:
            await asyncio.Event().wait()
        return await real(addr_infos, **kwargs)

    monkeypatch.setattr('aiohttp.connector.aiohappyeyeballs.start_connection', never_for_the_fake)

    async def run():
        async with service('http://127.0.0.1:9', search_limit=5) as (session, url):
            async with asyncio.timeout(2):
                status, body, _ = await post(session, url, SEARCH)
        assert (status, body) == (502, b'cannot connect to Immich ML in time')

    asyncio.run(run())


@pytest.mark.req('SF2', 'SF3')
@pytest.mark.parametrize(
    ('reply', 'expected'),
    [
        (b'HTTP/1.1 500 Internal Server Error\r\nContent-Length: 4\r\n\r\noops', (500, b'oops')),
        (b'', (502, None)),
        (b'HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nhalf', (502, None)),
        (b'not http at all\r\n\r\n', (502, None)),
    ],
    ids=['error status', 'closed without answer', 'cut off', 'garbage'],
)
def test_failing_upstream(reply, expected):
    async def run():
        async with listening(FakeML(reply)) as ml, service(ml) as (session, url):
            status, body, _ = await post(session, url, SEARCH)
            assert await ping(session, url) == (200, 'pong')
        assert status == expected[0]
        assert expected[1] is None or body == expected[1]

    asyncio.run(run())


@pytest.mark.req('SF3')
def test_caller_that_never_finishes_the_request_is_answered():
    async def run():
        fake = FakeML()
        async with listening(fake) as ml, service(ml, photo_limit=0.3) as (_, url):
            reader, writer = await asyncio.open_connection('127.0.0.1', int(url.rsplit(':', 1)[1]))
            writer.write(b'POST /predict HTTP/1.1\r\nHost: x\r\nContent-Length: 100\r\n\r\nhalf')
            async with asyncio.timeout(3):
                status_line = await reader.readline()
            writer.close()
        assert b' 408 ' in status_line
        assert not fake.requests

    asyncio.run(run())


@pytest.mark.req('SF5')
@pytest.mark.parametrize('request_', [SEARCH, SMALL_PHOTO], ids=['search', 'photo'])
def test_caller_gone_stops_the_upstream_call(request_):
    async def run():
        fake = FakeML(reply=None)
        async with listening(fake) as ml, service(ml, search_limit=30, photo_limit=30) as (session, url):
            waiting = asyncio.create_task(post(session, url, request_))
            while not fake.requests:
                await asyncio.sleep(0.01)
            waiting.cancel()
            async with asyncio.timeout(2):
                await fake.gone.wait()
            assert await ping(session, url) == (200, 'pong')

    asyncio.run(run())


async def stuck(body, content_type):
    await asyncio.Event().wait()


async def broken(body, content_type):
    raise RuntimeError('boom')


@pytest.mark.req('SF3', 'SF5')
@pytest.mark.parametrize('rewrite', [stuck, broken])
def test_failing_text_handling_forwards_the_original(rewrite):
    async def run():
        fake = FakeML()
        async with listening(fake) as ml, service(ml, rewrite) as (session, url):
            waiting = asyncio.create_task(post(session, url, SEARCH))
            assert await ping(session, url) == (200, 'pong')
            async with asyncio.timeout(3):
                status, _, _ = await waiting
        assert status == 200
        assert fake.requests[0][1] == SEARCH[0]

    asyncio.run(run())


@pytest.mark.parametrize(
    ('request_', 'searches'),
    [
        (SEARCH, 1),
        (SMALL_PHOTO, 0),
        (form(entries=ENTRIES, text=b'x', image=b'y'), 0),  # the image counts
        (form(entries=ENTRIES, text=b'x' * 70_000), 0),  # too large to be a search
        ((b'text=kutya', {'Content-Type': 'application/x-www-form-urlencoded'}), 0),
    ],
    ids=['search', 'photo', 'both', 'too large', 'not a form'],
)
def test_only_a_search_reaches_text_handling(request_, searches):
    seen = []

    async def record(body, content_type):
        seen.append(body)
        return body, content_type

    async def run():
        fake = FakeML(OK)
        async with listening(fake) as ml, service(ml, record) as (session, url):
            await post(session, url, request_)
        assert len(seen) == searches
        assert fake.requests[0][1] == request_[0]

    asyncio.run(run())


@pytest.mark.req('SF4')
def test_redirect_is_not_followed():
    async def run():
        elsewhere = FakeML()
        async with listening(elsewhere) as other:
            reply = (
                f'HTTP/1.1 307 Temporary Redirect\r\nLocation: {other}/predict\r\nContent-Length: 0\r\n\r\n'
            )
            async with listening(FakeML(reply.encode())) as ml, service(ml) as (session, url):
                status, _, headers = await post(session, url, SEARCH)
        assert status == 502
        assert 'Location' not in headers
        assert not elsewhere.requests

    asyncio.run(run())


@pytest.mark.req('SF4')
def test_proxy_variables_are_ignored(monkeypatch):
    async def run():
        fake, proxy = FakeML(), FakeML()
        async with listening(fake) as ml, listening(proxy) as proxy_url:
            for name in ('HTTP_PROXY', 'http_proxy', 'ALL_PROXY'):
                monkeypatch.setenv(name, proxy_url)
            monkeypatch.delenv('NO_PROXY', raising=False)
            monkeypatch.delenv('no_proxy', raising=False)
            async with service(ml) as (session, url):
                await post(session, url, SEARCH)
        assert len(fake.requests) == 1
        assert not proxy.requests

    asyncio.run(run())
