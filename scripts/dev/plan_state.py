"""Where the plan stands, in a few lines. The session hook prints it, so a new chat does not read the plan.

    python3 scripts/dev/plan_state.py [--next N]
    python3 scripts/dev/plan_state.py --step [S5]      # the full section-1 row
    python3 scripts/dev/plan_state.py --details [S5]   # the section-5 block

The plan is the ``docs/IMPL_R<n>.md`` with the highest number. Next = an open step whose Needs are all done; a step that
continues the last done one comes first, then table order. Size ``open`` = ongoing, never offered as next. Columns are
found by header name. Standard library only, so it runs before anything is installed.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STEP = r'S\d+[a-z]?'


def newest_plan(docs=ROOT / 'docs'):
    plans = [p for p in docs.glob('IMPL_R*.md') if re.fullmatch(r'IMPL_R\d+\.md', p.name)]
    return max(plans, key=lambda p: int(p.stem[6:]), default=docs / 'IMPL_R1.md')


PLAN = newest_plan()
ROUND = PLAN.stem[5:]


def cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def rows_of(text):
    """Section-1 rows as dicts keyed by column name."""
    rows, inside, header = [], False, None
    for line in text.splitlines():
        if line.startswith('## '):
            inside = line.startswith('## 1.')
        elif inside and line.startswith('| Step |'):
            header = cells(line)
        elif inside and header and re.match(rf'\| {STEP} \|', line):
            values = cells(line)
            if len(values) != len(header):
                raise ValueError(f'{values[0]}: {len(values)} cells, the header has {len(header)}')
            rows.append(dict(zip(header, values, strict=True)))
    return rows


def is_done(row):
    return row['State'].startswith('done')


def ready(rows, last=None):
    """(steps that can start now, ongoing steps)."""
    done = {r['Step'] for r in rows if is_done(r)}
    todo = [r for r in rows if not is_done(r)]
    ongoing = [r for r in todo if r['Size'].lower() == 'open']
    can = [r for r in todo if r not in ongoing and set(re.findall(rf'\b{STEP}\b', r['Needs'])) <= done]
    return sorted(can, key=lambda r: last not in re.findall(rf'\b{STEP}\b', r['Needs'])), ongoing


def title(row):
    """The bold lead of the Content cell, else its first 90 characters."""
    bold = re.match(r'\*\*(.+?)\*\*', row['Content'])
    return (bold.group(1) if bold else row['Content'][:90]).rstrip('.:')


def summary(rows, count=2, last=None):
    can, ongoing = ready(rows, last)
    left = [r for r in rows if not is_done(r)]
    lines = [f'{r["Step"]} {title(r)} - {r["Model"]} [{r["State"]}]' for r in can[:count]]
    if lines:
        lines[0] = 'Next: ' + lines[0]
    else:
        lines = [
            'Next: none (' + ('blocked: no open step has its Needs done' if left else 'plan finished') + ')'
        ]
    if ongoing:
        lines.append('Ongoing: ' + ', '.join(r['Step'] for r in ongoing))
    return [*lines, f'Steps left: {len(left)} of {len(rows)}']


def normal(step):
    return 'S' + step.strip().lstrip('sS').lower()


def brief(rows, step):
    row = next((r for r in rows if r['Step'] == step), None)
    return [f'{k}: {v}' for k, v in row.items()] if row else [f'{step}: no such step in section 1']


def details(text, step):
    lines = text.splitlines()
    start = next((i for i, x in enumerate(lines) if re.match(rf'#### {step}\b', x)), None)
    if start is None:
        return [f'{step}: no section-5 details; the section-1 row is the spec']
    end = next((i for i in range(start + 1, len(lines)) if re.match(r'#{2,4} ', lines[i])), len(lines))
    return lines[start:end]


def git(*args):
    run = subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True)
    return run.stdout.strip() if run.returncode == 0 else ''


def last_done(rows):
    done = {r['Step'] for r in rows if is_done(r)}
    for subject in git('log', '-200', '--format=%s').splitlines():
        m = re.match(rf'{ROUND}-({STEP})\b', subject)
        if m and m.group(1) in done:
            return m.group(1)
    return None


def option(argv, name):
    """The value after ``name``, '' when it has none, None when the option is absent."""
    if name not in argv:
        return None
    rest = argv[argv.index(name) + 1 :]
    return rest[0] if rest else ''


def main(argv):
    text = PLAN.read_text(encoding='utf-8')
    rows = rows_of(text)
    last = last_done(rows)
    for name in ('--step', '--details'):
        value = option(argv, name)
        if value is None:
            continue
        can = ready(rows, last)[0]
        step = normal(value) if value else (can[0]['Step'] if can else None)
        if not step:
            print('no step can start now')
        else:
            print('\n'.join(brief(rows, step) if name == '--step' else details(text, step)))
        return 0
    print(
        f'Branch: {git("branch", "--show-current") or "detached"} | last: {git("log", "-1", "--format=%h %s")[:110] or "no commits"}'
    )
    print(f'Plan: docs/{PLAN.name} | findings: docs/REVIEW_{ROUND}.md | commits: {ROUND}-S<n>: ...')
    print('\n'.join(summary(rows, int(option(argv, '--next') or 2), last)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
