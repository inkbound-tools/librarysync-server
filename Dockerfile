FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LIBRARYSYNC_CONFIG=/data/config/server.json \
    LIBRARYSYNC_LIBRARY_DIR=/data/library \
    LIBRARYSYNC_SIDECARS_DIR=/data/sidecars \
    LIBRARYSYNC_CACHE_DIR=/data/cache \
    LIBRARYSYNC_BIND=0.0.0.0 \
    LIBRARYSYNC_PORT=8093

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates \
      poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY librarysync_server ./librarysync_server

RUN pip install --no-cache-dir ".[covers]" \
    && useradd --system --uid 1000 --create-home --shell /usr/sbin/nologin librarysync \
    && mkdir -p /data/library /data/config /data/sidecars /data/cache \
    && chown -R librarysync:librarysync /data /app

USER librarysync

VOLUME ["/data/library", "/data/config", "/data/sidecars", "/data/cache"]
EXPOSE 8093

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"LIBRARYSYNC_PORT\", \"8093\")}/health', timeout=3).read()"

ENTRYPOINT ["librarysync-server"]
CMD ["serve"]
