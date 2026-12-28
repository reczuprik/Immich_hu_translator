import sys
from pathlib import Path

import pytest
from word_list import LINES

from hu_search.language import Language
from hu_search.photo_words import PHOTO_WORDS
from hu_search.worker import LONGEST, english_for

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from prepare_model import merge  # noqa: E402

LANGUAGE = Language(LINES)


def marked(text):
    """Stands in for the model; shows what the model was given."""
    return f'<{text}>'


@pytest.mark.req('SQ3')
@pytest.mark.parametrize(
    'text',
    [
        'dog',
        'sunset',
        'girl with hat',
        'red hat',  # a word shared with Hungarian does not decide alone
        'white van',
        'the sun',
        'café',
        'must',  # Hungarian too, but too rare there
        'Dog in the VAN ',
        'xqzzt',  # in neither list
        '',
        '  ',
        '2023',
        '🐕',
        'IMG_2023.jpg',
    ],
)
def test_english_and_unknown_text_is_left_as_typed(text):
    assert english_for(text, LANGUAGE, marked) is None


@pytest.mark.parametrize(
    'text',
    [
        'kutya',
        'piros kutya',
        'hold a tó felett',
        'tó',  # not a way to write "to"
        'sün',  # nor "sun"
        'ho',  # accent left out
        'hat ember',
    ],
)
def test_hungarian_goes_to_the_model(text):
    assert english_for(text, LANGUAGE, marked) == f'<{text}>'


@pytest.mark.req('SQ3')
@pytest.mark.parametrize('text', ['hat', 'fog', 'ember'])
def test_a_single_shared_word_is_hungarian(text):
    assert english_for(text, LANGUAGE, marked) == f'<{text}>'


@pytest.mark.parametrize('text', ['Piros Kutya', 'PIROS KUTYA', ' piros\n kutya ', 'piros kutya'])
def test_the_model_gets_lower_case_and_single_spaces(text):
    assert english_for(text, LANGUAGE, marked) == '<piros kutya>'


def test_accents_typed_as_two_characters_are_the_same_word():
    assert english_for('to\u0301', LANGUAGE, marked) == '<t\u00f3>'


def test_fixed_words_count_only_when_they_are_the_whole_search():
    assert english_for('Nap', LANGUAGE, marked) == 'sun'
    assert english_for('piros nap', LANGUAGE, marked) == '<piros nap>'
    assert english_for('van', LANGUAGE, marked) is None  # the same word in English: left as typed


def test_fixed_words_can_be_found():
    """A key with a capital or a wrong accent form would never match."""
    for hungarian, english in PHOTO_WORDS.items():
        language = Language(['\t1000\t1000\n', f'{hungarian}\t10\t0\n'])
        assert english_for(hungarian, language, marked) == (None if english == hungarian else english)


@pytest.mark.parametrize('answer', ['Kutya', ' kutya ', '', ' '])
def test_an_answer_that_adds_nothing_leaves_the_text_as_typed(answer):
    assert english_for('Kutya', LANGUAGE, lambda text: answer) is None


def test_very_long_text_is_left_alone():
    assert english_for('kutya ' * (LONGEST // 6), LANGUAGE, marked)
    assert english_for('kutya ' * LONGEST, LANGUAGE, marked) is None


def test_word_lists_are_merged_with_the_size_of_the_whole_lists():
    lines = list(merge(['kutya 100\n', 'hat 50\n', "x' 40\n", 'elirt 3\n'], ['hat 70\n', 'dog 60\n']))
    assert lines[0] == '\t193\t130\n'
    assert sorted(lines[1:]) == ['dog\t0\t60\n', 'hat\t50\t70\n', 'kutya\t100\t0\n']
    assert Language(lines).is_hungarian('kutya')
