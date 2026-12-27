FROM python:3.13-slim-bookworm@sha256:e7eb637a371cde6969075753238611dfda78dc9eeea4b5790708ebf4f1addee7 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 POLARS_MAX_THREADS=2 \
    UV_PYTHON_DOWNLOADS=never UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=3 UV_NO_CACHE=1 \
    PATH="/app/.venv/bin:$PATH" HOME=/tmp
WORKDIR /app
COPY infra/containers/tools.lock /tmp/
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/tools.lock \
 && groupadd -g 10001 geomind && useradd -M -u 10001 -g geomind -s /usr/sbin/nologin geomind \
 && install -d -o geomind -g geomind /app/runs /var/lib/geomind

FROM base AS runtime
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/tmp/uv-cache,id=geomind-wheels,sharing=locked \
    env -u UV_NO_CACHE UV_LINK_MODE=copy UV_HTTP_RETRIES=8 UV_CACHE_DIR=/tmp/uv-cache \
    uv sync --locked --no-dev --no-install-project --extra warehouse --extra services
COPY infra/containers/cpu.lock /tmp/
RUN uv pip install --require-hashes --no-deps --only-binary=:all: -r /tmp/cpu.lock \
 && uv pip check && python -c 'import xgboost, lightgbm, pyogrio, psycopg, ortools'

FROM runtime AS tracking
COPY infra/containers/audit.py /app/audit.py
RUN --mount=type=cache,target=/tmp/uv-cache,id=geomind-wheels,sharing=locked \
    env -u UV_NO_CACHE UV_LINK_MODE=copy UV_CONCURRENT_INSTALLS=1 UV_HTTP_RETRIES=8 UV_CACHE_DIR=/tmp/uv-cache \
    uv sync --locked --no-dev --no-install-project --extra warehouse --extra services --extra mlops --inexact \
    && uv pip check && python /app/audit.py
ENV MLFLOW_DISABLE_TELEMETRY=true MLFLOW_ENABLE_TELEMETRY=false MLFLOW_DISABLE_AGENT_HINT=1 \
    MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR=false DO_NOT_TRACK=1 EVIDENTLY_DISABLE_TELEMETRY=1
COPY geomind/ geomind/
COPY models/operations/ models/operations/
COPY infra/containers/__init__.py infra/containers/import_runs.py infra/containers/
USER geomind
RUN mlflow --version
EXPOSE 5000
CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "5000", "--workers", "1", "--backend-store-uri", "sqlite:////var/lib/geomind/mlflow.db", "--artifacts-destination", "file:///var/lib/geomind/artifacts", "--allowed-hosts", "localhost,localhost:*,127.0.0.1,127.0.0.1:*,tracking,tracking:5000"]

FROM runtime AS application
COPY infra/containers/audit.py /app/audit.py
RUN python /app/audit.py
COPY data/sample/ data/sample/
COPY models/nyc/ models/nyc/
COPY models/operations/ models/operations/
COPY reports/forecast-run.json reports/acceleration.json reports/acceleration-audit.json reports/location-scale.json reports/
COPY pipelines/ pipelines/
COPY database/ database/
COPY geomind/ geomind/
COPY backend/ backend/
COPY infra/containers/__init__.py infra/containers/bootstrap.py infra/containers/start.py infra/containers/
USER geomind
EXPOSE 8000
CMD ["python", "-m", "geomind.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
