# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src \
    JADWAL_DATA_DIR=/app/data \
    JADWAL_DB=/app/data/jadwal_ajar_sman1jepara.db

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 jadwal \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin jadwal

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY --chown=1000:1000 app.py wsgi.py gunicorn.conf.py schema.sql ./
COPY --chown=1000:1000 src ./src
COPY --chown=1000:1000 templates ./templates
COPY --chown=1000:1000 template_import ./template_import
COPY --chown=1000:1000 scripts ./scripts

RUN chmod +x /app/scripts/docker-entrypoint.sh \
    && mkdir -p /app/data \
    && chown -R 1000:1000 /app

USER 1000:1000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)" || exit 1

ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]
CMD ["gunicorn", "--config", "gunicorn.conf.py", "wsgi:app"]
