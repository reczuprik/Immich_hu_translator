---
name: done
description: Close the current plan step - checks, plan row, commit, push, merge into main, hand-off lines. Use when the user types /done, "close the step", "finish up", or when the step started with /go is built.
---

# /done - close a plan step

Argument: `$ARGUMENTS` (the step ID; empty = the step this chat worked on).

1. `uv run python check.py` must end with `ALL GREEN`. Fix failures first; never skip or weaken a test for it.
2. Requirements the step delivered are `built` in `tests/REQUIREMENTS.py`. Findings are in `docs/REVIEW_R<n>.md`.
3. Set the State cell of the step's row to `done (R<n>-<step>)`, in the same commit as the work. A design step or user
   gate only after the user's OK.
4. Read `git status --short` and the staged diff for anything private (the guard only knows addresses
   and e-mails). Commit `R<n>-<step>: ...` with the session trailer.
5. Push the session's assigned branch: `git push -u origin <session-branch>`. Then bring it into `main`:
   `git fetch origin main`, `git merge --no-edit origin/main` (after a merge with changes, repeat step 1),
   `git push origin HEAD:main`. It must be a fast-forward; if rejected, fetch and merge again, at most 3 times. Never
   force-push, never tag. If `main` does not exist on the remote yet, the same push creates it.
6. Final reply, short: what was built, the check result, what was not run or not verified, the new `main` hash, then the
   two lines from `python3 scripts/dev/plan_state.py --next 1 | grep -E '^(Next|Steps left)'`, with one sentence why, and
   "start it in a fresh chat with /go".
