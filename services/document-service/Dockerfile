# Build from the repository root so the shared library is in the context:
#   docker build -f services/document-service/Dockerfile -t insurance/document-service .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_URL=sqlite:////srv/data/document.db \
    STORAGE_ROOT=/srv/data/files

WORKDIR /srv

RUN groupadd --system app && useradd --system --gid app --no-create-home app \
    && mkdir -p /srv/data && chown app:app /srv/data

COPY shared /tmp/shared
COPY services/document-service/requirements.txt .
RUN pip install /tmp/shared -r requirements.txt && rm -rf /tmp/shared

COPY services/document-service/app ./app

USER app
EXPOSE 8004

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8004/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8004"]
