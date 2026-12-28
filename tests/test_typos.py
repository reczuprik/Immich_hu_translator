import csv
import random
from pathlib import Path

import pytest
from word_list import LINES

from hu_search.language import Language
from hu_search.typos import NEAR, SWAP, one_typo
from hu_search.worker import english_for

ROOT = Path(__file__).resolve().parents[1]
WORDS = ROOT / 'models' / 'words.tsv'
LANGUAGE = Language(LINES)


@pytest.mark.req('SQ2')
@pytest.mark.parametrize(
    ('typed', 'meant'),
    [
        # accents left out
        ('ho', 'hó'),
        ('tuzijatek', 'tűzijáték'),
        ('kek to', 'kék tó'),  # `kek` and `to` are in the list too: typing mistakes and English
        ('tüzijáték', 'tűzijáték'),  # short instead of long
        # keyboard set to the other language
        ('kutza', 'kutya'),
        ('gzerek ay ember', 'gyerek az ember'),
        ('tuyijatek', 'tűzijáték'),  # and no accents
        # one typo
        ('kutyq', 'kutya'),  # the key next to it
        ('ktuya', 'kutya'),
        ('kuttya', 'kutya'),
        ('tűzijátk', 'tűzijáték'),
        ('gonba', 'gomba'),  # not `gonna`, which is English
        ('várr', 'vár'),
    ],
)
def test_the_model_gets_what_was_meant(typed, meant):
    assert LANGUAGE.corrected(typed) == meant


@pytest.mark.req('SQ2')
@pytest.mark.parametrize(
    'text',
    [
        'hat ember',
        'kérek',
        'levendulás',
        'levendulán',  # not in the list, but a known word with an ending
        'balaton',  # only in the English list
        'xqzzt',
        'kutya, 2023! (img_12) 🐕',
        '',
    ],
)
def test_a_correct_or_unknown_word_stays_as_typed(text):
    assert LANGUAGE.corrected(text) == text


def test_a_query_with_accents_is_changed_less():
    """Who types accents means the words without them."""
    lines = ['\t1000000\t1000000\n', 'bor\t10\t0\n', 'bőr\t300\t0\n', 'kék\t10\t0\n']
    assert Language(lines).corrected('bor') == 'bőr'
    assert Language(lines).corrected('kék bor') == 'kék bor'


@pytest.mark.req('SQ2')
@pytest.mark.parametrize('typed', ['Kutza', 'kutyq', 'kutyq a hoban', 'nagz kutza'])
def test_typos_are_still_hungarian(typed):
    assert LANGUAGE.is_hungarian(typed)


@pytest.mark.req('SQ3')
@pytest.mark.parametrize('text', ['dgo', 'sunste', 'the dgo', 'girl witj dog', 'cafe'])
def test_english_with_a_typo_is_not_hungarian(text):
    assert not LANGUAGE.is_hungarian(text)


def test_an_unknown_word_with_hungarian_letters_is_hungarian():
    """Many compounds are in no list."""
    assert LANGUAGE.is_hungarian('kürtőskalács')
    assert english_for('kürtőskalács', LANGUAGE, lambda text: f'<{text}>') == '<kürtőskalács>'


def test_a_fixed_word_is_not_corrected_first():
    assert english_for('part', LANGUAGE, lambda text: f'<{text}>') == 'shore'
    assert (
        english_for('nqp', LANGUAGE, lambda text: f'<{text}>') is None
    )  # three letters: too many neighbours


def test_keyboard():
    assert {'l', 'á', 'p', 'ő'} <= NEAR['é']  # its row, and the row above
    assert 'y' in NEAR['z'] and 'z' in NEAR['y']
    assert all(a in NEAR[b] for a in NEAR for b in NEAR[a])
    assert 'zebra'.translate(SWAP) == 'yebra'


def test_a_typo_explained_by_the_keyboard_counts_more():
    found = {}
    for word, weight in one_typo('kutyq'):
        found[word] = max(weight, found.get(word, 0))
    assert found['kutya'] == 1 > found['kutyo'] > 0
    assert found['ktuyq'] == found['kutyqa'] == 1


def test_any_text_gets_an_answer():
    """An exception would end the translator and stop translation for a minute."""
    letters = 'aáeéoöőuüűyzkt \u0301\u0130ßŁñ한กﬁǆ012-_\'"🐕\n'
    rng = random.Random(1)
    for _ in range(3000):
        text = ''.join(rng.choices(letters, k=rng.randrange(12)))
        english_for(text, LANGUAGE, str)
        LANGUAGE.corrected(text)


# kind -> (queries, at least this many corrected exactly), both invented sets together
FLOORS = {'keep': (46, 44), 'accents': (28, 20), 'swap': (22, 21), 'typo': (40, 32)}


@pytest.mark.req('SQ2')
@pytest.mark.skipif(not WORDS.exists(), reason='no word list: run scripts/prepare_model.py')
def test_the_real_word_list():
    with open(WORDS, encoding='utf-8') as lines:
        language = Language(lines)
    rows = []
    for name in ('typo_queries.csv', 'typo_queries_check.csv'):
        with open(ROOT / 'tests' / name, encoding='utf-8', newline='') as handle:
            rows += csv.DictReader(handle)
    for kind, (total, floor) in FLOORS.items():
        chosen = [r for r in rows if r['kind'] == kind]
        misses = [r['typed'] for r in chosen if language.corrected(r['typed']) != r['meant']]
        assert len(chosen) == total
        assert total - len(misses) >= floor, f'{kind}: {misses}'
