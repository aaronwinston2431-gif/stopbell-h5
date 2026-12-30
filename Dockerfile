# Official multi-platform index, pinned independently from the optional wheel lock.
FROM docker.io/library/python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
WORKDIR /srv/stopbell
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
EXPOSE 8765

# This stage is intentionally first. Compose targets it without running pip.
FROM base AS demo
ENV STOPBELL_CONTAINER=1
COPY server/ ./server/
COPY web/ ./web/
USER 10001:10001
CMD ["python", "-B", "-S", "-m", "server.local", "--port", "8765", "--container"]

# Optional integration target. Check the PSF-2.0 exception in docs/build before use.
FROM base AS fastapi
COPY requirements.txt ./requirements.txt
RUN python -I -B -m pip --isolated --disable-pip-version-check install \
      --no-cache-dir --no-compile --only-binary=:all: --require-hashes \
      --index-url https://pypi.org/simple --target /opt/stopbell-packages \
      --no-warn-script-location -r requirements.txt
ENV PYTHONPATH=/opt/stopbell-packages OTEL_SDK_DISABLED=true
RUN python -B -m pip --isolated --disable-pip-version-check check \
 && python -B -c "import fastapi, pydantic, starlette, uvicorn"
COPY server/ ./server/
COPY web/ ./web/
USER 10001:10001
CMD ["python", "-B", "-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", "8765", "--workers", "1", "--no-access-log", "--no-server-header", "--no-proxy-headers"]

# A plain BuildKit build also defaults to the standard-library image.
FROM demo AS default

