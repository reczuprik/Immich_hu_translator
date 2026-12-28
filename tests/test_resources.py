"""Memory and time of the real service with the real model, against the limits of the brief (RS1-RS4).

Both processes are counted, as resident memory, which counts shared pages twice; 1 MB is 10^6 bytes.
``uv run pytest tests/test_resources.py -s`` shows the measured values.
"""

import asyncio
import csv
import os
import sys
import time
from pathlib import Path

import aiohttp
import pytest
from fake_ml import ENTRIES, FakeML, form, listening

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / 'models'
IDLE = 2  # seconds here instead of 300

pytestmark = pytest.mark.skipif(not MODEL.exists(), reason='no model: run scripts/prepare_model.py')


def queries() -> list[str]:
    """Hungarian searches as typed, with and without typos, and the longest that is still translated."""
    with open(ROOT / 'scripts/translate_queries.csv', encoding='utf-8') as lines:
        rows = list(csv.DictReader(lines))
    return [row[column] for row in rows for column in ('hu', 'typo') if row[column]] + [
        ('piros autó a ház előtt télen, ' * 11)[:299]
    ]


def memory(pid: int, field: str) -> float:
    """``field``: VmRSS (now) or VmHWM (peak), in MB."""
    for line in Path(f'/proc/{pid}/status').read_text().splitlines():
        if line.startswith(field + ':'):
            return int(line.split()[1]) * 1024 / 1e6
    raise KeyError(field)


def children(pid: int) -> list[int]:
    return [int(child) for child in Path(f'/proc/{pid}/task/{pid}/children').read_text().split()]


def forget_model_files() -> None:
    """Out of the disk cache, so that a start reads them from disk, as after a long pause."""
    for path in MODEL.iterdir():
        with open(path, 'rb') as handle:
            os.fsync(handle.fileno())
            os.posix_fadvise(handle.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


async def measure() -> dict:
    ml = FakeML()
    async with listening(ml) as ml_url:
        env = os.environ | {
            'HU_SEARCH_ML_URL': ml_url,
            'HU_SEARCH_HOST': '127.0.0.1',
            'HU_SEARCH_PORT': '0',
            'HU_SEARCH_MODEL_DIR': str(MODEL),
            'HU_SEARCH_IDLE_LIMIT': str(IDLE),
        }
        process = await asyncio.create_subprocess_exec(
            sys.executable, '-m', 'hu_search', cwd=ROOT, env=env, stderr=asyncio.subprocess.PIPE
        )
        try:
            line = (await process.stderr.readline()).decode()
            assert 'listening on port' in line, line
            url = f'http://127.0.0.1:{line.split()[-1]}'
            drain = asyncio.create_task(process.stderr.read())
            async with aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(force_close=True), timeout=aiohttp.ClientTimeout(total=60)
            ) as session:
                found = await use(session, url, ml_url, ml, process.pid)
            process.terminate()
            await process.wait()
            found['log'] = (await drain).decode()
            return found
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


async def use(session, url, ml_url, ml, pid) -> dict:
    async def post(to, body, headers) -> tuple[float, bytes]:
        start = time.monotonic()
        async with session.post(to + '/predict', data=body, headers=headers) as response:
            await response.read()
            assert response.status == 200
        return time.monotonic() - start, ml.requests[-1][1]

    async def search(text) -> tuple[float, bool]:
        """Seconds through the service, and whether Immich ML got another text than the typed one."""
        body, headers = form(entries=ENTRIES, text=text.encode())
        seconds, received = await post(url, body, headers)
        return seconds, received != body

    async def direct() -> float:
        return (await post(ml_url, *form(entries=ENTRIES, text=b'kutya')))[0]

    async def unloaded() -> None:
        async with asyncio.timeout(IDLE + 3):
            while children(pid):
                await asyncio.sleep(0.05)

    without = sorted([await direct() for _ in range(9)])[4]
    found = {'idle before the first search, MB': memory(pid, 'VmRSS')}

    forget_model_files()
    first, translated = await search('kutya a hóban')
    assert translated
    (translator,) = children(pid)

    slowest = 0
    for text in queries():
        seconds, _ = await search(text)
        slowest = max(slowest, seconds)
        ml.requests.clear()

    # searching while photos are imported: the most memory both processes need
    photo = form(image=os.urandom(12_000_000), entries=ENTRIES)
    for _ in range(5):
        await asyncio.gather(search(queries()[-1]), *(post(url, *photo) for _ in range(4)))
        ml.requests.clear()
    assert children(pid) == [translator]  # one process answered everything
    main_peak, translator_peak = memory(pid, 'VmHWM'), memory(translator, 'VmHWM')

    await unloaded()
    found['idle after use, MB'] = memory(pid, 'VmRSS')
    forget_model_files()
    after_pause, translated = await search('kutya a hóban')
    assert translated
    assert children(pid) != [translator]

    return found | {
        'main peak, MB': main_peak,
        'translator peak, MB': translator_peak,
        'added to a search, s': slowest - without,
        'added to the first search, s': first - without,
        'added to the first search after a pause, s': after_pause - without,
    }


@pytest.fixture(scope='module')
def measured():
    found = asyncio.run(measure())
    for name, value in found.items():
        if name != 'log':
            print(f'{name}: {value:.3f}')
    return found


@pytest.mark.req('RS1')
def test_memory_while_searching(measured):
    assert measured['main peak, MB'] + measured['translator peak, MB'] < 400


@pytest.mark.req('RS2')
def test_memory_when_idle(measured):
    assert measured['idle before the first search, MB'] < 60
    assert measured['idle after use, MB'] < 60
    assert 'translator idle' in measured['log']


@pytest.mark.req('RS3')
def test_time_added_to_a_search(measured):
    assert measured['added to a search, s'] < 1


@pytest.mark.req('RS4')
def test_time_added_to_the_first_search_after_a_pause(measured):
    assert measured['added to the first search, s'] < 5
    assert measured['added to the first search after a pause, s'] < 5
