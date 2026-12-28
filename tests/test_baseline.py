import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import baseline  # noqa: E402

KEY = 'test-key'
# query -> asset ids the fake server returns; invented
RESULTS = {
    ('piros alma', 'hu-HU'): ['a', 'b', 'x'],
    ('red apple', 'hu-HU'): ['a', 'b', 'c'],
    ('red apple', 'en'): ['a', 'c', 'd'],
    ('<b>snow</b>', 'hu-HU'): [],
    ('<b>snow</b>', 'en'): ['e'],
}


class FakeImmich(BaseHTTPRequestHandler):
    searches = []

    def log_message(self, *args):
        pass

    def send(self, status, body, kind='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == '/api/server/version':
            self.send(200, b'{"major":4,"minor":0,"patch":1}')
        elif self.path.startswith('/api/assets/c/'):
            self.send(404, b'{}')
        else:
            self.send(200, b'img', 'image/webp')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.headers['x-api-key'] != KEY:
            return self.send(401, b'{"message":"Invalid API key"}')
        assert self.path == '/api/search/smart' and body['size'] == 20
        self.searches.append((body['query'], body['language']))
        ids = RESULTS.get((body['query'], body['language']), [])
        self.send(200, json.dumps({'assets': {'items': [{'id': i} for i in ids]}}).encode())


@pytest.fixture
def server():
    FakeImmich.searches = []
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), FakeImmich)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{httpd.server_port}'
    httpd.shutdown()
    httpd.server_close()


def queries_file(tmp_path, text):
    path = tmp_path / 'queries.csv'
    path.write_text(text, encoding='utf-8')
    return path


@pytest.mark.req('SQ1')
def test_run_scores_pairs_and_tag(server, tmp_path, monkeypatch, capsys):
    path = queries_file(tmp_path, '\ufeffhu,en\npiros alma,red apple\n,<b>snow</b>\n')
    monkeypatch.setenv('IMMICH_URL', server + '/api/')
    monkeypatch.setenv('IMMICH_API_KEY', KEY)
    assert baseline.main(['--input', str(path), '--out', str(tmp_path / 'out'), '--no-wait']) == 0

    (folder,) = (tmp_path / 'out').iterdir()
    first, second = json.loads((folder / 'report.json').read_text())['rows']
    assert (first['hu_vs_en_app'], first['hu_vs_en'], first['tag_overlap']) == (2, 1, 2)
    assert second['tag_overlap'] == 0 and 'hu_vs_en' not in second and 'hu' not in second['ids']

    page = (folder / 'report.html').read_text()
    assert '&lt;b&gt;snow' in page and '<b>snow' not in page
    assert 'data:image/webp;base64,' in page and KEY not in page
    out = capsys.readouterr().out
    assert 'apple' not in out and 'alma' not in out and 'snow' not in out  # safe to paste
    assert '1 thumbnails unreadable' in out


@pytest.mark.req('SQ1')
def test_wrong_key_stops_before_the_wait(server, tmp_path, monkeypatch, capsys):
    path = queries_file(tmp_path, 'hu,en\npiros alma,red apple\n')
    monkeypatch.setenv('IMMICH_URL', server)
    monkeypatch.setenv('IMMICH_API_KEY', 'wrong')
    monkeypatch.setattr(baseline.time, 'sleep', lambda s: pytest.fail('waited'))
    assert baseline.main(['--input', str(path), '--out', str(tmp_path / 'out')]) == 1
    assert 'HTTP 401' in capsys.readouterr().err
    assert not (tmp_path / 'out').exists()


@pytest.mark.req('SQ1')
def test_timing_uses_queries_the_cache_cannot_answer(server):
    slept = []
    times = baseline.measure_times(baseline.Immich(server, KEY), 330, sleep=slept.append)
    assert slept == [330] and times['cold_s'] >= 0 and times['warm_s'] >= 0
    assert len(set(FakeImmich.searches)) == 1 + baseline.WARM_SAMPLES


@pytest.mark.req('SQ1')
@pytest.mark.parametrize(
    'text',
    ['en,hu\na,b\n', 'hu,en\nalma,\n', 'hu,en\nalma,apple,extra\n', 'hu,en\nalma\n', 'hu,en\n'],
)
def test_bad_query_file_is_refused(tmp_path, text):
    with pytest.raises(baseline.BaselineError):
        baseline.read_queries(queries_file(tmp_path, text))


@pytest.mark.req('SQ1')
def test_memory_is_read_in_mb(tmp_path):
    path = tmp_path / 'meminfo'
    path.write_text('MemTotal: 8388608 kB\nMemFree: 1024 kB\nMemAvailable: 2097152 kB\n')
    assert baseline.read_memory(path) == {'total_mb': 8192, 'available_mb': 2048}
    assert baseline.read_memory(tmp_path / 'none') is None


@pytest.mark.req('SQ1')
def test_built_in_words_are_used_unless_there_is_an_own_list(tmp_path):
    own = tmp_path / 'queries.csv'
    assert baseline.default_input(own) == baseline.BUILT_IN
    own.write_text('hu,en\n', encoding='utf-8')
    assert baseline.default_input(own) == own
    rows = baseline.read_queries(baseline.BUILT_IN)
    assert sum(bool(r['hu']) for r in rows) == 10 and sum(not r['hu'] for r in rows) == 3
