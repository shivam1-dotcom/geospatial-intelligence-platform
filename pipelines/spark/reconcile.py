"""Compare Parquet and spatial assignments in Spark. Submit directly with spark-submit."""

import argparse
import hashlib
import json
import os
import platform
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Any

SEDONA = "sedona-spark-shaded-3.5_2.12-1.9.1.jar"
JAR_SHA256 = "0ee2a6886d864c7e52d33b1a08208effc89e0778ce03fbe8b35f32e9c235611a"


def digest(path: Path) -> str:
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def verified(data: Path, stage: Path, jar: Path) -> dict:
    if digest(jar) != JAR_SHA256:
        raise ValueError("Unexpected Sedona dependency")
    meta = json.loads((stage / "manifest.json").read_text(encoding="utf8"))
    if digest(stage / "geos.parquet") != meta["reference_sha256"]:
        raise ValueError("Changed GEOS assignments")
    for name, sha in meta["files"].items():
        path = (data / name).resolve()
        if not path.is_relative_to(data.resolve()) or digest(path) != sha:
            raise ValueError("Changed Spark input: " + name)
    for name in [
        meta["places"],
        meta["zones"],
        *([meta["panel"]] if meta["silver"] else []),
        *(m["path"] for m in meta["silver"].values()),
    ]:
        if name not in meta["files"]:
            raise ValueError("Unverified file in study")
    return meta


def spatial(session: Any, data: Path, stage: Path, meta: dict, parts: int) -> dict:
    start = perf_counter()
    session.read.parquet(str(data / meta["zones"])).createOrReplaceTempView("polygons")
    session.read.parquet(str(stage / "geos.parquet")).createOrReplaceTempView("reference")
    session.read.text(str(data / meta["places"])).repartition(parts).createOrReplaceTempView(
        "lines"
    )
    session.sql("""
        SELECT zone_id, ST_GeomFromWKB(geometry) AS geom, lon, lat FROM polygons
    """).createOrReplaceTempView("zones")
    checks = (
        session.sql("""
       SELECT COUNT(*) AS n,
           SUM(IF(ST_Covers(geom, ST_Point(lon,lat)),1,0)) AS valid_anchors
       FROM zones
    """)
        .first()
        .asDict()
    )
    if checks["n"] != meta["zone_count"] or checks["n"] != checks["valid_anchors"]:
        raise ValueError("Unexpected zone geometry or anchor")
    session.sql("""
        SELECT v[0] AS element, CAST(v[1] AS BIGINT) AS osm_id, v[2] AS category,
            ST_Point(CAST(v[3] AS DOUBLE),CAST(v[4] AS DOUBLE)) AS geom
        FROM (SELECT from_json(value,'ARRAY<STRING>') AS v FROM lines)
    """).createOrReplaceTempView("points")
    pairs = session.sql("""
        SELECT /*+ BROADCAST(z) */ p.element, p.osm_id, p.category, coalesce(z.zone_id,0) AS zone_id
        FROM points p LEFT JOIN zones z ON ST_Covers(z.geom,p.geom)
    """)
    pairs.createOrReplaceTempView("pairs")
    # Compare multiplicities, including boundary ties and unmatched elements.
    result = (
        session.sql("""
        WITH ledger AS (
           SELECT *, 1 AS amount FROM pairs
           UNION ALL
           SELECT element,osm_id,category,zone_id,-1 AS amount FROM reference
        ),
        compared AS (
           SELECT element,osm_id,category,zone_id,
               SUM(IF(amount=1,1,0)) AS copies, SUM(amount) AS difference
           FROM ledger GROUP BY element,osm_id,category,zone_id
        )
        SELECT SUM(copies) AS pair_rows, SUM(IF(zone_id=0,copies,0)) AS unmatched,
            SUM(ABS(difference)) AS pair_errors
        FROM compared
    """)
        .first()
        .asDict()
    )
    elapsed = perf_counter() - start
    plan = pairs._jdf.queryExecution().executedPlan().toString()
    operators = [
        op
        for op in ("BroadcastIndexJoin", "RangeJoin", "BroadcastNestedLoopJoin", "SpatialIndex")
        if op in plan
    ]
    if result["pair_errors"] or any(result[k] != meta[k] for k in ("pair_rows", "unmatched")):
        raise RuntimeError(f"Sedona and GEOS assignments differ: {result}")
    return dict(
        **result,
        **checks,
        poi=meta["poi"],
        extra_matches=meta["extra_matches"],
        elapsed_s=elapsed,
        join_operators=operators,
        partitions=parts,
    )


