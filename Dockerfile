# Production API image. Keep the supported base and dependency closure explicit.
FROM python:3.11-alpine3.24@sha256:7fbad8e4652eae0186429a6f26cf5b23e27e8c6fd7ac4d0cfd7a6988cdeea1e1 AS base

# The ingestion entrypoint uses Bash arrays and strict-mode syntax.
RUN apk upgrade --no-cache && apk add --no-cache bash libpq
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

FROM base AS dependencies
WORKDIR /build
RUN apk add --no-cache build-base postgresql-dev
COPY requirements.txt requirements-runtime-constraints.txt ./
# Build only psycopg2 from its checksummed source so libpq/OpenSSL stay under
# apk security maintenance. Download and verify source before metadata/build hooks
# can run. All other application dependencies require binary wheels.
RUN python -m pip install --only-binary=:all: --upgrade \
       pip==26.3.1 setuptools==84.2.1 wheel==0.48.0 \
    && python -c "from pathlib import Path; from urllib.request import urlretrieve; Path('/sources').mkdir(); urlretrieve('https://files.pythonhosted.org/packages/91/81/6ea19b8b28feb9405c8c87a307776614d6e404bdb98467d1ce10a39d2c1d/psycopg2-2.9.13.tar.gz', '/sources/psycopg2-2.9.13.tar.gz')" \
    && echo 'd36784fc2dae69523ba4b79c7d1d1b4d6e83e87836874f111262f4db940b16a6  /sources/psycopg2-2.9.13.tar.gz' | sha256sum -c - \
    && python -m pip wheel --no-deps --no-build-isolation \
       --wheel-dir=/wheels /sources/psycopg2-2.9.13.tar.gz \
    && python -m pip install --only-binary=:all: --no-compile --find-links=/wheels \
       --ignore-installed --prefix=/install -r requirements-runtime-constraints.txt -r requirements.txt \
    && PYTHONPATH=/install/lib/python3.11/site-packages python -m pip check

FROM base AS runtime
# Remove the actual installation tools and bundled bootstrap wheels, not their
# metadata alone. Replace the inherited packaging helper with its locked copy.
# Runtime code, apk inventory and dependency metadata remain.
RUN python -m pip uninstall -y pip setuptools wheel packaging \
    && rm -rf /usr/local/lib/python3.11/ensurepip
COPY --from=dependencies /install /usr/local
WORKDIR /app
COPY requirements.txt requirements-runtime-constraints.txt ./

# App code + migrations (the old image omitted alembic/, so it couldn't migrate).
COPY app/ app/
COPY agent_runtime/ agent_runtime/
COPY alembic/ alembic/
COPY alembic.ini .
COPY seed.py .
COPY scripts/daily-ingestion.sh scripts/daily-ingestion.sh
COPY docker-entrypoint.sh .
RUN chmod +x docker-entrypoint.sh scripts/daily-ingestion.sh

# Run as non-root.
RUN addgroup -S -g 10001 appuser \
    && adduser -S -D -H -u 10001 -G appuser appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Liveness for hosts that honor Docker HEALTHCHECK (App Runner uses its own
# HTTP health check config — point it at /health; see runbook).
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/health').status==200 else 1)"

ENTRYPOINT ["./docker-entrypoint.sh"]
# Default: serve. Pass "migrate" to run alembic instead (one-off task).
CMD ["serve"]
