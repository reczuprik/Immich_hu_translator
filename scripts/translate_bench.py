"""Measure local Hungarian-English translation: quality, memory and time against the limits (RS1-RS4).

    python3 scripts/translate_bench.py [--work DIR]

Needs `ctranslate2` and `sentencepiece`. Downloads the OPUS-MT model (273 MB) and a Hungarian word list once into the
work folder, converts the model to int8, then runs one worker process and reads its memory from /proc.
Every query is invented (scripts/translate_queries.csv); nothing private is used or sent.
The correction here is a fixed prototype to size the problem. The real one is built in S7.
"""

import argparse
import csv
import gc
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_URL = (
    'https://object.pouta.csc.fi/Tatoeba-MT-models/hun-eng/'
    'opusTCv20210807+bt_transformer-align_2022-03-13.zip'
)
WORDS_URL = 'https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/hu/hu_full.txt'
MIN_COUNT = 20  # rarer entries of the word list are mostly typos themselves
LETTERS = 'abcdefghijklmnopqrstuvwxyz'
LONG = 'két gyerek biciklizik a tengerparton naplementekor ' * 6  # 36 words, far above a normal search
LIMITS = {'loaded_mb': 400, 'idle_mb': 60, 'warm_s': 1, 'cold_s': 5}


def plain(text):
    """Without accents."""
    return ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c))


def normal(text):
    """Case, punctuation and articles do not count as a difference."""
    words = ''.join(c if c.isalnum() else ' ' for c in text.lower()).split()
    return ' '.join(w for w in words if w not in ('a', 'an', 'the'))


class Corrector:
    def __init__(self, lines):
        """``lines``: 'word count', most frequent first."""
        self.count, self.spelling = {}, {}
        for line in lines:
            word, count = line.rsplit(' ', 1)
            if int(count) < MIN_COUNT:
                break
            if word.isalpha():
                self.count[word] = int(count)
                self.spelling.setdefault(plain(word), word)

    def edits(self, word):
        for i in range(len(word) + 1):
            a, b = word[:i], word[i:]
            if b:
                yield a + b[1:]
            if len(b) > 1:
                yield a + b[1] + b[0] + b[2:]
            for c in LETTERS:
                yield a + c + b
                if b:
                    yield a + c + b[1:]

    def word(self, word):
        key = plain(word)
        if word != key and word in self.count:
            return word
        if key in self.spelling:
            return self.spelling[key]
        if len(key) < 4:
            return word
        near = {self.spelling[e] for e in self.edits(key) if e in self.spelling}
        return max(near, key=self.count.get, default=word)

    def __call__(self, text):
        return ' '.join(self.word(w) for w in text.lower().split())


