# Everything that is downloaded is downloaded here, at build time; the running container needs no internet (SF4).
FROM python:3.12-slim AS build
RUN pip install --no-cache-dir --root-user-action=ignore uv==0.11.32
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app

# Dependencies and model before the source: a code change then does not download the model again
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project
COPY scripts/prepare_model.py scripts/
RUN .venv/bin/python scripts/prepare_model.py --out /app/models

COPY hu_search hu_search
RUN uv sync --frozen --no-editable

FROM python:3.12-slim
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY --from=build /app/models models
ENV PATH=/app/.venv/bin:$PATH HU_SEARCH_MODEL_DIR=/app/models PYTHONDONTWRITEBYTECODE=1
USER nobody
EXPOSE 3003
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD ["python", "-c", "import http.client,os; c=http.client.HTTPConnection('127.0.0.1',int(os.environ.get('HU_SEARCH_PORT',3003)),timeout=3); c.request('GET','/ping'); raise SystemExit(c.getresponse().status!=200)"]
CMD ["python", "-m", "hu_search"]
