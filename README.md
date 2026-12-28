# Immich Hungarian search

A small local service that makes [Immich](https://immich.app) smart search understand Hungarian. Planned shape: it sits
in front of Immich machine learning, translates Hungarian search text to English, and passes everything else through
unchanged.

**Status:** in development. No installable version yet.

To try it from a checkout: `uv run python scripts/prepare_model.py`, then `HU_SEARCH_ML_URL=http://... uv run python -m hu_search`.

- What and why: [docs/BRIEF.md](docs/BRIEF.md)
- Plan and progress: [docs/IMPL_R1.md](docs/IMPL_R1.md)
- Decisions: [docs/adr/README.md](docs/adr/README.md)
