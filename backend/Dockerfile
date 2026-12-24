# M0 skeleton image. Uses a specific Python 3.11 tag (not a floating minor placeholder).
# Reproducibility note: tag pinning is stronger than a minor tag but not immutable;
# digest pinning/lockfile hardening is a follow-up.
FROM python:3.11.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY corroborix ./corroborix

RUN python -m pip install --upgrade pip && \
    python -m pip install --no-cache-dir .

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).read()"]

CMD ["python", "-m", "uvicorn", "corroborix.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
