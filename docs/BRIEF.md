# Problem brief: Immich photo search in Hungarian (2026-12-28)

Owner: the user. This is the agreed source for the goals; requirement IDs in `tests/REQUIREMENTS.py` point back here.

## Issue
Smart search in Hungarian is nearly useless. English works for the first dozens of results.

## Current situation (measured or checked by the user)
- Immich 4.0.1, self-hosted in a Linux container with 8 GB memory, no discrete GPU, a 2018-class desktop CPU.
- Smart search model `nllb-clip-base-siglip__mrl`. The index is complete.
- Short Hungarian queries are understood poorly: similarity to the English meaning 0.33-0.64, against 0.93 for an
  English paraphrase (2026-10-02).
- Immich has no relevance cut-off: after the good matches it keeps listing unrelated photos.
- The app sends its own interface language with every search, also when the text is English.

## Problem statement
The family cannot find photos by typing what they are looking for in Hungarian, the way they would naturally type it
on a phone.

## Scope of use
A general translator for any Immich server with Hungarian users. The author's server is the first test site, not a
special case: addresses, limits and the model name are settings.

## Goals
1. Hungarian searches give results as good as the same search in English (at least 8 of 10 general queries, D-R1-7).
2. Typos and missing accents still find what was meant.
3. English searches keep working alongside Hungarian, without switching anything, and are no worse than today.
4. Low resource use: under 400 MB memory while searching, under 60 MB when idle.
5. No noticeable delay: under 1 s added, under 5 s for the first search after a pause.

## Boundaries
- Everything runs locally. No photos or search text leave the home network.
- Normal Immich use, uploads included, is never put at risk. A failure leaves search as it is today. (An upload does not
  wait for machine learning; only background jobs and searches do.)
- No change to Immich's schema, photo data, index or containers; **one admin setting is allowed** (reworded
  2026-12-28, D-R1-1; the original said the database stays unchanged).
- Works for the family without instructions or a separate app.
- Small enough for one person to understand and maintain.
- Can be removed completely in one step.
- The unrelated-results tail is out of scope.

## Acceptance inputs
10 general Hungarian searches (3 without accents or with a typo) and 3 English ones, in `scripts/baseline_queries.csv`
(D-R1-7). An own list in `local/queries.csv` (git-ignored) may replace them; it is never committed.
