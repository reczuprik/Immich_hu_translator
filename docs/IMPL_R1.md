# R1 plan - Hungarian search in Immich (2026-12-28)

Goals and boundaries: [BRIEF.md](BRIEF.md). Architecture: [ADR-0001](adr/0001-python-service-in-front-of-immich-ml.md).
Findings: [REVIEW_R1.md](REVIEW_R1.md).

## 0. Rules for every step

The workflow rules of `CLAUDE.md` apply. Plan-specific rules:

1. Commits `R1-S<n>: ...`. One step per chat: `/go` starts it, `/done` closes it.
2. The home server is not reachable from a cloud session. A step that needs it gives the user one command or action at a
   time and waits for the output.
3. Nothing is built around an unmeasured assumption: S3 can stop or change the plan.
4. Test queries in the repo are invented. The family's real ones stay in `local/`.

## 1. Steps

### Wave A - groundwork

| Step | Content | Kind | Model | Size | Needs | Req IDs | State |
|---|---|---|---|---|---|---|---|
| S1 | **Scaffold.** Plan, requirement list, `check.py`, `/go` and `/done`, agents, session hook, brief, ADR-0001 | housekeeping | Opus | S | - | WF1, WF2, WF3, PV1 | done (R1-S1) |
| S2 | **Baseline on the home server.** Script that runs query pairs (Hungarian, English) through the Immich search API and scores them; built-in general word list (D-R1-7); record today's scores and search times | feature (tool) | Sonnet | S-M | S1 | SQ1 | done (R1-S2) |
| S3 | **Measure translation candidates.** Quality on invented short queries (with accent loss and typos), memory, time, cold start; go / no-go against the limits | spike | Opus | M | S1 | RS1, RS2, RS3, RS4 | done (R1-S3) |
| S4 | **Design the service.** ADR-0002: deciding Hungarian or English, correction, limits against hangs, idle unload, dependencies; ends with the user's OK | design | Opus | S | S2, S3 | SQ2, SQ3, SQ4, SF1, SF3, SF5 | done (R1-S4) |

### Wave B - build

| Step | Content | Kind | Model | Size | Needs | Req IDs | State |
|---|---|---|---|---|---|---|---|
| S5 | **Pass-through service.** `/ping` answered, `/predict` forwarded unchanged (images byte for byte), own timeout to the real ML service; hang test and failure tests against a fake Immich ML | feature | Sonnet | M | S4 | SF2, SF3, SF4, SF5 | done (R1-S5) |
| S6 | **Translate Hungarian text.** Language decision, translation, language tag kept (D-R1-5), original request on any failure | feature | Opus | M | S5 | SQ3, SQ4, SF1 | done (R1-S6) |
| S7 | **Accents and typos.** Correction before translation; invented query set as regression test | feature | Opus | M | S6 | SQ2 | done (R1-S7) |
| S8 | **Meet the resource limits.** Unload when idle; memory and time tests against the limits | feature | Sonnet | S-M | S6 | RS1, RS2, RS3, RS4 | done (R1-S8) |

### Wave C - use it

| Step | Content | Kind | Model | Size | Needs | Req IDs | State |
|---|---|---|---|---|---|---|---|
| S9 | **Container and runbook.** Image, compose file that also works as a Portainer stack, one-page install / remove / after-an-Immich-update checklist | feature | Sonnet | S | S7, S8 | SF4, OP1 | done (R1-S9) |
| S10 | **User gate: at home.** Install, rerun the S2 script with the same queries, search and upload a photo with the service hung and stopped, remove and reinstall once | user gate | user | S | S9 | SQ1, OP1 | open |

## 4. Decisions

- **D-R1-1 (user, 2026-12-28):** the boundary allows one Immich admin setting (the ML URL list).
- **D-R1-2 (user, 2026-12-28):** the extraction table: Python service in front of Immich ML; HU -> EN translation; no
  new model, no re-index, no separate app.
- **D-R1-3 (user, 2026-12-28):** the repo stays public and the tool is generic, not made for one photo library. Nothing
  specific to a home server is committed; `check.py` guards addresses and e-mails (PV1), `local/` is git-ignored.
