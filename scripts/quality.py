"""Score the language decision, the correction and the translation on our invented queries, with the real model.

    uv run python scripts/quality.py [--model models] [--misses]

Needs the folder made by scripts/prepare_model.py. Case, articles and punctuation do not count as a difference.
"""

import argparse
import csv
from pathlib import Path

from translate_bench import normal

from hu_search.language import plain
from hu_search.worker import english_for, load

ROOT = Path(__file__).resolve().parents[1]


def rows(name):
    with open(ROOT / name, encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--model', type=Path, default=ROOT / 'models')
    parser.add_argument('--misses', action='store_true', help='print every miss')
    args = parser.parse_args()
    language, model = load(args.model)

    def report(name, total, misses):
        print(f'{name:<42}{total - len(misses):>4}/{total}')
        if args.misses and misses:
            print('      ' + ', '.join(misses))

    for name in ('language_queries', 'language_phrases', 'language_fresh'):
        queries = rows(f'tests/{name}.csv')
        hungarian = [r['query'] for r in queries if r['language'] == 'hu']
        english = [r['query'] for r in queries if r['language'] == 'en']
        report(f'{name}: Hungarian', len(hungarian), [q for q in hungarian if not language.is_hungarian(q)])
        accentless = [plain(q) for q in hungarian]
        report(
            f'{name}: no accents', len(accentless), [q for q in accentless if not language.is_hungarian(q)]
        )
        report(f'{name}: English', len(english), [q for q in english if language.is_hungarian(q)])
    for name in ('tests/photo_words.csv', 'tests/photo_words_check.csv', 'scripts/translate_queries.csv'):
        misses, queries = [], rows(name)
        for row in queries:
            answer = english_for(row['hu'], language, model)
            accepted = [normal(a) for a in (*row['en'].split('|'), *row.get('also', '').split('|')) if a]
            if normal(answer or row['hu']) not in accepted:
                misses.append(f'{row["hu"]} > {answer}')
        report(f'{Path(name).stem}: translated', len(queries), misses)
    for name in ('typo_queries', 'typo_queries_check'):
        queries = rows(f'tests/{name}.csv')
        for kind in dict.fromkeys(r['kind'] for r in queries):
            misses = []
            chosen = [r for r in queries if r['kind'] == kind]
            for row in chosen:
                answer = english_for(row['typed'], language, model) or row['typed']
                expected = english_for(row['meant'], language, model) or row['meant']
                if normal(answer) not in (normal(expected), normal(model(row['meant']))):
                    misses.append(f'{row["typed"]} > {answer}')
            report(f'{name}: {kind}, same English', len(chosen), misses)


if __name__ == '__main__':
    main()
