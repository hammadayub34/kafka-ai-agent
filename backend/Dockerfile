# ── Builder stage ────────────────────────────────────────────────────────────
# Compiles wheels for chromadb / hnswlib so the runtime image stays slim.
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential gcc g++ cmake \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
COPY requirements.txt .
RUN pip wheel --no-deps --wheel-dir /wheels -r requirements.txt


# ── Runtime stage ────────────────────────────────────────────────────────────
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# curl is needed for the container HEALTHCHECK; everything else is optional.
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl tini \
    && rm -rf /var/lib/apt/lists/*

# Non-root user — chromadb / mongo / google-auth all work fine without root.
RUN groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app

# Install wheels built in the previous stage.
COPY --from=builder /wheels /wheels
COPY requirements.txt .
RUN pip install --no-index --find-links /wheels -r requirements.txt \
    && rm -rf /wheels

# Application source. Layer copy order is "least → most" changing for caching.
COPY run.py ./
COPY app/ ./app/
COPY scripts/ ./scripts/

# Runtime directories. data/ holds the ChromaDB index; logs/ is rotating json.
# Both are mounted as named volumes by docker-compose for persistence.
RUN mkdir -p data logs && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/status || exit 1

# tini is PID 1 — handles SIGTERM cleanly so uvicorn shuts down gracefully
# instead of being killed mid-request.
ENTRYPOINT ["tini", "--"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
