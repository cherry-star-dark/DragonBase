# DragonBase API image. PostgreSQL runs in its own service/container.
FROM python:3.15.3-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/dragonbase

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --system --gid 10001 dragonbase \
    && useradd --system --uid 10001 --gid dragonbase --home-dir /nonexistent --shell /usr/sbin/nologin dragonbase \
    && install -d -o dragonbase -g dragonbase /var/lib/dragonbase/storage /var/lib/dragonbase/backups

COPY --chown=dragonbase:dragonbase app ./app
COPY --chown=dragonbase:dragonbase frontend ./frontend
COPY --chown=dragonbase:dragonbase branding ./branding

USER 10001:10001
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/v1/health', timeout=4).read()" || exit 1

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8765", "--proxy-headers", "--forwarded-allow-ips", "*"]
