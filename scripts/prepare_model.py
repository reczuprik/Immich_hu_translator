"""Fetch the translation model and the word lists, and turn them into the folder the service reads.

    uv run python scripts/prepare_model.py [--out models] [--downloads DIR]

Runs when the image is built, never at runtime (SF4). Downloads 340 MB; the result is about 90 MB.
Model: OPUS-MT (CC-BY 4.0). Word lists: FrequencyWords (CC-BY-SA 4.0). A file with another checksum is refused.
"""

import argparse
import hashlib
import tempfile
import urllib.request
import zipfile
from pathlib import Path

WORDS = 'https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/'
FILES = {  # name -> (address, SHA-256)
    'model.zip': (
        'https://object.pouta.csc.fi/Tatoeba-MT-models/hun-eng/'
        'opusTCv20210807+bt_transformer-align_2022-03-13.zip',
        '718cceaa3b81515e9cb458651bf008286896fa3cab95e586a980455a3fc3cb01',
    ),
    'words.txt': (
        WORDS + 'hu/hu_full.txt',
        'd97b4e6017f16b1c0fc5c9bbb8a89e013adffd966c258951ed9067e0e0439689',
    ),
    'words_en.txt': (
        WORDS + 'en/en_full.txt',
        '7fea67ab954e2c01df6c608c9826e594cf36f8823b3243554f88245fb75dc506',
    ),
}
MIN_COUNT = 20  # rarer entries of the lists are mostly typos themselves


def fetch(folder: Path) -> None:
    for name, (url, expected) in FILES.items():
        path = folder / name
        if not path.exists():
            print(f'Downloading {name}...', flush=True)
            urllib.request.urlretrieve(url, folder / 'part')
            (folder / 'part').rename(path)
        with open(path, 'rb') as handle:
            found = hashlib.file_digest(handle, 'sha256').hexdigest()
        if found != expected:
            raise SystemExit(f'{path}: SHA-256 is {found}, expected {expected}')


def read_list(lines) -> tuple[dict[str, int], int]:
    """'word count' lines, most frequent first -> the words worth keeping, and the size of the whole list."""
    kept, size = {}, 0
    for line in lines:
        word, count = line.rsplit(' ', 1)
        size += int(count)
        if int(count) >= MIN_COUNT and word.isalpha():
            kept[word] = int(count)
    return kept, size


def merge(hungarian_lines, english_lines):
    """The lines of words.tsv, as hu_search.language.Language reads them."""
    (hungarian, hungarian_size), (english, english_size) = (
        read_list(hungarian_lines),
        read_list(english_lines),
    )
    yield f'\t{hungarian_size}\t{english_size}\n'
    for word in hungarian | english:
        yield f'{word}\t{hungarian.get(word, 0)}\t{english.get(word, 0)}\n'


def convert(archive: Path, out: Path) -> None:
    from ctranslate2.converters import OpusMTConverter

    with tempfile.TemporaryDirectory() as folder:
        with zipfile.ZipFile(archive) as files:
            files.extractall(folder)
        OpusMTConverter(folder).convert(str(out), quantization='int8', force=True)
        for name in ('source.spm', 'target.spm', 'LICENSE'):
            (out / name).write_bytes((Path(folder) / name).read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--out', type=Path, default=Path('models'))
    parser.add_argument('--downloads', type=Path, help='keep the downloaded files here')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        downloads = args.downloads or Path(temporary)
        downloads.mkdir(parents=True, exist_ok=True)
        fetch(downloads)
        convert(downloads / 'model.zip', args.out)  # empties the folder first
        with (
            open(downloads / 'words.txt', encoding='utf-8') as hungarian,
            open(downloads / 'words_en.txt', encoding='utf-8') as english,
            open(args.out / 'words.tsv', 'w', encoding='utf-8') as out,
        ):
            out.writelines(merge(hungarian, english))
    print(f'Ready: {args.out}')


if __name__ == '__main__':
    main()
