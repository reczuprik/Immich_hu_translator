"""Prove that tests fail on the old code and pass on the new one (rule: bug -> repro + class test).

    uv run python scripts/dev/prove_fails.py tests/test_x.py::test_repro [--old REF] -- hu_search/a.py

The files after ``--`` (the fix) go back to their state in REF (default HEAD) for one run, then are restored.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def passes(test):
    cmd = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', test]
    return subprocess.run(cmd, cwd=ROOT, capture_output=True).returncode == 0


def main():
    argv = sys.argv[1:]
    if '--' not in argv:
        sys.exit(__doc__)
    cut = argv.index('--')
    parser = argparse.ArgumentParser()
    parser.add_argument('tests', nargs='+')
    parser.add_argument('--old', default='HEAD')
    args = parser.parse_args(argv[:cut])
    paths = [ROOT / name for name in argv[cut + 1 :]]
    saved = {p: p.read_bytes() for p in paths}
    try:
        for path in paths:
            name = path.relative_to(ROOT).as_posix()
            old = subprocess.run(['git', 'show', f'{args.old}:{name}'], cwd=ROOT, capture_output=True)
            if old.returncode:
                path.unlink()  # new with the fix
            else:
                path.write_bytes(old.stdout)
        old_pass = {t: passes(t) for t in args.tests}
    finally:
        for path, data in saved.items():
            path.write_bytes(data)
    ok = True
    for test in args.tests:
        new = passes(test)
        good = new and not old_pass[test]
        ok &= good
        print(
            f'{"OK" if good else "NOT PROVEN"}  {test}  old: {"pass" if old_pass[test] else "fail"}, new: {"pass" if new else "fail"}'
        )
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
