#!/usr/bin/env bash
# Run at repository root with the pinned Spark 3.5.8 and Java 17 on PATH.
set -euo pipefail
: "${SEDONA_JAR:?Set SEDONA_JAR to the absolute path of the Sedona 1.9.1 shaded jar}"
: "${PYSPARK_PYTHON:?Use the absolute path to Python 3.12}"
: "${GEOMIND_CPU:?Name the host processor for the report}"
export SPARK_LOCAL_IP=127.0.0.1
export SPARK_LOCAL_DIRS="${SPARK_LOCAL_DIRS:-$PWD/runs/spark/tmp}"
export PYSPARK_DRIVER_PYTHON="$PYSPARK_PYTHON"
mkdir -p "$SPARK_LOCAL_DIRS"
# Verify before loading the jar in the JVM.
echo "0ee2a6886d864c7e52d33b1a08208effc89e0778ce03fbe8b35f32e9c235611a  $SEDONA_JAR" | sha256sum --check -
exec spark-submit --master 'local[2]' --driver-memory 800m --jars "$SEDONA_JAR" \
  --conf spark.sql.extensions=org.apache.sedona.sql.SedonaSqlExtensions \
  --conf spark.serializer=org.apache.spark.serializer.KryoSerializer \
  --conf spark.kryo.registrator=org.apache.sedona.core.serde.SedonaKryoRegistrator \
  --conf spark.ui.enabled=false --conf spark.driver.host=127.0.0.1 \
  --conf spark.driver.bindAddress=127.0.0.1 \
  --conf "spark.sql.warehouse.dir=file://$SPARK_LOCAL_DIRS/warehouse" \
  --conf spark.sql.shuffle.partitions=24 --conf spark.sql.adaptive.enabled=false \
  --conf spark.sql.autoBroadcastJoinThreshold=-1 \
  --conf spark.sql.files.maxPartitionBytes=33554432 --conf spark.driver.maxResultSize=32m \
  pipelines/spark/reconcile.py --cpu "$GEOMIND_CPU" --jar "$SEDONA_JAR" "$@"
