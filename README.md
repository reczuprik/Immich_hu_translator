# Immich Hungarian search

A small local service that makes [Immich](https://immich.app) smart search understand Hungarian. It sits in front of
Immich machine learning, translates Hungarian search text to English, and passes everything else through unchanged.

**Status:** in development; installable, not yet proven on a home server. Install and remove:
[docs/RUNBOOK.md](docs/RUNBOOK.md)

To try it from a checkout: `uv run python scripts/prepare_model.py`, then `HU_SEARCH_ML_URL=http://... uv run python -m hu_search`.

- What and why: [docs/BRIEF.md](docs/BRIEF.md)
- Plan and progress: [docs/IMPL_R1.md](docs/IMPL_R1.md)
- Decisions: [docs/adr/README.md](docs/adr/README.md)

The image build downloads the [OPUS-MT](https://github.com/Helsinki-NLP/Opus-MT) Hungarian-English model (CC-BY 4.0) and
the [FrequencyWords](https://github.com/hermitdave/FrequencyWords) word lists (CC-BY-SA 4.0).
