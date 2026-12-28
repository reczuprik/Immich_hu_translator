"""Is a search Hungarian, and which words were meant? Both from how common words are (ADR-0002, points 5 and 6)."""

import math
import re
import unicodedata
from collections.abc import Iterable

from hu_search.typos import ACCENTED, SWAP, contradicted, one_typo, stems

WORD = re.compile(r'[^\W\d_]+')
# A single word that makes up at least this part of Hungarian text is Hungarian, however common in English (D-R1-9)
SHARED = 2e-5
CAP = 0.6  # no word decides alone in a query of several words
GUESS_CAP = (
    0.3  # a word in neither list, judged by what it may have been meant to be, counts less than a known one
)
NOISE = 1e-7  # an English word rarer than this may be a typo in the list
# How likely each kind of mistake is, against typing the word as it is. A more common word wins only by more than this.
ACCENT_LEFT_OUT = 1 / 10
ACCENT_LEFT_OUT_ONCE = 1 / 100  # the query has accents elsewhere
ACCENT_WRONG = 1 / 100  # for each letter
SWAPPED = 1 / 100
TYPO = 1 / 10_000
ENDING = 1 / 1000  # a known word with an ending that the list does not have
ENGLISH_ONLY = 0.1  # what an English count is worth for a word that the Hungarian list does not have


def plain(word: str) -> str:
    """Without accents."""
    return ''.join(c for c in unicodedata.normalize('NFD', word) if not unicodedata.combining(c))


def words_of(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize('NFC', text).lower())


class Language:
    def __init__(self, lines: Iterable[str]):
        """``lines``: 'word<TAB>count in Hungarian<TAB>count in English'. The first line has the size of both lists."""
        lines = iter(lines)
        _, hungarian, english = next(lines).split('\t')
        self.sizes = int(hungarian), int(english)
        self.hungarian, self.english = {}, {}
        self.spellings = {}  # letters without accents -> the Hungarian words written with them, one string
        for line in lines:
            word, hungarian, english = line.split('\t')
            if count := int(hungarian):
                self.hungarian[word] = count
                key = plain(word)
                self.spellings[key] = f'{self.spellings[key]} {word}' if key in self.spellings else word
            if count := int(english):
                self.english[word] = count

    def unaccented(self, key: str) -> int:
        """Hungarian count, all spellings of the same letters together."""
        return sum(self.hungarian[word] for word in self.spellings.get(key, '').split())

    def known(self, word: str) -> bool:
        spellings = self.spellings.get(plain(word), '').split()
        return (
            any(not contradicted(word, other) for other in spellings)
            or self.english.get(word, 0) > NOISE * self.sizes[1]
        )

    def shares(self, word: str) -> tuple[float, float]:
        """The part of Hungarian and of English text that is this word, or what it was probably meant to be."""
        key = plain(word)
        if not self.known(word):
            if self.known(swapped := word.translate(SWAP)):
                return self.shares(swapped)
            if near := [(plain(other), weight) for other, weight in one_typo(word)]:
                hungarian = max(self.unaccented(other) * weight for other, weight in near)
                english = max(self.english.get(other, 0) * weight for other, weight in near)
                return hungarian / self.sizes[0], english / self.sizes[1]
        if word in self.hungarian and word != key:
            # `tó` is not a way to write the English `to`
            hungarian, english = self.hungarian[word], self.english.get(word, 0)
        else:
            hungarian = self.unaccented(key)
            english = self.english.get(word) or self.english.get(key, 0)
        return hungarian / self.sizes[0], english / self.sizes[1]

    def score(self, word: str) -> float:
        """Above 0: more common in Hungarian. 0: in neither list."""
        shares = self.shares(word)
        if not any(shares):
            return CAP if ACCENTED.search(word) else 0  # many compounds are in no list
        # a word missing from a list counts as seen once
        hungarian, english = (share or 1 / size for share, size in zip(shares, self.sizes, strict=True))
        return math.log10(hungarian / english)

    def is_hungarian(self, text: str) -> bool:
        words = words_of(text)
        if len(words) == 1:
            return self.shares(words[0])[0] >= SHARED or self.score(words[0]) > 0
        total = 0
        for word in words:
            cap = CAP if self.known(word) or self.known(word.translate(SWAP)) else GUESS_CAP
            total += max(-cap, min(cap, self.score(word)))
        return total > 0

    def corrected(self, text: str) -> str:
        """A Hungarian query with accents and typos put right. Anything but words stays as typed."""
        left_out = ACCENT_LEFT_OUT if text == plain(text) else ACCENT_LEFT_OUT_ONCE
        return WORD.sub(lambda match: self.meant(match.group(), left_out), text)

    def meant(self, word: str, left_out: float) -> str:
        """The most likely word. ``left_out``: the chance that a missing accent is a mistake."""
        options = [(self.trusted(word), word), *self.spelled(word, 1, left_out)]
        options += self.spelled(word.translate(SWAP), SWAPPED, left_out)
        if word not in self.hungarian:
            options += [(self.trusted(stem) * ENDING, word) for stem in stems(word)]
            for other, weight in one_typo(word):
                options += self.spelled(other, TYPO * weight, left_out)
        return max(options, key=lambda option: option[0])[1]

    def trusted(self, word: str) -> float:
        """The Hungarian count, reduced for English words, which are mixed into the Hungarian list."""
        hungarian, english = self.hungarian.get(word, 0), self.english.get(word, 0)
        if not hungarian:
            return english * ENGLISH_ONLY
        return hungarian * min(1, hungarian / self.sizes[0] * self.sizes[1] / (english or 1))

    def spelled(self, word: str, chance: float, left_out: float) -> list[tuple[float, str]]:
        """Every Hungarian spelling of these letters, with its count times the chance that it was meant."""
        return [
            (
                self.trusted(other)
                * chance
                * (1 if other == word else left_out * ACCENT_WRONG ** contradicted(word, other)),
                other,
            )
            for other in self.spellings.get(plain(word), '').split()
        ]
