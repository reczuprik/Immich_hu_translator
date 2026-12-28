"""The translator process and everything that can go wrong with it. The model itself is replaced by small scripts."""

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

import pytest
from fake_ml import ENTRIES, SEARCH, FakeML, form, listening, service

from hu_search.form import replaced, text_span
from hu_search.proxy import translated_by
from hu_search.translator import Translator, Unavailable, worker_command

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'models'

# Answers the text in capitals. Texts with a special meaning make it fail.
SCRIPT = """
import json, os, sys, time
open(sys.argv[1], 'a').write('started\\n')
for line in sys.stdin:
    text = json.loads(line)
    if text == 'hang': time.sleep(60)
    if text == 'die': sys.exit(1)
    if text == 'slow': time.sleep(0.4)
    if text == 'garbage': print('{oops', flush=True)
    elif text == 'number': print(5, flush=True)
    elif text == 'endless': print('"' + 'x' * 100_000 + '"', flush=True)
    else: print(json.dumps(None if text == 'leave' else text.upper()), flush=True)
"""
FAILURES = ['hang', 'die', 'garbage', 'number', 'endless']


class Fake:
    def __init__(self, folder, limit=1.0, pause=60.0, script=SCRIPT, idle=60.0):
        self.log = folder / 'starts'
        self.translator = Translator([sys.executable, '-c', script, str(self.log)], limit, pause, idle)

    def starts(self):
        return len(self.log.read_text().splitlines()) if self.log.exists() else 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.translator.close()


async def ended(pid):
    async with asyncio.timeout(3):
        while Path(f'/proc/{pid}').exists():
            await asyncio.sleep(0.01)


def test_one_process_answers_many_searches(tmp_path):
    async def run():
        async with Fake(tmp_path) as fake:
            assert fake.starts() == 0  # nothing runs before the first search
            assert await asyncio.gather(*(fake.translator(f'kép {n}') for n in range(5))) == [
                f'KÉP {n}' for n in range(5)
            ]
            assert await fake.translator('leave') is None
            assert fake.starts() == 1

    asyncio.run(run())


@pytest.mark.req('RS2')
def test_idle_process_is_ended_and_the_next_search_starts_a_new_one(tmp_path):
    async def run():
        async with Fake(tmp_path, idle=0.3) as fake:
            await fake.translator('a')
            pid = fake.translator.process.pid
            await ended(pid)  # also waits for it to be reaped
            assert fake.translator.process is None
            assert await fake.translator('b') == 'B'
            assert fake.starts() == 2

    asyncio.run(run())


@pytest.mark.req('RS2')
def test_searches_restart_the_idle_time_and_a_busy_process_is_not_ended(tmp_path):
    async def run():
        async with Fake(tmp_path, limit=5, idle=0.3) as fake:
            for _ in range(5):  # 1 s in total, never 0.3 s without a search
                await fake.translator('a')
                await asyncio.sleep(0.2)
            # each takes longer than the idle time, and they queue
            assert await asyncio.gather(*(fake.translator('slow') for _ in range(3))) == ['SLOW'] * 3
            assert fake.starts() == 1

    asyncio.run(run())


@pytest.mark.req('SF1')
@pytest.mark.parametrize('failure', FAILURES)
def test_failure_ends_the_process_and_pauses(tmp_path, failure):
    async def run():
        async with Fake(tmp_path, pause=0.5) as fake:
            await fake.translator('a')
            pid = fake.translator.process.pid
            with pytest.raises(Exception):  # noqa: B017 - any failure means: forward the original
                await fake.translator(failure)
            await ended(pid)
            start = time.monotonic()
            with pytest.raises(Unavailable):
                await fake.translator('a')
            assert time.monotonic() - start < 0.1  # a broken translator does not cost the limit per search
            assert fake.starts() == 1
            await asyncio.sleep(0.6)
            assert await fake.translator('b') == 'B'
            assert fake.starts() == 2

    asyncio.run(run())


def test_abandoned_search_does_not_give_its_answer_to_the_next(tmp_path):
    async def run():
        async with Fake(tmp_path) as fake:
            await fake.translator('a')
            with pytest.raises(TimeoutError):
                async with asyncio.timeout(0.1):
                    await fake.translator('slow')
            assert await fake.translator('b') == 'B'
            assert fake.starts() == 1  # it was slow for that caller, not broken

    asyncio.run(run())


def test_waiting_in_line_is_not_a_failure_of_the_translator(tmp_path):
    async def run():
        async with Fake(tmp_path) as fake:
            await fake.translator('a')
            assert await asyncio.gather(*(fake.translator('slow') for _ in range(4))) == ['SLOW'] * 4
            assert fake.starts() == 1

    asyncio.run(run())


def test_process_that_ended_between_searches_is_replaced(tmp_path):
    async def run():
        async with Fake(tmp_path) as fake:
            await fake.translator('a')
            fake.translator.process.kill()
            await fake.translator.process.wait()
            assert await fake.translator('b') == 'B'

    asyncio.run(run())


def test_close_ends_a_hanging_process(tmp_path):
    async def run():
        fake = Fake(tmp_path, limit=30)
        await fake.translator('a')
        pid = fake.translator.process.pid
        waiting = asyncio.create_task(fake.translator('hang'))
        await asyncio.sleep(0.1)
        async with asyncio.timeout(3):
            await fake.translator.close()
        await ended(pid)
        with pytest.raises(asyncio.CancelledError):
            await waiting

    asyncio.run(run())


