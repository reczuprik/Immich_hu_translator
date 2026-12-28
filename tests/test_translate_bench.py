import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import translate_bench as bench  # noqa: E402

# invented counts, most frequent first; the last two are below MIN_COUNT
WORDS = ['vár 900', 'kutya 800', 'tűzijáték 50', 'var 30', 'kuyta 3', 'ritka 2']


@pytest.mark.parametrize(
    ('typed', 'expected'),
    [
        ('kutya', 'kutya'),
        ('tuzijatek', 'tűzijáték'),  # accents restored
        ('var', 'vár'),  # the more frequent spelling
        ('kuyta', 'kutya'),  # swapped letters; the rare entry is not trusted
        ('kutyq', 'kutya'),  # wrong letter
        ('ritka', 'ritka'),  # unknown stays as typed
        ('Kutya VAR', 'kutya vár'),
    ],
)
def test_corrector(typed, expected):
    assert bench.Corrector(WORDS)(typed) == expected


def test_answers_differ_only_by_meaning():
    assert bench.normal('A Dog in the snow.') == bench.normal('dog in snow')
    assert bench.normal('dog') != bench.normal('dogs')


def test_query_list_is_usable():
    rows = bench.read_queries()
    groups = bench.cases(rows)
    assert len(rows) >= 40
    assert all(1 <= len(r['hu'].split()) <= 4 for r in rows)
    assert all(r['typo'] != r['hu'] and r['en'] and None not in r for r in rows)
    assert all(query and accepted for items in groups.values() for query, accepted in items)
    assert all(query == bench.plain(query) for query, _ in groups['no accents'])
