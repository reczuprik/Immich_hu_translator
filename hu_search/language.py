"""Is a search Hungarian? Compares how common each word is in Hungarian and in English (ADR-0002, point 5)."""

import math
import re
import unicodedata
from collections.abc import Iterable

WORD = re.compile(r'[^\W\d_]+')
# A single word that makes up at least this part of Hungarian text is Hungarian, however common in English (D-R1-9)
SHARED = 2e-5
CAP = 0.6  # no word decides alone in a query of several words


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
        self.unaccented = {}  # Hungarian, all spellings of the same letters together
        for line in lines:
            word, hungarian, english = line.split('\t')
            if count := int(hungarian):
                self.hungarian[word] = count
                key = plain(word)
                self.unaccented[key] = self.unaccented.get(key, 0) + count
            if count := int(english):
                self.english[word] = count

    def shares(self, word: str) -> tuple[float, float]:
        """The part of Hungarian and of English text that is this word."""
        if word in self.hungarian and word != plain(word):
            # `tó` is not a way to write the English `to`
            hungarian, english = self.hungarian[word], self.english.get(word, 0)
        else:
            key = plain(word)
            hungarian = self.unaccented.get(key, 0)
            english = self.english.get(word) or self.english.get(key, 0)
        return hungarian / self.sizes[0], english / self.sizes[1]

    def score(self, word: str) -> float:
        """Above 0: more common in Hungarian. 0: in neither list."""
        shares = self.shares(word)
        if not any(shares):
            return 0
        # a word missing from a list counts as seen once
        hungarian, english = (share or 1 / size for share, size in zip(shares, self.sizes, strict=True))
        return math.log10(hungarian / english)

    def is_hungarian(self, text: str) -> bool:
        words = words_of(text)
        if len(words) == 1:
            return self.shares(words[0])[0] >= SHARED or self.score(words[0]) > 0
        return sum(max(-CAP, min(CAP, self.score(word))) for word in words) > 0
