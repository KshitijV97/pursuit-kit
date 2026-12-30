# Pinned Python 3.12 slim base for the Cloud Run release image.
# Build with: docker build --platform linux/amd64 -t pursuit-kit:local .
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TMPDIR=/tmp

WORKDIR /app

# Install only the hosted runtime dependency set (includes MCP and core deps).
COPY requirements.txt requirements-mcp.txt requirements-hosted.txt ./
RUN python -m pip install --no-cache-dir -r requirements-hosted.txt \
    && groupadd --system --gid 10001 pursuit \
    && useradd --system --uid 10001 --gid pursuit --no-create-home --shell /usr/sbin/nologin pursuit

# Explicit runtime inputs only. No repository metadata, tests, docs or local files.
COPY app.py career.py chat_tools.py job_match.py resume_docx.py ./
COPY hosted/__init__.py hosted/billing.py hosted/bootstrap.py hosted/config.py \
     hosted/connector.py hosted/drafting.py hosted/exports.py hosted/identity.py \
     hosted/layout.py hosted/logs.py hosted/passwords.py hosted/plugins.py hosted/resumes.py \
     hosted/store.py hosted/web.py hosted/prod-ca-2021.crt ./hosted/
COPY static/ ./static/

USER 10001:10001
EXPOSE 8080

CMD ["sh", "-c", "exec python -m uvicorn hosted.web:create_app --factory --host 0.0.0.0 --port \"${PORT:-8080}\" --workers 1 --no-access-log"]
