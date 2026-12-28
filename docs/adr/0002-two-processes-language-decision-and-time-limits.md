# ADR-0002: Two processes, word-list language decision, time limits

**Status:** Accepted (2026-12-28)
**Deciders:** the user and Claude

## Context
Read in the Immich v4.0.1 source, beyond ADR-0001:

- Any error answer from a URL marks it unhealthy until the next `/ping` (30 s apart). Until then Immich asks the healthy
  URLs first, so searches go around this service and are not translated.
- The result of such a search stays in the server's cache of 100 embeddings. An untranslated answer is therefore not
  only a one-time loss for that query.
- Immich machine learning closes idle connections after 2 s, so a reused connection can fail under a request.
- `/predict` for a search has only `entries` and `text`; for a photo `entries` and `image`. If both are there, the
  image counts.

Measured in the S4 cloud session (throwaway prototypes):

- `aiohttp` proxy, called by Node 22.24 `fetch` as Immich does: 39 MB at start, 41 MB after 160 photos of 12 MB, four at a
  time. Bodies arrived byte for byte (text, 30 kB, 12 MB). `/ping` took 0.02 s while two requests hung. Refused upstream:
  502 at once. The limits ended both hanging requests on time.
- Language decision from the word lists: see the table in point 4.

## Decision
1. **Two processes.** The main process (`aiohttp`) answers `/ping`, forwards requests and watches the clock. The
   translator process holds the word lists and the model: it decides the language, corrects, translates, and answers with
   the English text or "leave it". They exchange one JSON line per request over stdin/stdout.
   - It starts at the first search and is killed after 300 s without one; that is also the way to unload (S3: unloading
     inside a process leaves 110 MB). It ends itself when its input closes.
   - Expected idle memory is the main process alone, about 40 MB of the 60 allowed.
2. **What is forwarded.** A request of at most 64 KiB with `text` and no `image` is a search. Only for a translated search
   is a new form built, with `entries` copied as received, so the language tag stays (SQ4). Everything else goes on as the
   original bytes; larger requests are streamed, not collected.
3. **Limits.** All are settings with these defaults:

   | Wait | Limit | Why | When it is over |
   |---|---|---|---|
   | Text handling, start and queue included | 4 s | home cold start 1.21 s; RS4 allows 5 s | kill the translator, forward the original (SF1) |
   | After that failure | 60 s without a new try | a broken translator must not cost 4 s per search | original text |
   | Connect to Immich ML | 3 s | local network | 502 |
   | Immich ML answers a search | 30 s | a cold search takes a few seconds (S2) | 504 |
   | Immich ML answers a photo | 240 s | below the 300 s at which Node gives up; a shorter limit would make Immich send the photo again while ML still works on the first | 504 |
   | Main process itself frozen | 20 s | nothing else can end this hang | `faulthandler` ends the process, the container restarts |

   Added in S5: a caller that does not finish its request gets 408 after the photo limit, and a redirect from Immich ML
   becomes a 502, so that the caller does not follow it either.

   Made precise in S6: a search waits at most 4 s, its place in the line included. The translator is killed only when one
   search alone has kept it busy for 4 s, so a queue does not end a healthy process. A search nobody waits for any more is
   still finished, otherwise the next one would read its answer.

   After a 502 or 504 Immich tries the original URL itself. Connections are not reused in either direction. Redirects and
   proxy variables are ignored (SF4).
4. **`/ping` says yes as long as the main process runs**, also when the translator or Immich ML is stuck. Forwarding still
   works then, and a "no" would only send searches around the service, untranslated.
5. **Language decision: compare how common each word is in Hungarian and in English**, summed over the query. No
   language library, and the app's language is not used. Words without accents are compared with the Hungarian list
   without accents, and so are words whose accents match nothing. Exactly even, or nothing known: treat as English,
   forward unchanged. Three additions:
   - *Hungarian wins a shared word* (user, 2026-12-28): a query of one word is Hungarian if that word makes up at least
     2 in 100 000 of the Hungarian list, however common it is in English. This covers `hat`, `hold`, `park`.
   - *No word decides alone:* in a query of several words each score (log10 of the ratio) is capped at +-0.6. Without the
     cap `red hat` and `white van` count as Hungarian, because `hat` and `van` are so common there.
   - *Typos (S7):* a word in neither list is first tried with every y and z swapped (Hungarian and English keyboards differ
     there); if that fails, it counts as its most common neighbour at one edit, in each language.

   | Rule | Hungarian, accents | no accents | one typo | English |
   |---|---|---|---|---|
   | Frequency only | 120/122 | 118/122 | 33/46 | 276/280 |
   | + typos | 120/122 | 118/122 | 45/46 | 276/280 |
   | **+ typos + Hungarian wins a shared word** | 122/122 | 122/122 | 45/46 | 271/280 |

   The price is single English words that are Hungarian words too: `hat`, `van`, `fog`, `ember`, `part`, `level`, `park`,
   `baby`, `video` on our list. `baby` and `video` come out of the translator the same. If the translation equals the typed text apart from case, the original is forwarded; most
   first names end there.

   Phrases built around shared words, the hardest case (`tests/language_phrases.csv`); the table above does not change:

   | Cap | English phrases | Hungarian phrases |
   |---|---|---|
   | none | 47/69 | 60/61 |
   | **0.6** | 64/69 | 59/61 |

   Still wrong: `cowboy hat`, `santa hat`, `grey hat`, `foggy fog`, `a hat`; accentless `kek to`, `kis to`.
   Changed in S6: a word typed with accents that the Hungarian list knows is compared with exactly that spelling in English
   (`tó` is not a way to write `to`). Queries written before the first run (`tests/language_fresh.csv`): Hungarian 51/55,
   without accents 50/55, English 58/59. Still wrong: `must`, `comb`, `here`, `lap`, accentless `sün`; English `robot`.

   What the model gets (S6): the text in lower case, because phones start with a capital letter and the model is worse at
   those (single words 150 instead of 169 of 189). A closing dot or an article in front was tried for single words and
   rejected: the gain on one list was not confirmed on a second one. Single words with a wrong meaning come from a fixed
   list, `hu_search/photo_words.py`. More than 300 characters are left alone. `scripts/quality.py` prints all scores.
