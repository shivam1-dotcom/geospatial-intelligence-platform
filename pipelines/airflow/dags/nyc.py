"""On-demand release audit with a real file-backed receipt. No scheduled jobs or promotions."""

from datetime import UTC, datetime, timedelta

from airflow.sdk import dag, task


@dag(
    dag_id="geomind_nyc_release",
    start_date=datetime(2024, 1, 1, tzinfo=UTC),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    tags=["geomind", "historical", "nyc"],
    default_args={
        "retries": 2,
        "retry_delay": timedelta(seconds=20),
        "retry_exponential_backoff": True,
        "execution_timeout": timedelta(hours=5),
    },
)
def release():
    @task
    def stage() -> dict:
        from geomind_release import audit

        return audit.build()

    @task
    def fingerprint(source: dict) -> dict:
        from geomind_release import audit

        if source["mode"] not in {"verify", "rebuild"}:
            raise ValueError("Unknown publication mode")
        return audit.inventory(audit.directory())

    @task
    def calendar(version: dict) -> dict:
        from geomind_release import audit

        result = audit.verify_counts(audit.directory())
        if version["dataset"] != result["dataset"]:
            raise ValueError("History data changed")
        return result

    @task
    def scores(version: dict) -> dict:
        from geomind_release import audit

        result = audit.verify_predictions(audit.directory())
        if version["dataset"] != result["dataset"]:
            raise ValueError("Forecast data changed")
        return result

    @task
    def receipt(version: dict, counts: dict, results: dict) -> dict:
        from geomind_release import audit

        return audit.attest(
            audit.directory(), audit.root() / "runs" / "verified", version, counts, results
        )

    version = fingerprint(stage())
    receipt(version, calendar(version), scores(version))


pipeline = release()

if __name__ == "__main__":
    run = pipeline.test()
    print(f"GeoMind release run: {run.state}")
    if run.state != "success":
        raise RuntimeError("Airflow release checks failed")
