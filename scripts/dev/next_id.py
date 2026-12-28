"""Next free ID: one above the highest used here or on origin/main, so an ID is never taken twice.

python3 scripts/dev/next_id.py finding   # R1-3
python3 scripts/dev/next_id.py SQ        # SQ4: a requirement prefix
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan_state import PLAN, ROOT, ROUND, git  # noqa: E402


def next_id(prefix, texts):
    used = [int(n) for text in texts for n in re.findall(rf'(?<![\w-]){re.escape(prefix)}(\d+)\b', text)]
    return f'{prefix}{max(used, default=0) + 1}'


def main(argv):
    if len(argv) != 1 or not (argv[0] == 'finding' or re.fullmatch(r'[A-Z]{2,4}', argv[0])):
        print(__doc__)
        return 2
    finding = argv[0] == 'finding'
    files = [f'docs/{PLAN.name}', f'docs/REVIEW_{ROUND}.md' if finding else 'tests/REQUIREMENTS.py']
    git('fetch', '-q', 'origin', 'main')
    texts = [(ROOT / f).read_text(encoding='utf-8') for f in files if (ROOT / f).exists()]
    texts += [git('show', f'origin/main:{f}') for f in files]
    print(next_id(f'{ROUND}-' if finding else argv[0], texts))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
