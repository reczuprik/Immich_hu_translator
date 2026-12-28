"""What a typed word could have been meant to be, and how well the Hungarian keyboard explains it (ADR-0002, point 6).

Only letters and keys; how common the words are is known in language.py, which weighs the possibilities.
"""

import re
from collections.abc import Iterator

SHORTEST, LONGEST = 4, 30  # letters; shorter words have too many neighbours, longer ones cost too much time
UNLIKELY = 0.03  # a typo that the keyboard does not explain, against one that it does
SWAP = str.maketrans('yz', 'zy')  # Hungarian and English keyboards differ there

# The Hungarian keyboard: the letters of each row, and how far the row starts to the right (in keys)
ROWS = (('0123456789öüó', 0), ('qwertzuiopőú', 1.5), ('asdfghjkléáű', 1.75), ('íyxcvbnm', 1.25))
PLACE = {key: (start + i, row) for row, (keys, start) in enumerate(ROWS) for i, key in enumerate(keys)}
PLAIN = str.maketrans('áéíóöőúüű', 'aeiooouuu')
LETTERS = 'aábcdeéfghiíjklmnoóöőpqrstuúüűvwxyz'
ACCENTED = re.compile('[áéíóöőúüű]')
NEAR = {  # key -> the keys around it
    key: {
        other for other, (x2, y2) in PLACE.items() if other != key and abs(x - x2) <= 1 and abs(y - y2) <= 1
    }
    for key, (x, y) in PLACE.items()
}
NEAR['y'] = NEAR['y'] | {'z'}
NEAR['z'] = NEAR['z'] | {'y'}


def one_typo(word: str) -> Iterator[tuple[str, float]]:
    """Everything at one typo from ``word``, with how well the keyboard explains it (at most 1)."""
    if not SHORTEST <= len(word) <= LONGEST:
        return
    for i in range(len(word) + 1):
        before, after = word[:i], word[i:]
        for letter in LETTERS:
            yield before + letter + after, 1  # a letter left out
        if not after:
            return
        near = NEAR.get(word[i], set())
        beside = set(word[max(i - 1, 0) : i] + word[i + 1 : i + 2])
        yield before + after[1:], 1 if word[i] in beside or near & beside else UNLIKELY  # one too many
        if len(after) > 1:
            yield before + after[1] + after[0] + after[2:], 1  # two in the wrong order
        for letter in LETTERS:
            if letter != word[i]:
                yield before + letter + after[1:], 1 if letter in near else UNLIKELY  # a wrong one


def contradicted(typed: str, meant: str) -> int:
    """How many typed accents ``meant`` does not have. Short instead of long (ö for ő) only counts as left out."""
    return sum(
        a != b and a != a.translate(PLAIN) and a + b not in ('öő', 'őö', 'üű', 'űü')
        for a, b in zip(typed, meant, strict=True)
    )


# Endings that make a word the list may not have from one that it has. The model knows them, so such a word can stay.
ENDINGS = (  # noqa: SIM905 - one word per line would hide the list
    'a e á é i k n t ó ő ja je ai ei ak ek ok ök on en ön at et ot öt ban ben ba be ból ből ra re ról '
    'ről nál nél hoz hez höz tól től nak nek val vel ig ért ás és ása ése ós ős kor ozó ező öző ozás '
    'ezés özés'
).split()


def stems(word: str) -> Iterator[str]:
    for ending in ENDINGS:
        stem = word.removesuffix(ending)
        if stem != word and len(stem) >= SHORTEST and stem[-1] != ending[0]:
            yield stem
            if stem[-1] in 'áé':  # levendula, levendulán
                yield stem[:-1] + stem[-1].translate(PLAIN)
