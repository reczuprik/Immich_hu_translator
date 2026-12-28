"""The workflow tools and guards themselves."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts' / 'dev')]

import check  # noqa: E402
import next_id  # noqa: E402
import plan_state  # noqa: E402

HEAD = (
    '| Step | Content | Kind | Model | Size | Needs | Req IDs | State |\n|---|---|---|---|---|---|---|---|\n'
)


def plan(*rows):
    return (
        '## 1. Steps\n' + HEAD + '\n'.join(rows) + '\n\n## 5. Step details\n\n#### S1\none\n\n#### S10\nten\n'
    )


def row(step, needs='-', state='open', size='S'):
    return f'| {step} | **Title {step}.** more | x | Sonnet | {size} | {needs} | - | {state} |'


@pytest.mark.req('WF1')
def test_next_step_has_its_needs_done():
    rows = plan_state.rows_of(plan(row('S1', state='done (R1-S1)'), row('S2', 'S3'), row('S3', 'S1')))
    assert plan_state.summary(rows) == ['Next: S3 Title S3 - Sonnet [open]', 'Steps left: 2 of 3']


@pytest.mark.req('WF1')
def test_continuation_of_the_last_step_comes_first_and_ongoing_is_not_next():
    done = [row('S1', state='done'), row('S2', state='done')]
    rows = plan_state.rows_of(plan(*done, row('S3', 'S1', size='open'), row('S4', 'S1'), row('S5', 'S2')))
    can, ongoing = plan_state.ready(rows, last='S2')
    assert [r['Step'] for r in can] == ['S5', 'S4']
    assert [r['Step'] for r in ongoing] == ['S3']


@pytest.mark.req('WF1')
def test_a_blocked_plan_is_not_called_finished():
    assert 'blocked' in plan_state.summary(plan_state.rows_of(plan(row('S1', 'S2'), row('S2', 'S1'))))[0]
    assert 'finished' in plan_state.summary(plan_state.rows_of(plan(row('S1', state='done'))))[0]


@pytest.mark.req('WF1')
def test_details_match_the_exact_step_and_a_broken_row_is_loud():
    assert plan_state.details(plan(row('S1')), 'S1')[:2] == ['#### S1', 'one']
    with pytest.raises(ValueError, match='S1'):
        plan_state.rows_of(plan('| S1 | a | b |'))


@pytest.mark.req('WF1')
def test_the_real_plan_is_consistent():
    rows = plan_state.rows_of(plan_state.PLAN.read_text(encoding='utf-8'))
    ids = [r['Step'] for r in rows]
    assert ids and len(ids) == len(set(ids))
    for r in rows:
        assert set(plan_state.re.findall(rf'\b{plan_state.STEP}\b', r['Needs'])) <= set(ids), r['Step']
        for req in plan_state.re.findall(r'\b[A-Z]{2}\d+\b', r['Req IDs']):
            assert req in check.REQUIREMENTS, f'{r["Step"]} names {req}'


@pytest.mark.req('WF2')
def test_requirement_check():
    source = "@pytest.mark.req('AA1')\ndef test_x(): ...\n"
    assert check.requirement_problems({'AA1': ('built', '')}, {'t.py': source}) == []
    assert check.requirement_problems({'AA1': ('planned', '')}, {}) == []
    assert 'no test' in check.requirement_problems({'AA1': ('built', '')}, {})[0]
    assert 'unknown requirement' in check.requirement_problems({}, {'t.py': source})[0]


@pytest.mark.req('WF3')
def test_next_id_is_above_every_used_one():
    assert next_id.next_id('SQ', ['SQ1 SQ3', 'SQ12 XSQ99']) == 'SQ13'
    assert next_id.next_id('R1-', ['R1-2, commit R1-S9']) == 'R1-3'
    assert next_id.next_id('ZZ', ['']) == 'ZZ1'


@pytest.mark.req('PV1')
def test_privacy_guard():
    ip, mail = '.'.join(['192', '168', '1', '5']), 'someone' + '@' + 'mail.hu'
    problems = check.privacy_problems({'a.md': f'x\n{ip}', 'b.md': mail, 'local/q.txt': 'x'})
    assert [p.split(' ')[0] for p in problems] == ['local/q.txt:', 'a.md:2:', 'b.md:1:']
    assert not any(ip in p or mail in p for p in problems)
    assert check.privacy_problems({'ok.md': '127.0.0.1 0.0.0.0 noreply@anthropic.com v4.0.1'}) == []
