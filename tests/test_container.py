"""The image and compose file.

The run test needs Docker and a built image: ``docker compose build`` then
``HU_SEARCH_IMAGE_TEST=1 uv run pytest tests/test_container.py -s``.
"""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = 'hu-search-test'

# Immich ML stand-in: answers /predict with the body it received
ECHO = """
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class Echo(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
ThreadingHTTPServer(('', 3003), Echo).serve_forever()
"""

# Runs next to the fake: a search, a 12 MB photo and /ping through the service
CLIENT = """
import hashlib, json, os, urllib.request
def predict(name, value):
    body = b'--b\\r\\nContent-Disposition: form-data; name="entries"\\r\\n\\r\\n{}\\r\\n'
    body += b'--b\\r\\nContent-Disposition: form-data; name="' + name + b'"\\r\\n\\r\\n' + value + b'\\r\\n--b--\\r\\n'
    request = urllib.request.Request('http://immich-hu-search:3003/predict', body,
                                     {'Content-Type': 'multipart/form-data; boundary=b'})
    return body, urllib.request.urlopen(request, timeout=30).read()
sent, got = predict(b'text', 'kutya a hóban'.encode())
photo, echoed = predict(b'image', os.urandom(12_000_000))
ping = urllib.request.urlopen('http://immich-hu-search:3003/ping', timeout=2).read()
print(json.dumps({'search': got.decode(), 'photo': photo == echoed, 'ping': ping.decode()}))
"""


def compose_file():
    return yaml.safe_load((ROOT / 'compose.yaml').read_text(encoding='utf-8'))


@pytest.mark.req('SF4')
def test_compose_opens_no_port_and_joins_only_immichs_network():
    service = compose_file()['services']['immich-hu-search']
    assert 'ports' not in service and 'network_mode' not in service
    assert service['networks'] == ['immich']
    assert compose_file()['networks']['immich']['external'] is True


def test_log_options_name_the_driver_they_belong_to():
    # without a driver they go to the host's default one, and journald refuses max-size: no container at all
    for name, service in compose_file()['services'].items():
        if 'options' in service.get('logging', {}):
            assert service['logging'].get('driver') == 'json-file', name


def test_only_listed_files_reach_the_image_build():
    lines = (ROOT / '.dockerignore').read_text(encoding='utf-8').splitlines()
    rules = [line for line in lines if line and not line.startswith('#')]
    assert rules[0] == '*'  # everything out first, so local/ can never be copied
    assert not any(rule.startswith('!local') for rule in rules)


def docker(*args, **env):
    run = subprocess.run(
        ['docker', *args], cwd=ROOT, capture_output=True, text=True, timeout=300, env=os.environ | env
    )
    assert run.returncode == 0, run.stderr
    return run.stdout + run.stderr if args[0] == 'logs' else run.stdout


@pytest.mark.req('SF4', 'OP2')
@pytest.mark.skipif(not os.environ.get('HU_SEARCH_IMAGE_TEST'), reason='needs Docker and the built image')
def test_container_translates_without_internet():
    compose = ('compose', '-p', NAME)
    env = {'IMMICH_NETWORK': NAME, 'HU_SEARCH_ML_URL': 'http://fake-ml:3003'}
    docker('network', 'create', '--internal', NAME)  # no way out of this network
    try:
        docker(
            'run',
            '-d',
            '--name',
            'fake-ml',
            '--network',
            NAME,
            'immich-hu-search:local',
            'python',
            '-c',
            ECHO,
        )
        docker(*compose, 'up', '-d', '--no-build', **env)
        deadline = time.monotonic() + 60
        while docker('inspect', '-f', '{{.State.Health.Status}}', 'immich-hu-search').strip() != 'healthy':
            assert time.monotonic() < deadline, docker('logs', 'immich-hu-search')
            time.sleep(1)
        result = json.loads(docker('exec', 'fake-ml', 'python', '-c', CLIENT))
        assert result['ping'] == 'pong' and result['photo']
        assert 'dog' in result['search'].lower() and 'kutya' not in result['search']
        log = docker('logs', 'immich-hu-search')
        assert 'search: translated' in log and 'kutya' not in log
    finally:
        subprocess.run(['docker', 'rm', '-f', 'fake-ml'], capture_output=True)
        subprocess.run(
            ['docker', *compose, 'down', '-t', '10'], cwd=ROOT, capture_output=True, env=os.environ | env
        )
        subprocess.run(['docker', 'network', 'rm', NAME], capture_output=True)