def read_queries(path=HERE / 'translate_queries.csv'):
    with open(path, encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def cases(rows):
    """group -> [(query, accepted answers)]"""
    accepted = [{normal(a) for a in (r['en'], *r['also'].split('|')) if a} for r in rows]
    return {
        'accents': [(r['hu'], a) for r, a in zip(rows, accepted, strict=True)],
        'no accents': [
            (plain(r['hu']), a) for r, a in zip(rows, accepted, strict=True) if plain(r['hu']) != r['hu']
        ],
        'one typo': [(r['typo'], a) for r, a in zip(rows, accepted, strict=True)],
        'english': [(r['en'], {normal(r['en'])}) for r in rows],
    }


def prepare(work):
    work.mkdir(parents=True, exist_ok=True)
    for url, name in ((MODEL_URL, 'model.zip'), (WORDS_URL, 'words.txt')):
        if not (work / name).exists():
            print(f'Downloading {name}...', flush=True)
            urllib.request.urlretrieve(url, work / 'part')
            (work / 'part').rename(work / name)
    if not (work / 'ct2' / 'model.bin').exists():
        print('Converting...', flush=True)
        with zipfile.ZipFile(work / 'model.zip') as archive:
            archive.extractall(work / 'opus')
        from ctranslate2.converters import OpusMTConverter

        OpusMTConverter(str(work / 'opus')).convert(str(work / 'ct2'), quantization='int8', force=True)


def drop_from_cache(work):
    """So that a load reads the disk, as after a long pause."""
    for path in (work / 'ct2' / 'model.bin', work / 'words.txt', work / 'opus' / 'source.spm'):
        with open(path, 'rb') as handle:
            os.fsync(handle.fileno())
            os.posix_fadvise(handle.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def worker(work):
    """Reads one JSON command per line, answers one JSON line."""
    engine = {}

    def load():
        import ctranslate2
        import sentencepiece

        def pieces(name):
            return sentencepiece.SentencePieceProcessor(model_file=str(work / 'opus' / name))

        engine['source'], engine['target'] = pieces('source.spm'), pieces('target.spm')
        engine['model'] = ctranslate2.Translator(
            str(work / 'ct2'), compute_type='int8', inter_threads=1, intra_threads=1
        )
        with open(work / 'words.txt', encoding='utf-8') as lines:
            engine['correct'] = Corrector(lines)

    def translate(text, correct):
        text = engine['correct'](text) if correct else text
        tokens = engine['source'].encode(text, out_type=str)
        result = engine['model'].translate_batch([tokens], beam_size=4, max_decoding_length=128)
        return engine['target'].decode(result[0].hypotheses[0])

    for line in sys.stdin:
        command = json.loads(line)
        start, answer = time.monotonic(), None
        if command['do'] == 'load':
            load()
        elif command['do'] == 'unload':
            engine.clear()
            gc.collect()
        elif command['do'] == 'translate':
            answer = translate(command['text'], command['correct'])
        print(json.dumps({'answer': answer, 's': time.monotonic() - start}), flush=True)


class Worker:
    def __init__(self, work):
        command = [sys.executable, __file__, '--worker', '--work', str(work)]
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def ask(self, do, **more):
        self.process.stdin.write(json.dumps({'do': do, **more}) + '\n')
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise SystemExit('The worker died; see its error above.')
        return json.loads(line)

    def memory(self, field='VmRSS'):
        """MB; VmHWM is the highest value so far."""
        text = Path(f'/proc/{self.process.pid}/status').read_text()
        return int(text.split(field + ':')[1].split()[0]) / 1024

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)


def measure(work):
    """Memory and time. The first search after a pause = start a worker, load, translate."""
    out = {}
    drop_from_cache(work)
    start = time.monotonic()
    w = Worker(work)
    w.ask('ping')
    out['idle_mb'] = w.memory()
    w.ask('load')
    w.ask('translate', text='piros auto', correct=True)
    out['cold_s'] = time.monotonic() - start
    texts = [query for group in cases(read_queries()).values() for query, _ in group]
    times = [w.ask('translate', text=t, correct=True)['s'] for t in texts]
    out['warm_s'], out['warm_max_s'] = statistics.median(times), max(times)
    out['loaded_mb'] = w.memory('VmHWM')
    out['long_s'] = w.ask('translate', text=LONG, correct=True)['s']
    out['long_peak_mb'] = w.memory('VmHWM')
    w.ask('unload')
    out['unloaded_mb'] = w.memory()
    w.close()
    return out


def quality(work):
    w = Worker(work)
    w.ask('load')
    out = {}
    for correct in (False, True):
        for group, items in cases(read_queries()).items():
            answers = [(q, w.ask('translate', text=q, correct=correct)['answer'], a) for q, a in items]
            misses = [f'{q} > {t}' for q, t, a in answers if normal(t) not in a]
            out[group, correct] = (len(items) - len(misses), len(items), misses)
    w.close()
    return out


def cpu():
    text = Path('/proc/cpuinfo').read_text()
    name = next((x.split(':')[1].strip() for x in text.splitlines() if x.startswith('model name')), '?')
    return f'{name}, {os.cpu_count()} threads, Python {platform.python_version()}'


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--work', type=Path, default=HERE.parent / 'local' / 'bench')
    parser.add_argument('--misses', action='store_true', help='print every answer that was not accepted')
    parser.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        return worker(args.work)
    prepare(args.work)
    print(cpu())
    result = measure(args.work)
    for name, value in result.items():
        limit = LIMITS.get(name)
        verdict = '' if limit is None else f'  limit {limit}  {"OK" if value < limit else "OVER"}'
        print(f'{name:>13} {value:8.2f}{verdict}')
    for (group, correct), (good, total, misses) in quality(args.work).items():
        print(f'{group:>13} {"corrected" if correct else "as typed "} {good}/{total}')
        if args.misses:
            print('\n'.join('      ' + m for m in misses))


if __name__ == '__main__':
    main()