- **D-R1-4 (user, 2026-12-28):** `/done` merges the session branch into `main`, because each fresh cloud chat starts
  from `main`.
- **D-R1-5 (user, 2026-12-28):** keep the original language tag unless a test shows a difference. S2 runs that test.
- **D-R1-6 (user, 2026-12-28):** required: images forwarded unchanged, `/ping` answered, own timeout to the real ML
  service, hang test (SF2, SF5, SF3). An upload does not wait for ML, only background jobs do.
- **D-R1-7 (user, 2026-12-28):** the user writes no queries; the baseline and SQ1 use a general Hungarian word list
  in the repo. An own list in `local/` stays possible.
- **D-R1-8 (user, 2026-12-28):** "as good as English" = at least 15 of the first 20 results shared with the English
  query sent with the app's tag (`hu-HU`).
- **D-R1-9 (user, 2026-12-28):** a single word that exists in both languages counts as Hungarian (`hat` is six). SQ3 is
  reworded for it; limit and price in ADR-0002 point 5.
- **D-R1-10 (user, 2026-12-28):** ADR-0002 accepted.
- **D-R1-11 (user, 2026-12-28):** a search of one word with a wrong or unlikely meaning in the model comes from a fixed list
  (`hu_search/photo_words.py`, 26 words: `nap` = sun, `levél` = leaf). Words found later are added there.

## 5. Step details

#### S2
- Input: `scripts/baseline_queries.csv`, or `local/queries.csv` if present (`hu,en`; `hu` empty = English only). The API key and server address come from
  environment variables, never from a file in the repo.
- Score per pair: overlap of the first 20 results of the Hungarian query with those of the English one. This is a
  proxy: agree with the user what overlap counts as "as good", and let the user judge doubtful pairs by eye.
- Language tag test (D-R1-5): run each English text with `hu-HU` (as the phone sends it) and with `en`, and compare both
  the results and the user's judgement. No difference: the tag stays. A difference: S4 decides on it.
- The script also records free memory in the Immich container with the search model loaded.
- Record warm and cold search time. Immich ML unloads its own model after 300 s idle by default, so a cold search is slow
  before this service adds anything; RS4 is about the added part.
- Immich caches the last 100 text embeddings: a repeated query measures the cache.
- **Outcome (S2 run, overlap only, pictures not judged by eye; full report stays off the repo):** `hu-HU` and `en`
  give nearly the same results for English text, so the tag stays (D-R1-5). Most single common Hungarian words already
  pass D-R1-8; phrases, missing accents and typos are the weak cases, so S3 and S7 are judged on those. A cold search
  takes a few seconds, a warm one well under 1 s.

