FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv
RUN useradd --system --uid 10001 --home-dir /srv --shell /usr/sbin/nologin scca

COPY pyproject.toml ./
COPY app ./app
RUN pip install . && rm -rf build

COPY alembic.ini ./
COPY migrations ./migrations
RUN mkdir -p storage/documents storage/models && chown -R scca:scca storage

USER scca
ENV APP_ENV=production \
    APP_HOST=0.0.0.0 \
    APP_PORT=8001 \
    DOCUMENT_STORAGE_DIR=/srv/storage/documents \
    EMBEDDING_CACHE_DIR=/srv/storage/models \
    HF_HOME=/srv/storage/huggingface \
    HF_HUB_DISABLE_TELEMETRY=1

EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=600s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/api/health', timeout=4)"
CMD ["sh", "-c", "python -m app.services.embedding && exec python -m app"]
