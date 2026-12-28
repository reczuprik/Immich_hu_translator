# Immich Hungarian search - notes for Claude

A small local service in front of Immich machine learning that turns Hungarian search text into English. Goals and
boundaries: `docs/BRIEF.md`. **This repo is public** and the tool is generic: nothing specific to one home
server or photo library in code or docs. No real family queries, addresses, host names, keys or e-mails, in
files or commit messages; private inputs go in `local/` (git-ignored).

## Where things are
- Plan: newest `docs/IMPL_R*.md` (rules section 0, steps 1, decisions 4, details 5). `python3 scripts/dev/plan_state.py`
  prints the next step; do not read the plan to find it. Findings: `docs/REVIEW_R1.md`.
- Service code `hu_search/`, tests `tests/`, requirements `tests/REQUIREMENTS.py`, decisions `docs/adr/`.
- Immich behaviour we depend on, with source files: `docs/adr/0001-*.md`. Check it again for a new Immich version.

## Workflow rules
1. **Branch:** work on the session's assigned branch; `/done` merges it into `main`. No force-push, no tags.
2. **Every feature** has an ID in `tests/REQUIREMENTS.py` and a test marked `@pytest.mark.req('ID')`; set it to `built` in
   the same commit.
3. **Bug: cause first.** Classify it as requirement gap, test gap or implementation error and name the evidence; without
   evidence call it a hypothesis. Then a repro test and a test for its class, both proven with `prove_fails.py`. The
   class goes in the commit message, a row in `docs/REVIEW_R1.md`.
4. **Refactor:** capture deterministic output before, require an exact match after. An intended difference needs the
   user's OK.
5. **Guards over prose:** a new rule becomes a check where possible.
6. **Module size:** split a module before it passes 400 lines; one person has to be able to maintain this.
7. **Model per work package:** Sonnet by default (`implementer`). Opus for core algorithms, design, unknown causes and
   anything Sonnet failed twice (`deep-fixer`), and for review (`reviewer`). Haiku runs checks (`checker`). Use agents
   only when the user asks for them or approved it for the step.
8. **Model check:** at step start compare the session model (`get_session`) with the step's Model column. On a mismatch
   say so in one line and wait.
9. **One step per chat.** No agent or loop drives several steps in a row.
10. **Hand-off:** a reply that closes a step ends with the two lines from `plan_state.py --next 1`:
    `Next: <step> <title> - <model> - <why>` and `Steps left: <n> of <total>`.
11. **Tokens:** read each file once per session; tail outputs; say before an expensive step.
12. **Evidence:** label key claims measured, sourced or guess. No limit is declared from a guess.

## Safety rules of the product
- Searches and background photo jobs pass through this service (uploads do not wait for it). A hang is worse than a
  crash: every wait has a limit, and `/ping` always answers.
- Images are forwarded byte for byte. The language tag is forwarded as sent (D-R1-5).
- Any failure in text handling forwards the original request.
- No network access at runtime except the configured Immich machine learning address.

## Commands
- `uv sync --extra dev` installs the versions pinned in `uv.lock`.
- `uv run python check.py` before every commit (ruff, format, requirements, privacy, tests). `uv run ruff format .` fixes
  the format.
- `python3 scripts/dev/plan_state.py [--next N | --step S5 | --details S5]`, `python3 scripts/dev/next_id.py finding|SQ`,
  `uv run python scripts/dev/prove_fails.py TESTS -- FIX_FILES`.

## Conventions
- Python 3.12+, single quotes, ruff line 110. A new runtime dependency needs a reason in an ADR.
- Commit message `R1-S<n>: ...` with the session trailer.
