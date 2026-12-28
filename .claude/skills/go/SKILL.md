---
name: go
description: Start a plan step in a fresh chat - the next open step of the newest plan (docs/IMPL_R<n>.md), or the one given (/go S5). Use when the user types /go, "go", "go S5", "next step" or "start the next step".
---

# /go - start a plan step

Argument: `$ARGUMENTS` (a step ID such as `S5`; empty = the next open step).

1. Brief: `python3 scripts/dev/plan_state.py --step $ARGUMENTS`, then `--details` for the same step. Do not read the
   whole plan. If the step has no details and the row is not enough, write a few lines in section 5 first.
2. Model check: `get_session` without an ID; compare `session_context.model` with the Model column. On a mismatch: one
   line ("S5 wants Sonnet, this chat runs Opus - switch with /model or say go on") and stop until the user answers.
   Model `user` means a user gate: guide the user through it, one action at a time.
3. If State is `done` or a step in Needs is not done, say so in one line and stop.
4. Read only the files the brief points to, each once.
5. Reply with at most 6 lines: goal, files, requirement IDs, test plan, open questions. Ask only for a real decision;
   otherwise start in the same turn.
6. While building: IDs from `scripts/dev/next_id.py`; every feature with its requirement and test; every bug by
   CLAUDE.md rule 3; anything on the home server as one command for the user at a time.
7. A design step ends with the user's OK before it is closed. When the step is built, run `/done`.