6. **Correction only for a query already found to be Hungarian** (S3: it damages English), and only for words that are not
   in the Hungarian list as typed. It knows the Hungarian keyboard: first all y and z swapped, then neighbours at one
   edit, where a letter from a neighbouring key (accent keys included, such as é beside l and á) counts more than
   one from a distant key. Measured on the words of our query lists, right word found:

   | Typo | S3 prototype | + y/z swap | + key distance |
   |---|---|---|---|
   | All y and z swapped | 34/47 | 46/47 | 46/47 |
   | One neighbouring key, plain letters | 2643/3184 | 2640/3184 | 2777/3184 |
   | One neighbouring key, accent key involved | 583/711 | 583/711 | 614/711 |
   | None (must stay as typed) | 134/136 | 134/136 | 134/136 |

   The neighbouring-key typos were generated from the same key map that the rule uses, so that gain is a best case. The
   language of fully swapped queries is found in 51 of 52 cases, 48 without the swap. Details in S7.

   Changed in S7, where the numbers above were rerun on the built code:
   - *"In the list as typed" protects no word by itself.* The Hungarian list contains accentless spellings (`kek` 66 times,
     `kék` 16 882) and English words (`to`). Each possible word therefore gets its count times the chance of that mistake,
     and the highest wins. The chances are constants in `hu_search/language.py`: accent left out 1/10 (1/100 if the
     query has accents elsewhere), y/z 1/100, one typo 1/10 000, and typos only for a word that is not in the list.
   - *A correct word can be missing from the list*, and the typo rule would damage it. If it is a known word with an ending
     (`levendulán`), it stays. Test: 600 rarer correct words taken out of the list one at a time; 437 were changed
     without this rule, 188 with it. Mostly the changed word is another ending of the same word.
   - *A word in neither list with Hungarian letters counts as Hungarian* (`kürtőskalács`), and a guessed word counts at
     most half of a known one in the language decision.

   | Corrected exactly | Queries |
   |---|---|
   | Correct words of all older lists stay | 427/430 |
   | Accents left out | 223/255 |
   | All y and z swapped | 149/151 |
   | One neighbouring key, plain letters / accent key involved (generated, best case) | 470/500, 480/500 |
   | One distant key / letter missing (generated) | 394/500, 362/500 |

   Known price: a word whose other spelling is far more common in film subtitles is changed (`kerek` becomes `kérek`), and
   short words are often left without their accent (`sor`, `agy`, `szolo`). An accent chance above 1/10 repairs some of
   these but turns `hat` (six) into `hát`. An English word with a typo is more often taken for Hungarian: 134 instead of
   113 of 974 generated ones. Not covered: digits hit instead of letters, two typos in one word.
7. **Dependencies:** `aiohttp` (server and client in one), `ctranslate2`, `sentencepiece`. The model (OPUS-MT, CC-BY 4.0) and
   the word lists (FrequencyWords, CC-BY-SA 4.0) are fetched and prepared when the image is built, with a fixed version
   and checksum. They are not in the repo, and nothing is downloaded at runtime.

## Options considered
- **One process with a thread for the translator:** a stuck native call cannot be ended, and idle memory misses RS2.
- **Standard library only:** 18 MB instead of 42 MB after import, but total time limits and streaming would be our own HTTP
  code on the path of every photo.
- **Starlette, uvicorn, httpx:** 35 MB after import, more packages for the same job.
- **English wins a shared word** (first proposal): English 278/280, but Hungarian 118/122 and 113/122 without accents.
  Rejected by the user: the family searches in Hungarian.
- **A lower limit for shared words (1 in 100 000):** no Hungarian query gained, but `dog`, `sun` and `man` are lost.
- **`/ping` reports the translator's state:** see point 4.

## Consequences
- A search answered without translation (failure, or during the 30 s after an error) stays that way in Immich's cache until
  100 other searches or a server restart.
- Finding the language is not yet a good translation: the model gives "day" for `nap` alone, not "sun". S6 lists such
  single words and decides what to do with them.
- An English search after a pause also waits for the translator to start (about 1.2 s at home).
- With Immich ML hanging, a search takes up to 34 s longer than today before Immich tries the original URL.
- The limit for shared words and the cap were chosen after seeing the misses, so their numbers are not an independent test. The queries are in
  `tests/language_queries.csv`; S6 adds new ones before its first run.
- The 30 s limit under heavy background jobs is a guess. S10 checks it by searching during a photo import.
