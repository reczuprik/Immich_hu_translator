"""Score Hungarian smart searches against the same searches in English, through the Immich API (SQ1).

    IMMICH_URL=http://<immich>:2283 IMMICH_API_KEY=... python3 scripts/baseline.py

Input: the general word list in scripts/baseline_queries.csv. Your own list in local/queries.csv replaces it
(header ``hu,en``, ``hu`` empty for an English-only row).
Output: local/baseline-<UTC time>/ with report.json and report.html (thumbnails side by side, to judge by eye).
Both hold private searches and photos: keep them in local/. The console summary names rows by number only.
API key permissions: asset.read, asset.view. Standard library only.
"""

import argparse
import base64
import csv
import html
import json
import os
import secrets
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILT_IN = ROOT / 'scripts' / 'baseline_queries.csv'
TOP = 20
APP_TAG = 'hu-HU'  # what a phone set to Hungarian sends
IDLE_WAIT = 330  # Immich ML unloads an idle model after 300 s by default
TIMEOUT = 400
WARM_SAMPLES = 5
# (column, csv field, language tag)
RUNS = (('hu', 'hu', APP_TAG), ('en_app', 'en', APP_TAG), ('en', 'en', 'en'))


class BaselineError(Exception):
    pass


class Immich:
    def __init__(self, url, key):
        base = url.rstrip('/').removesuffix('/api')
        self.base = base + '/api'
        self.key = key
        # the server is on the home network: never send searches through a proxy
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _call(self, path, body=None):
        headers = {'x-api-key': self.key}
        data = None
        if body is not None:
            headers['Content-Type'] = 'application/json'
            data = json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with self.opener.open(request, timeout=TIMEOUT) as response:
                return response.read(), response.headers.get_content_type()
        except urllib.error.HTTPError as error:
            detail = error.read(300).decode(errors='replace')
            raise BaselineError(f'{path}: HTTP {error.code} {detail}') from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            raise BaselineError(f'{path}: no answer ({getattr(error, "reason", error)})') from None

    def version(self):
        v = json.loads(self._call('/server/version')[0])
        return f'{v["major"]}.{v["minor"]}.{v["patch"]}'

    def search(self, query, language):
        """Returns (asset ids, seconds)."""
        start = time.monotonic()
        raw, _ = self._call('/search/smart', {'query': query, 'language': language, 'size': TOP})
        seconds = time.monotonic() - start
        return [item['id'] for item in json.loads(raw)['assets']['items']], seconds

    def thumbnail(self, asset_id):
        """A data: URL, or '' when this one thumbnail cannot be read."""
        try:
            raw, kind = self._call(f'/assets/{asset_id}/thumbnail?size=thumbnail')
        except BaselineError:
            return ''
        return f'data:{kind};base64,{base64.b64encode(raw).decode()}'


def default_input(own=ROOT / 'local' / 'queries.csv'):
    return own if own.exists() else BUILT_IN


def read_queries(path):
    try:
        with open(path, encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle, skipinitialspace=True)
            if reader.fieldnames != ['hu', 'en']:
                raise BaselineError(f'{path}: the first line must be: hu,en')
            rows = []
            for number, row in enumerate(reader, 1):
                if None in row or row['en'] is None or not row['en'].strip():
                    raise BaselineError(f'{path}: row {number}: need exactly hu,en with en filled in')
                rows.append({'hu': row['hu'].strip(), 'en': row['en'].strip()})
    except FileNotFoundError:
        raise BaselineError(f'{path}: not found') from None
    except UnicodeDecodeError:
        raise BaselineError(f'{path}: save it as UTF-8') from None
    if not rows:
        raise BaselineError(f'{path}: no queries')
    return rows


def overlap(a, b):
    """How many of the first TOP results are in both lists."""
    return len(set(a[:TOP]) & set(b[:TOP]))


def measure_times(immich, wait, sleep=time.sleep):
    """Each query carries a random number, so Immich's embedding cache cannot answer it."""

    def one():
        return immich.search(f'a red car {secrets.randbelow(10**9)}', 'en')[1]

    cold = None
    if wait:
        print(f'Waiting {wait} s so the model unloads (do not search in Immich meanwhile)...', flush=True)
        sleep(wait)
        cold = one()
    else:
        one()  # loads the model, not counted
    return {'cold_s': cold, 'warm_s': statistics.median(one() for _ in range(WARM_SAMPLES))}


