FROM apache/spark:3.5.8-python3@sha256:1916d1d43a6ff0e4d7ac682c84c0412e4a609fca11dd56cfdae592dcde3a378c AS distribution
FROM python:3.12.16-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOME=/tmp \
    OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 POLARS_MAX_THREADS=2
RUN groupadd -g 10001 geomind && useradd -M -u 10001 -g geomind -s /usr/sbin/nologin geomind
WORKDIR /app

FROM base AS python
COPY infra/containers/tools.lock /tmp/
COPY infra/containers/audit.py /tmp/audit.py
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/tools.lock \
 && uv venv --python /usr/local/bin/python /opt/venv
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH \
    UV_NO_CACHE=1 UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=2 UV_CONCURRENT_INSTALLS=1

FROM python AS airflow
COPY pipelines/airflow/requirements.txt /tmp/
RUN uv pip install --only-binary=:all: --require-hashes -r /tmp/requirements.txt \
 && uv pip check && python /tmp/audit.py
COPY pipelines/airflow/dags/ pipelines/airflow/dags/
ENV GEOMIND_ROOT=/app AIRFLOW_HOME=/tmp/airflow \
    AIRFLOW__CORE__DAGS_FOLDER=/app/pipelines/airflow/dags PYTHONPATH=/app/pipelines/airflow/dags \
    AIRFLOW__CORE__LOAD_EXAMPLES=False AIRFLOW__CORE__PARALLELISM=1 \
    AIRFLOW__CORE__DAGBAG_IMPORT_TIMEOUT=240 AIRFLOW__DAG_PROCESSOR__DAG_FILE_PROCESSOR_TIMEOUT=300 \
    AIRFLOW__USAGE_DATA_COLLECTION__ENABLED=False DO_NOT_TRACK=1
USER geomind
CMD ["sh", "-ec", "airflow db migrate && exec python pipelines/airflow/dags/nyc.py"]

FROM base AS spark
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
 && rm -rf /var/lib/apt/lists/*
COPY --from=distribution /opt/spark/ /opt/spark/
ADD --checksum=sha256:0ee2a6886d864c7e52d33b1a08208effc89e0778ce03fbe8b35f32e9c235611a https://repo.maven.apache.org/maven2/org/apache/sedona/sedona-spark-shaded-3.5_2.12/1.9.1/sedona-spark-shaded-3.5_2.12-1.9.1.jar /opt/sedona.jar
RUN chmod 0444 /opt/sedona.jar && java -version && test -x /opt/spark/bin/spark-submit
COPY pipelines/spark/ pipelines/spark/
ENV SEDONA_JAR=/opt/sedona.jar PYSPARK_PYTHON=/usr/local/bin/python3.12 \
    SPARK_HOME=/opt/spark PATH=/opt/spark/bin:$PATH SPARK_LOCAL_DIRS=/tmp/spark
USER geomind
ENTRYPOINT ["bash", "pipelines/spark/local.sh"]

FROM python AS gpu
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
 && apt-get update && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*
COPY pipelines/gpu/requirements.txt /tmp/
RUN uv pip install --only-binary=:all: --require-hashes -r /tmp/requirements.txt \
 && uv pip check && python /tmp/audit.py
COPY pipelines/gpu/ pipelines/gpu/
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility
USER geomind
ENTRYPOINT ["python", "-m", "pipelines.gpu.benchmark"]
CMD ["--device", "cuda", "--work", "runs/acceleration", "--report", "runs/acceleration/results.json"]
