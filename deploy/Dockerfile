# Hardened non-root container image for API, scheduler, and dashboard
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --gid 10001 appgroup \
    && useradd --uid 10001 --gid appgroup --shell /usr/sbin/nologin --create-home appuser

WORKDIR /app

# Install runtime dependencies
COPY requirements.in ./
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.in

# Copy application source and configs
COPY config/ ./config/
COPY src/ ./src/
COPY dashboard/ ./dashboard/
COPY scripts/ ./scripts/

RUN mkdir -p /app/data/raw /app/data/processed /app/models /app/reports /app/data/locks \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"

CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
