# syntax=docker/dockerfile:1
# ── Build stage: install dependencies into a virtualenv ──────────────────────
FROM python:3.12-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install -r requirements.txt
# Bake the embedding model into the image so cold starts never download it.
ENV FASTEMBED_CACHE=/opt/models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models')"

# ── Runtime stage ─────────────────────────────────────────────────────────────
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    EMBEDDING_CACHE_DIR=/opt/models \
    HF_HUB_OFFLINE=1 \
    PORT=8000
RUN useradd --create-home --uid 1001 medibot
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder --chown=medibot:medibot /opt/models /opt/models
WORKDIR /app
COPY --chown=medibot:medibot alembic.ini ./
COPY --chown=medibot:medibot alembic ./alembic
COPY --chown=medibot:medibot app ./app
USER medibot
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/v1/health', timeout=4)"
# One worker keeps memory within small instances (embedding model ~150 MB); scale with instances.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --workers 1"]