def search_through(fake, *requests):
    """Sends the requests one after the other; returns (status, what Immich ML received) for each."""

    async def run():
        async with fake:
            ml = FakeML()
            rewrite = translated_by(fake.translator)
            out = []
            async with listening(ml) as address, service(address, rewrite, text_limit=1.5) as (session, url):
                for body, headers in requests:
                    async with session.post(url + '/predict', data=body, headers=headers) as response:
                        await response.read()
                    out.append((response.status, ml.requests[-1][1]))
            return out

    return asyncio.run(run())


@pytest.mark.req('OP2')
@pytest.mark.parametrize(('text', 'outcome'), [('kutya', 'translated'), ('leave', 'left as typed')])
def test_the_log_says_what_happened_to_a_search_without_its_text(tmp_path, caplog, text, outcome):
    with caplog.at_level(logging.DEBUG):
        search_through(Fake(tmp_path), form(entries=ENTRIES, text=text.encode()))
    messages = [r.getMessage() for r in caplog.records if r.name == 'hu_search']
    assert f'search: {outcome}' in messages
    assert not any('kutya' in m or 'KUTYA' in m for m in messages)


LANGUAGES = [b'"hu"', b'"hu-HU"', b'"en"', b'null']


@pytest.mark.req('SQ4')
@pytest.mark.parametrize('tag', LANGUAGES)
def test_only_the_text_changes(tmp_path, tag):
    entries = b'{"clip": {"textual":{"options":{"language":' + tag + b'}, "modelName":"m"}}}'
    request = form(entries=entries, text='kutya a hóban'.encode())
    ((status, received),) = search_through(Fake(tmp_path), request)
    assert (status, received) == (200, form(entries=entries, text='KUTYA A HÓBAN'.encode())[0])


@pytest.mark.req('SQ3')
@pytest.mark.parametrize('tag', LANGUAGES)
def test_text_left_alone_is_forwarded_byte_for_byte(tmp_path, tag):
    request = form(text=b'leave', entries=b'{"language":' + tag + b'}')
    assert search_through(Fake(tmp_path), request) == [(200, request[0])]


@pytest.mark.req('SF1')
@pytest.mark.parametrize('failure', FAILURES)
def test_original_is_forwarded_when_the_translator_fails(tmp_path, failure, caplog):
    broken, next_one = form(entries=ENTRIES, text=failure.encode()), SEARCH
    with caplog.at_level(logging.DEBUG):
        answers = search_through(Fake(tmp_path, limit=0.5), broken, next_one)
    assert answers == [(200, broken[0]), (200, next_one[0])]
    assert 'translator failed' in caplog.text
    assert 'kutya' not in caplog.text  # searches are private


@pytest.mark.req('SF1')
@pytest.mark.parametrize('command', [['/nowhere/python'], worker_command('/nowhere/models')])
def test_original_is_forwarded_when_the_translator_cannot_start(tmp_path, command):
    fake = Fake(tmp_path, limit=5)
    fake.translator.command = command
    assert search_through(fake, SEARCH) == [(200, SEARCH[0])]


@pytest.mark.req('SF1')
def test_original_is_forwarded_when_the_text_is_not_utf8(tmp_path):
    request = form(entries=ENTRIES, text='hóban'.encode('iso8859-2'))
    fake = Fake(tmp_path)
    assert search_through(fake, request) == [(200, request[0])]
    assert fake.starts() == 0


def test_text_is_found_in_any_order_and_with_any_content():
    for value in (b'', b'kutya', b'\r\n', b'a\r\n--b', b'text=1\r\n\r\nx'):
        for parts in ({'text': value, 'entries': ENTRIES}, {'entries': ENTRIES, 'text': value}):
            body, headers = form(**parts)
            span = text_span(body, headers['Content-Type'])
            assert body[slice(*span)] == value
            assert replaced(body, span, 'dog') == form(**parts | {'text': b'dog'})[0]


@pytest.mark.req('SF1')
@pytest.mark.parametrize(
    ('body', 'content_type'),
    [
        (SEARCH[0], 'multipart/form-data'),
        (SEARCH[0], 'multipart/form-data; boundary=other'),
        (SEARCH[0][:-20], SEARCH[1]['Content-Type']),  # cut off
        (form(text=b'a')[0][:-14] + form(text=b'b')[0], SEARCH[1]['Content-Type']),  # two texts
        (b'', SEARCH[1]['Content-Type']),
    ],
    ids=['no boundary', 'other boundary', 'cut off', 'two texts', 'empty'],
)
def test_a_form_that_is_not_certain_is_refused(body, content_type):
    with pytest.raises(ValueError):
        text_span(body, content_type)


def test_worker_reports_a_missing_model_and_ends():
    async def run():
        process = await asyncio.create_subprocess_exec(
            *worker_command('/nowhere/models'), stderr=asyncio.subprocess.PIPE, cwd=ROOT
        )
        async with asyncio.timeout(20):
            _, errors = await process.communicate()
        assert process.returncode == 1
        assert errors.count(b'\n') == 1 and b'cannot load /nowhere/models' in errors

    asyncio.run(run())


@pytest.mark.skipif(not MODEL.exists(), reason='no model: run scripts/prepare_model.py')
def test_the_real_model():
    """Exact output differs between machines (S3), so only safe words are checked."""

    async def run():
        translator = Translator(worker_command(str(MODEL)), 20, 60, 60)
        try:
            assert 'dog' in (await translator('Kutya a hóban')).lower()
            assert await translator('nap') == 'sun'
            assert await translator('dog in the snow') is None
            assert json.dumps(await translator('🐕 kutya'))
            await translator('kutya ' * 49)
            await translator('ő' * 299)
            return translator.process.pid
        finally:
            await translator.close()

    assert not os.path.exists(f'/proc/{asyncio.run(run())}')
