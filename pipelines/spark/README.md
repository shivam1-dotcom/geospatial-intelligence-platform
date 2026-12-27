# Independent analytics with Apache Spark and Sedona

This optional batch job checks a distributed SQL implementation against the local publishers. It can run on a fresh checkout with no raw trips. The complete trial also verifies all six partitions of the full study. [Measured reconciliation](../../reports/spark-reconciliation.json).

## Reproduce locally

Use the main project environment for preparation. Install [Spark 3.5.8 for Hadoop 3](https://spark.apache.org/docs/3.5.8/) with Scala 2.12, Java 17, Python 3.12 and the matching [Sedona shaded SQL extension](https://sedona.apache.org/latest/tutorial/sql-pure-sql/). The job uses Spark SQL, WGS84 covers and WKB, without any CRS transforms or Python UDFs. No notebook, Python Sedona wrapper or standalone service is required.

The [Apache release archive](https://archive.apache.org/dist/spark/spark-3.5.8/) supplies `spark-3.5.8-bin-hadoop3.tgz` and its SHA-512 file. Verify before extraction. Put the distribution's `bin` on PATH and set `JAVA_HOME`. From the repository root on Linux or WSL with the project environment active, run the following.

```bash
mkdir -p runs/spark
export SEDONA_JAR="$PWD/runs/spark/sedona-spark-shaded-3.5_2.12-1.9.1.jar"
curl -fLsS --retry 3 -o "$SEDONA_JAR" https://repo.maven.apache.org/maven2/org/apache/sedona/sedona-spark-shaded-3.5_2.12/1.9.1/sedona-spark-shaded-3.5_2.12-1.9.1.jar
export PYSPARK_PYTHON="$(command -v python3.12)"
export GEOMIND_CPU="$(awk -F ': ' '/^model name/{print $2;exit}' /proc/cpuinfo)"
python -m pipelines.spark.prepare --spatial-only
bash pipelines/spark/local.sh
```

The launcher checks the pinned jar before loading it. With the full study built, run `python -m pipelines.spark.prepare` without the flag and repeat the launcher. Each successful run atomically replaces `runs/spark/reconciliation.json`. Use `--output runs/spark/second.json` for a separate result. Only the preparation command needs the GeoMind environment. The Spark driver uses the standard library and the PySpark shipped with Spark.

## Validation

1. The preparation job checks SHA-256 digests, study and source identity, exact GeoParquet WKB, EPSG:4326, zone order and OSM categories. GEOS assigns each OSM point or representative way coordinate to every covering taxi zone with an STRtree. It preserves boundary ties and uses zero as an **unmatched sentinel** outside the 1–263 zone range.
2. Sedona reads the gzip archive and GeoParquet separately. It checks each polygon's anchor, repartitions the points, broadcasts the zone side and joins by `ST_Covers`. A signed ledger of element type, OSM identifier, category and zone catches incorrect assignments and duplicate rows, even if totals agree.
3. Spark reads only the six silver files listed in the study. It casts UTC timestamps in a UTC session, assigns integer elapsed 900-second slots, counts by slot and origin, and full-joins the independent gold panel. A missing calculated count is eligible for zero only on an observed reference cell. Missing reference keys, unknown support, unaligned times, discrepant counts or wrong global totals fail the job. July is excluded.
4. The driver publishes only small aggregates, timings, input and source hashes, library versions and selected configuration. Warming the spatial engine and linear I/O on a mounted drive affect timings. This is an independent parity check. The local trial cannot establish cluster scaling or a distributed speed advantage.

For a cluster, use the same driver with `spark-submit --master ... --jars "$SEDONA_JAR"` on a trusted deployment. Use a shared directory mounted at the same absolute path on the driver and every executor for inputs and staging. Check the jar before distributing it, arrange authentication, limit file permissions and size the worker and shuffle configuration to the workload. Only local execution has been measured.

Coordinates and geometry are subject to their original terms. See [source details](../../DATA_SOURCES.md) and [OSM attribution](../../data/sample/osm-nyc/README.md). Keep any exported derivative database under the applicable open licence.