def mobility(session: Any, data: Path, meta: dict) -> dict:
    started = perf_counter()
    parts = [str(data / item["path"]) for item in meta["silver"].values()]
    source = session.read.option("recursiveFileLookup", "true").parquet(*parts)
    source.createOrReplaceTempView("silver")
    session.read.parquet(str(data / meta["panel"])).createOrReplaceTempView("published")
    # A raw quarter exists only for a positive count. Preserve missing source cells as zero
    # only when the independently published panel explicitly says the quarter was observed.
    check = (
        session.sql("""
        WITH calculated AS (
           SELECT origin AS zone_id, (unix_micros(CAST(pickup_utc AS TIMESTAMP)) DIV 900000000) AS quarter_id,
               COUNT(*) AS n
           FROM silver GROUP BY 1,2
        ),
        reference AS (
           SELECT zone_id,(unix_micros(CAST(ts AS TIMESTAMP)) DIV 900000000) AS quarter_id,
               pickups, observed, pmod(unix_micros(CAST(ts AS TIMESTAMP)),900000000) AS remainder
           FROM published
        )
        SELECT COUNT(*) AS cells,
            SUM(coalesce(n,0)) AS pickups,
            SUM(IF(coalesce(n,0)=0,1,0)) AS zero,
            SUM(IF(r.zone_id IS NULL OR r.quarter_id IS NULL OR NOT coalesce(r.observed,false)
                OR r.remainder<>0 OR r.pickups IS NULL OR coalesce(n,0)<>r.pickups,1,0)) AS mismatches,
            MIN(r.quarter_id) AS first_quarter, MAX(r.quarter_id) AS last_quarter
        FROM calculated c FULL OUTER JOIN reference r
          ON c.zone_id=r.zone_id AND c.quarter_id=r.quarter_id
    """)
        .first()
        .asDict()
    )
    check["elapsed_s"] = perf_counter() - started
    check["files"] = len(parts)
    if (
        check["mismatches"]
        or any(check[k] != meta[k] for k in ("cells", "pickups", "zero"))
        or check["last_quarter"] - check["first_quarter"] + 1 != meta["bins"]
        or sum(m["accepted"] for m in meta["silver"].values()) != check["pickups"]
    ):
        raise RuntimeError(f"Spark and published panel disagree: {check}")
    return check


def run(args: argparse.Namespace) -> dict:
    from pyspark.sql import SparkSession

    t0 = perf_counter()
    data, stage = args.data.resolve(), args.stage.resolve()
    meta = verified(data, stage, args.jar)
    verification = perf_counter() - t0
    spark = (
        SparkSession.builder.appName("GeoMind reconciliation")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.ansi.enabled", "true")
        .config("spark.sql.extensions", "org.apache.sedona.sql.SedonaSqlExtensions")
        .config("spark.serializer", "org.apache.spark.serializer.KryoSerializer")
        .config("spark.kryo.registrator", "org.apache.sedona.core.serde.SedonaKryoRegistrator")
        .getOrCreate()
    )
    startup = perf_counter() - t0 - verification
    try:
        sc = spark.sparkContext
        sc.setLogLevel("ERROR")
        if not spark.version.startswith("3.5.") or str(args.jar.resolve()) not in sc.getConf().get(
            "spark.jars", ""
        ):
            raise ValueError("Use Spark 3.5 and submit the verified shaded Sedona jar")
        options = {
            k: sc.getConf().get(k)
            for k in (
                "spark.sql.shuffle.partitions",
                "spark.driver.memory",
                "spark.sql.adaptive.enabled",
                "spark.sql.files.maxPartitionBytes",
                "spark.sql.autoBroadcastJoinThreshold",
            )
        }
        result = dict(
            dataset=meta["dataset"],
            sources=meta,
            code=digest(Path(__file__)),
            spark=spark.version,
            sedona=SEDONA,
            jar_sha256=JAR_SHA256,
            python=platform.python_version(),
            java=sc._jvm.java.lang.System.getProperty("java.version"),
            platform=platform.system() + " " + platform.release(),
            master=sc.master if sc.master.startswith("local") else "external",
            default_parallelism=sc.defaultParallelism,
            configuration=options,
            cpu=args.cpu,
            virtual_memory_bytes=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
            if hasattr(os, "sysconf")
            else None,
            verification_s=verification,
            spark_session_s=startup,
        )
        result["spatial"] = spatial(spark, data, stage, meta, args.parts)
        print("Spatial", result["spatial"], flush=True)
        if meta["silver"]:
            result["mobility"] = mobility(spark, data, meta)
            print("Mobility", result["mobility"], flush=True)
        result["driver_elapsed_s"] = perf_counter() - t0
        return result
    finally:
        spark.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--stage", type=Path, default=Path("runs/spark"))
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--cpu", required=True)
    parser.add_argument("--parts", type=int, default=8)
    parser.add_argument("--output", type=Path, default=Path("runs/spark/reconciliation.json"))
    args = parser.parse_args()
    if not 1 <= args.parts <= 256:
        parser.error("Choose 1 to 256 point partitions")
    report = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=args.output.parent, delete=False
    ) as fp:
        json.dump(report, fp, sort_keys=True, indent=2, allow_nan=False)
        fp.write("\n")
    Path(fp.name).replace(args.output)


if __name__ == "__main__":
    main()
