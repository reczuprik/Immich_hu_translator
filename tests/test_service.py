"""The service as its own process: settings, start, stop, and the frozen main loop."""

import dataclasses
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest
from fake_ml import SEARCH

from hu_search.config import Settings, from_env

ROOT = Path(__file__).resolve().parents[1]
ML = 'http://ml.example.invalid:3003'
NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

FREEZING = """
import asyncio, logging, time
from hu_search.config import from_env
from hu_search.service import serve
import os

async def freeze(body, content_type):
    time.sleep(60)  # blocks the whole loop, as a stuck native call would

logging.basicConfig(level=logging.INFO)
asyncio.run(serve(from_env(os.environ), freeze))
"""


@pytest.mark.req('SF3', 'SF5')
def test_default_limits_are_those_of_adr_0002():
    defaults = dataclasses.asdict(from_env({'HU_SEARCH_ML_URL': ML}))
    assert defaults == dataclasses.asdict(Settings(ml_url=ML))
    limits = {name: value for name, value in defaults.items() if name.endswith('_limit')}
    assert limits == {
        'text_limit': 4,
        'connect_limit': 3,
        'search_limit': 30,
        'photo_limit': 240,
        'freeze_limit': 20,
        'idle_limit': 300,
    }


def test_settings_come_from_the_environment():
    settings = from_env({'HU_SEARCH_ML_URL': ML, 'HU_SEARCH_PORT': '4000', 'HU_SEARCH_SEARCH_LIMIT': '7.5'})
    assert (settings.port, settings.search_limit) == (4000, 7.5)


@pytest.mark.req('SF3')
@pytest.mark.parametrize(
    'env',
    [
        {},
        {'HU_SEARCH_ML_URL': 'ml:3003'},
        {'HU_SEARCH_ML_URL': ML, 'HU_SEARCH_SEARCH_LIMIT': '0'},
        {'HU_SEARCH_ML_URL': ML, 'HU_SEARCH_PHOTO_LIMIT': 'inf'},
        {'HU_SEARCH_ML_URL': ML, 'HU_SEARCH_FREEZE_LIMIT': 'nan'},
    ],
)
def test_a_setting_that_would_remove_a_limit_is_refused(env):
    with pytest.raises(ValueError):
        from_env(env)


def start(args, **env):
    env = os.environ | {'HU_SEARCH_ML_URL': ML, 'HU_SEARCH_HOST': '127.0.0.1', 'HU_SEARCH_PORT': '0'} | env
    process = subprocess.Popen([sys.executable, *args], cwd=ROOT, env=env, stderr=subprocess.PIPE, text=True)
    line = process.stderr.readline()
    assert 'listening on port' in line, line
    return process, f'http://127.0.0.1:{line.split()[-1]}'


def test_starts_answers_and_stops_on_sigterm():
    process, url = start(['-m', 'hu_search'])
    try:
        assert NO_PROXY.open(url + '/ping', timeout=2).read() == b'pong'
        process.terminate()
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()


@pytest.mark.req('SF3')
def test_frozen_process_ends_itself():
    process, url = start(['-c', FREEZING], HU_SEARCH_FREEZE_LIMIT='1')
    try:
        body, headers = SEARCH
        with pytest.raises(OSError):
            NO_PROXY.open(urllib.request.Request(url + '/predict', body, headers), timeout=10)
        assert process.wait(timeout=5) != 0
        assert 'Timeout' in process.stderr.read()
    finally:
        process.kill()