def read_memory(path=Path('/proc/meminfo')):
    """MB of the machine running this script, or None where there is no meminfo."""
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return None
    values = {line.split(':')[0]: int(line.split()[1]) // 1024 for line in lines if line.startswith('Mem')}
    return {'total_mb': values['MemTotal'], 'available_mb': values['MemAvailable']}


def score(immich, queries):
    rows = []
    for number, query in enumerate(queries, 1):
        ids = {name: immich.search(query[field], tag)[0] for name, field, tag in RUNS if query[field]}
        row = {'row': number, **query, 'ids': ids}
        row['tag_overlap'] = overlap(ids['en_app'], ids['en'])
        if query['hu']:
            row['hu_vs_en_app'] = overlap(ids['hu'], ids['en_app'])
            row['hu_vs_en'] = overlap(ids['hu'], ids['en'])
        rows.append(row)
        print(f'  row {number}/{len(queries)} done', flush=True)
    return rows


def summary(report):
    def cell(value):
        return '-' if value is None else str(value)

    lines = [f'Immich {report["version"]}, overlap out of the first {TOP} results']
    lines.append('row  results(hu)  hu~en(hu-HU)  hu~en(en)  en tag: hu-HU~en')
    for row in report['rows']:
        found = len(row['ids']['hu']) if 'hu' in row['ids'] else None
        lines.append(
            f'{row["row"]:>3}  {cell(found):>11}  {cell(row.get("hu_vs_en_app")):>12}'
            f'  {cell(row.get("hu_vs_en")):>9}  {row["tag_overlap"]:>16}'
        )
    times = report['times']
    cold = 'not measured' if times['cold_s'] is None else f'{times["cold_s"]:.2f} s'
    lines.append(f'Search time: cold {cold}, warm {times["warm_s"]:.2f} s (median of {WARM_SAMPLES})')
    memory = report['memory']
    if memory:
        lines.append(
            f'Memory of the machine running this script, model loaded: {memory["available_mb"]} MB free'
            f' of {memory["total_mb"]} MB'
        )
    return '\n'.join(lines)


def html_report(report, thumbnails):
    def strip(title, ids, reference):
        images = ''.join(
            f'<figure class="{"same" if i in reference else ""}"><img src="{thumbnails[i]}" alt="no preview">'
            f'<figcaption>{n}</figcaption></figure>'
            for n, i in enumerate(ids, 1)
        )
        return f'<h3>{html.escape(title)}</h3><div>{images or "no results"}</div>'

    parts = [
        '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
        '<title>Baseline</title><style>body{font-family:sans-serif}div{display:flex;flex-wrap:wrap;gap:4px}'
        'figure{margin:0;border:3px solid transparent;font-size:11px}figure.same{border-color:#2a2}'
        'img{width:96px;height:96px;object-fit:cover;display:block}</style>',
        f'<p>Green frame: also in the English (en) results.</p><pre>{html.escape(summary(report))}</pre>',
    ]
    for row in report['rows']:
        ids, reference = row['ids'], set(row['ids']['en'])
        parts.append(f'<h2>Row {row["row"]}</h2>')
        if 'hu' in ids:
            parts.append(strip(f'{row["hu"]} (hu-HU)', ids['hu'], reference))
        parts.append(strip(f'{row["en"]} (hu-HU)', ids['en_app'], reference))
        parts.append(strip(f'{row["en"]} (en)', ids['en'], reference))
    return ''.join(parts)


def run(url, key, input_path, out_dir, wait):
    queries = read_queries(input_path)
    print(f'Queries: {input_path} ({len(queries)} rows)')
    immich = Immich(url, key)
    version = immich.version()
    immich.search(f'a tree {secrets.randbelow(10**9)}', 'en')  # fail on a bad key before the long wait
    times = measure_times(immich, wait)
    rows = score(immich, queries)
    report = {'version': version, 'times': times, 'memory': read_memory(), 'rows': rows}
    ids = {i for row in rows for found in row['ids'].values() for i in found}
    print(f'Reading {len(ids)} thumbnails...', flush=True)
    thumbnails = {i: immich.thumbnail(i) for i in ids}

    os.umask(0o077)  # private searches and photos
    out_dir.mkdir(parents=True)
    (out_dir / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    (out_dir / 'report.html').write_text(html_report(report, thumbnails), encoding='utf-8')
    print(summary(report))
    missing = sum(not data for data in thumbnails.values())
    if missing:
        print(f'{missing} thumbnails unreadable (does the key have asset.view?)')
    print(f'Saved: {out_dir}')


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--input', type=Path, default=default_input())
    parser.add_argument('--out', type=Path, default=ROOT / 'local', help='folder for the report folder')
    parser.add_argument(
        '--no-wait', action='store_true', help='skip the cold search time (saves 5.5 minutes)'
    )
    args = parser.parse_args(argv)
    url, key = os.environ.get('IMMICH_URL'), os.environ.get('IMMICH_API_KEY')
    if not url or not key:
        print('Set IMMICH_URL and IMMICH_API_KEY in the environment.', file=sys.stderr)
        return 2
    out_dir = args.out / f'baseline-{datetime.now(UTC):%Y%m%d-%H%M%S}'
    try:
        run(url, key, args.input, out_dir, 0 if args.no_wait else IDLE_WAIT)
    except BaselineError as error:
        print(f'Error: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