#### S3
- OPUS-MT comes from `object.pouta.csc.fi` (the makers' own store, allowed in the cloud environment 2026-12-28);
  `huggingface.co` is not needed.
- First candidate: a small dedicated Hungarian-English model (OPUS-MT) on CTranslate2 with int8. That it fits in 400 MB
  is a guess. Check the licence of each model.
- Measure the whole process tree, not the model file: idle, loaded, peak during a query. Time on this container is only
  indicative; the deciding run is on the home server.
- At least 40 invented queries of 1-4 words. Report accuracy apart for: correct accents, no accents, one typo, English.
- Output: a table in this section and a go / no-go. No service code.

Results (measured 2026-12-28 on the cloud container, 1 thread; script `scripts/translate_bench.py`, 46 invented queries in
`scripts/translate_queries.csv`, answers accepted from a list written before the first run, 36 queries have accents):

| Candidate | Licence | Correct accents | No accents | One typo | English | Memory with word list |
|---|---|---|---|---|---|---|
| **OPUS-MT 2022 on CTranslate2 int8, beam 4** | CC-BY 4.0 | 43/46 | 3/36 | 6/46 | 45/46 | 225 MB |
| OPUS-MT 2019 on CTranslate2 int8, beam 1 | CC-BY 4.0 | 42/46 | 8/36 | 10/46 | 46/46 | 225 MB |
| Mozilla base-memory on bergamot 0.4.5 | MPL 2.0 (repo licence) | 43/46 | 2/36 | 15/46 | 44/46 | 312 MB |
| Mozilla tiny on bergamot 0.4.5 | MPL 2.0 (repo licence) | 39/46 | 2/36 | 4/46 | 42/46 | not measured |
| *Chosen, with prototype correction in front* | list: CC-BY-SA 4.0 | 43/46 | 32/36 | 32/46 | 36/46 | 229 MB peak |

- The first three are equal in quality within the noise of 46 queries. OPUS-MT 2022 on CTranslate2 is preferred for its
  runtime: wheels for Python 3.12+, released this month. The bergamot wheel is from 2022, stops at Python 3.10 and
  contacts a website on import (against SF4). `slimt` runs the Mozilla base model with different, worse output.
- Limits, translator process: 25 MB before loading, 229 MB peak (36-word text included), 0.03 s per query (max 0.05 s,
  0.30 s for 36 words), 0.8 s from process start to the first answer with the model file dropped from the disk cache.
  Forced to AVX2: the same within 0.03 s and 1 MB.
- Unloading inside the process leaves 115 MB, over RS2. Ending the process is what meets it, so S4 should plan a small
  main process plus a translator process that is ended when idle. The main process comes on top (about 25 MB, guess until S5).
- **No translator copes with missing accents or typos.** The correction in S7 is needed for goal 2, not a refinement.
- Correction damages English (45 -> 36 of 46): the language decision (S6) has to come before it.
- The prototype is not tuned on the list. Its typical misses: a typo that is itself a frequent word, and inflected words.
- **Go** (home server, 2018-class desktop CPU, in a container, 2026-12-28): 23 MB before loading, 229 MB peak, 0.03 s per
  query (max 0.06 s, 0.43 s for 36 words), first answer 1.21 s, 110 MB after unloading in the process. Hungarian scores
  equal the cloud run; English is 43/46 as typed and 35/46 corrected (cloud 45 and 36). Outputs can thus differ between
  machines (cause not checked; int8 arithmetic per CPU is a guess): S6 and S7 tests must not require exact model output.

#### S4
- Main risk: a hang holds a search or a background job (ADR-0001). Set the timeouts for connect, translate and the
  forwarded call. The forwarded one must allow for Immich ML loading its model first, so take it from the S2 cold times.
- Decide what `/ping` answers when the translator is stuck but forwarding works.
- Words that exist in both languages, and Hungarian without accents, are the hard cases of the language decision. When
  unsure, choose what does least harm to an English search.

#### S5
- Design: ADR-0002 points 1 (main process only), 2, 3 and 4. Adds `aiohttp`. The translator is a stub here.
- The fake Immich ML records raw requests; compare the body byte for byte, large images included, streamed not buffered.
- Faults to test: upstream refused, upstream hangs (accepts, never answers), upstream 500, client gone, translator stuck,
  main process frozen. In each: the caller gets an answer or an error within the limit, and `/ping` still answers (when
  frozen: the process ends within 20 s).
- Tests set short limits; one test checks the defaults against ADR-0002.

#### S6
- Design: ADR-0002 points 1 (translator process), 5 without the typo rule, 7. Start and kill of the translator, 4 s budget,
  60 s pause after a failure.
- Start set: `tests/language_queries.csv`, `tests/language_phrases.csv` and `scripts/translate_queries.csv`. Write new queries before the first run.
- Tests do not require exact model output (S3).
- Check single photo words with several meanings (`nap` gives "day", not "sun") and settle a rule with the user.

Results (measured 2026-12-28 on the cloud container, `scripts/quality.py`):

| Set | Model alone, as typed | Service |
|---|---|---|
| 189 single photo words, the fixed list was made from these | 169 | 181 |
| 80 more single words, also used for the fixed list | 68 | 77 |
| 46 queries of S3 | 43 | 43 |

- All misses left in the first two sets are plurals or untranslated `pad` and `lap`. With a leading capital the service scores the same.
- Main process 39 MB, translator 249 MB peak, first search 0.8 s, then 0.02-0.04 s. For the record only, S8 tests the limits.
- `scripts/prepare_model.py` makes the model folder and refuses a file with another checksum. The word lists have no version
  in their address: if the source changes them, the image build stops with that message.

#### S7
- Design: ADR-0002 point 6 and the typo rule of point 5. Start from `Corrector` in `scripts/translate_bench.py`.
- Hungarian keyboard typos are test classes of their own: all y/z swapped, one neighbouring key, one accent key. Key rows
  used for the numbers in ADR-0002: `0123456789öüó`, `qwertzuiopőú`, `asdfghjkléáű`, `íyxcvbnm`.
- Left out until seen in use: accent keys pressed on an English layout, which give punctuation (é becomes `;`).

Results (measured 2026-12-28 on the cloud container, `scripts/quality.py`; "same English" as the correctly typed query):

| Invented queries | Correct words | No accents | y/z swapped | One typo |
|---|---|---|---|---|
| Model alone, both sets | 46/46 | 4/28 | 2/22 | 3/40 |
| `typo_queries.csv`, first run | 21/30 | 15/20 | 15/16 | 22/30 |
| `typo_queries.csv`, after two fixes made from its misses | 30/30 | 15/20 | 15/16 | 26/30 |
| `typo_queries_check.csv`, written before those fixes | 16/16 | 7/8 | 6/6 | 7/10 |

- All scores of S6 are unchanged. The two fixes: unlisted Hungarian words were not seen as Hungarian (a gap of S6), and
  unlisted words with an ending were "corrected".
- Correction takes about 0.006 s per unknown word, at most 0.13 s for 300 characters. `part` joined the fixed list.

#### S8
- Killing the idle translator is the unload. Measure both processes together, with the English list loaded too.

Results (measured 2026-12-28 on the cloud container, 3 runs, `uv run pytest tests/test_resources.py -s`; resident memory of
both processes added, 1 MB = 10^6 bytes; model files dropped from the disk cache before each cold start):

| Limit | Measured | Allowed |
|---|---|---|
| RS1 memory while searching, 12 MB photos passing through, peaks added | 315-317 MB | 400 MB |
| RS2 memory idle, before the first search / after use | 41 / 43-44 MB | 60 MB |
| RS3 added to a search, slowest of 93 | 0.54-0.66 s | 1 s |
| RS4 added to the first search, also after an idle unload | 0.76-0.79 s | 5 s |

- The slowest search is the artificial one of 299 characters, all of it model time (0.53 s); median 0.03 s, 95 % under
  0.05 s.
- At home the CPU is slower (S3: 0.43 s against 0.30 s for 36 words, start 1.21 s against 0.8 s). Guess: about 0.9 s and
  1.2 s there. S10 checks it.
- `tests/test_resources.py` needs the model and is skipped without `models/`.

#### S9
- `Dockerfile`, `compose.yaml`, `.dockerignore`, `docs/RUNBOOK.md`. No published port: the service joins Immich's network.
- New for the runbook (OP2): the log says `search: translated` or `search: left as typed`, never the text.

Results (measured 2026-12-28 on the cloud container, built and run with Docker 29):

| What | Measured |
|---|---|
| Image, download / on disk | 168 MB / 567 MB |
| Run through `compose.yaml` on a network without internet | healthy, search translated, 12 MB photo identical |
| `docker stats`: never searched / peak, 4 parallel 12 MB photos / after idle unload | 29 / 264 / 53 MiB |
| `docker stop` | 0.2 s, exit 0 |

- Repeat: `docker compose build`, then `HU_SEARCH_IMAGE_TEST=1 uv run pytest tests/test_container.py`.
- Not verified: deploying as a Portainer stack, and the runbook's clicks in the Immich admin screen (read from its
  v4.0.1 source). After the idle unload `docker stats` is 56 MB against the 60 MB of RS2: check it at home.

#### S10
- Pass: SQ1 at least 8 of 10; the 3 English queries no worse than the S2 baseline; with the service hung and with
  it stopped, a search still returns and an uploaded photo appears and gets indexed.
- Restart the Immich server between the before and after runs, or its embedding cache hides the change.
- Search once during a photo import: it must stay within the 30 s limit of ADR-0002.
- Read the container's memory (`docker stats`) after a search and again 6 minutes later (RS1, RS2 were measured in the
  cloud).
