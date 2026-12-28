"""The one check to run before a commit: ruff, format, requirement links, privacy guard, tests.

uv run python check.py     exit code 0 = ALL GREEN
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'tests'))
from REQUIREMENTS import REQUIREMENTS, STATES  # noqa: E402

PRIVATE = {
    'private IP address': r'\b(?:10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}\b',
    'e-mail address': r'\b[\w.+-]+@(?!example\.|users\.noreply\.)[\w-]+\.[a-z]{2,}\b',
}
ALLOWED = {'noreply@anthropic.com'}


def requirement_problems(requirements, sources):
    """``sources``: name -> test source text."""
    named = {}
    for name, text in sources.items():
        for args in re.findall(r'^@pytest\.mark\.req\(([^)]*)\)', text, re.M):
            for req in re.findall(r'[\'"]([A-Z]+\d+)[\'"]', args):
                named.setdefault(req, name)
    out = [f'{r}: unknown state {s!r}' for r, (s, _) in requirements.items() if s not in STATES]
    out += [
        f'{r}: built, but no test names it'
        for r, (s, _) in requirements.items()
        if s == 'built' and r not in named
    ]
    return out + [f'{name}: unknown requirement {r}' for r, name in named.items() if r not in requirements]


def privacy_problems(files):
    """``files``: tracked path -> text."""
    out = [f'{name}: files in local/ are private' for name in files if name.startswith('local/')]
    for name, text in files.items():
        for kind, pattern in PRIVATE.items():
            # the value itself is not printed: this output may be pasted elsewhere
            hits = [m for m in re.finditer(pattern, text) if m.group() not in ALLOWED]
            out += [f'{name}:{text.count(chr(10), 0, m.start()) + 1}: {kind}' for m in hits]
    return out


def tracked_files():
    """Tracked files and new ones git would add."""
    cmd = ['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard']
    names = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True).stdout.split('\0')
    return {
        n: (ROOT / n).read_text(encoding='utf-8', errors='replace')
        for n in names
        if n and (ROOT / n).is_file()
    }


def tool(*args):
    run = subprocess.run([sys.executable, '-m', *args], cwd=ROOT, capture_output=True, text=True)
    return run.returncode == 0, (run.stdout + run.stderr).strip().splitlines()


def main():
    tests = {p.name: p.read_text(encoding='utf-8') for p in sorted((ROOT / 'tests').glob('test_*.py'))}
    requirements = requirement_problems(REQUIREMENTS, tests)
    privacy = privacy_problems(tracked_files())
    stages = [
        ('ruff', *tool('ruff', 'check', '--output-format', 'concise', '.')),
        ('format', *tool('ruff', 'format', '--check', '.')),
        ('requirements', not requirements, requirements),
        ('privacy', not privacy, privacy),
        ('tests', *tool('pytest', '-q', '--tb=short')),
    ]
    for name, ok, lines in stages:
        print(f'[{"PASS" if ok else "FAIL"}] {name}' + (f' - {lines[-1]}' if ok and lines else ''))
        if not ok:
            print('\n'.join('    ' + line for line in lines[-40:]))
    green = all(ok for _, ok, _ in stages)
    print('ALL GREEN' if green else 'FAILURES')
    return 0 if green else 1


if __name__ == '__main__':
    sys.exit(main())
