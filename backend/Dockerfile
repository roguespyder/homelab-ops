FROM python:3.14.11-alpine3.25@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193 AS build
WORKDIR /build
COPY requirements-dev.lock .
RUN grep -Ev '^(pytest|pytest-asyncio|ruff|iniconfig|pluggy|Pygments)==' requirements-dev.lock > runtime.lock \
 && python -m venv /venv \
 && /venv/bin/pip install --no-cache-dir --only-binary=:all: --no-deps -r runtime.lock \
 && /venv/bin/pip check

FROM python:3.14.11-alpine3.25@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193
RUN apk upgrade --no-cache
ENV PATH="/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
WORKDIR /srv
COPY --from=build /venv /venv
COPY app/ app/
COPY container_app.py .
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=4 CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=2).close()"]
CMD ["python","-m","uvicorn","container_app:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers","--timeout-graceful-shutdown","20"]
