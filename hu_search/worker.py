"""The translator process: ``python -m hu_search.worker MODEL_DIR`` (ADR-0002, point 1).

Reads one JSON string per line, the typed text, and answers one JSON line: the English text, or null for "leave it".
It ends when its input closes. Its log lines never contain the text.
"""

import json
import os
import sys
import unicodedata
from collections.abc import Callable
from pathlib import Path

from hu_search.language import Language
from hu_search.photo_words import PHOTO_WORDS

LONGEST = 300  # characters; more is not a photo search, and would only use up the time limit


def english_for(text: str, language: Language, model: Callable[[str], str]) -> str | None:
    """None: forward the text as typed."""
    # lower case: a phone starts with a capital letter, and the model is worse at those
    cleaned = ' '.join(unicodedata.normalize('NFC', text).lower().split())
    if len(cleaned) > LONGEST or not language.is_hungarian(cleaned):
        return None
    meant = language.corrected(cleaned)
    english = PHOTO_WORDS.get(cleaned) or PHOTO_WORDS.get(meant) or model(meant).strip()
    return None if english.lower() in ('', cleaned) else english


def load(folder: Path) -> tuple[Language, Callable[[str], str]]:
    import ctranslate2
    import sentencepiece

    with open(folder / 'words.tsv', encoding='utf-8') as lines:
        language = Language(lines)
    source, target = (
        sentencepiece.SentencePieceProcessor(model_file=str(folder / name))
        for name in ('source.spm', 'target.spm')
    )
    translator = ctranslate2.Translator(str(folder), compute_type='int8', inter_threads=1, intra_threads=1)

    def model(text: str) -> str:
        result = translator.translate_batch(
            [source.encode(text, out_type=str)], beam_size=4, max_decoding_length=128, disable_unk=True
        )
        return target.decode(result[0].hypotheses[0])

    return language, model


def main() -> None:
    # Answers get their own copy of stdout; whatever a library prints goes to the log instead of between them
    answers = os.fdopen(os.dup(1), 'w', encoding='utf-8')
    os.dup2(2, 1)
    try:
        language, model = load(Path(sys.argv[1]))
    except Exception as failure:
        sys.exit(f'translator cannot load {sys.argv[1]}: {type(failure).__name__}: {failure}')
    try:
        for line in sys.stdin:
            print(json.dumps(english_for(json.loads(line), language, model)), file=answers, flush=True)
    except Exception as failure:
        sys.exit(f'translator failed: {type(failure).__name__}')  # a message could quote the text


if __name__ == '__main__':
    main()
