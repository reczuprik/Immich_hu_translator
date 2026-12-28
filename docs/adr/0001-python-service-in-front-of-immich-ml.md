# ADR-0001: A Python service in front of Immich machine learning

**Status:** Accepted (2026-12-28). The memory assumption was confirmed in step S3 (229 MB peak for the translator).
**Deciders:** the user and Claude

## Context
Read in the Immich v4.0.1 source:

- The server sends search text and the app's interface language to `POST <url>/predict` as form fields `text` and
  `entries` (`server/src/repositories/machine-learning.repository.ts`, `encodeText`).
- For `nllb` models the language becomes a prefix of the text (`machine-learning/immich_ml/models/clip/textual.py`), so
  English typed in a Hungarian app is encoded as Hungarian.
- `machineLearning.urls` is an ordered list. A refused connection or an error status moves on to the next URL.
- Background jobs (smart search, faces, OCR) use the same list, with the image in the form. An upload does not wait for
  them: only the job services call the image functions (`smart-info`, `person` and `ocr` services).
- `GET <url>/ping` is checked every 30 s with a 2 s timeout; an unhealthy URL is tried last.
- The server caches the last 100 text embeddings by model + text + language, so a changed translation stays hidden for
  a repeated query until the server restarts.

## Decision
1. A small local service speaks the same two endpoints (`/ping`, `/predict`) and is added **above** the existing URL in
   the machine learning settings. The original URL stays as the fallback.
2. For search text it corrects and translates Hungarian to English. The language tag stays as the app sent it, unless a
   test shows a difference (D-R1-5). Everything else passes through unchanged, images included.
3. It answers `/ping` itself and has its own timeout on every call to the real machine learning service.
4. Python, one container with a compose file, pytest. Runtime dependencies are chosen in S4 from the S3 measurements.

## Options considered
- **Environment variable instead of the admin setting:** leaves the database alone, but the Immich server container has to
  be recreated to install and to remove it.
- **Another search model (`xlm`, `siglip2`, larger `nllb`):** needs a full re-index; outside the boundaries.
- **Patching the Immich containers:** breaks at every Immich update; outside the boundaries.

## Consequences
- Removing the URL takes the service out of the path; stopping its container then cleans up.
- The service sees every background photo job and every search. A crash falls through to the original URL at once; a hang
  holds the search or the job until the fetch in Node gives up, measured at 301 s with Node 22.24 (uploads continue). S4 sets the timeouts and S5 has the hang test.
- An Immich update can change the `/predict` contract. S9 adds a check for that to the runbook.
