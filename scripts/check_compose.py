"""Inspect the effective Compose model without logging any secret values."""

import json
import re
import subprocess

CORE = {
    "api",
    "worker",
    "frontend",
    "tracking",
    "migrate",
    "check-storage",
    "storage",
    "warehouse",
    "broker",
    "credentials",
}
OPTIONAL = {
    "kafka": "kafka",
    "airflow": "airflow",
    "spark": "spark",
    "gpu-worker": "gpu",
    "prometheus": "prometheus",
    "grafana": "grafana",
    "tracing": "tracing",
}
BATCH = {"airflow": "verified", "spark": "spark", "gpu-worker": "acceleration"}
LOCAL_IMAGES = {
    "geomind-api:local",
    "geomind-tracking:local",
    "geomind-frontend:local",
    "geomind-airflow:local",
    "geomind-spark:local",
    "geomind-gpu:local",
}


def check_service(name: str, service: dict) -> None:
    if service.get("privileged") or service.get("network_mode") == "host":
        raise ValueError(f"{name} has unnecessary host access")
    for port in service.get("ports", []):
        if port.get("host_ip") != "127.0.0.1":
            raise ValueError(f"Published {name} port must bind only to loopback")
    image = service["image"]
    if image in LOCAL_IMAGES:
        if service.get("pull_policy") != "never":
            raise ValueError(f"Unexpected registry pull for {name}")
    elif not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise ValueError(f"Unpinned image for {name}")
    for mount in service.get("volumes", []):
        if mount.get("source") == "owner-key" and name not in (
            "credentials",
            "migrate",
            "warehouse",
        ):
            raise ValueError(f"{name} should not have warehouse owner access")
    if name in BATCH:
        if (
            service.get("network_mode") != "none"
            or not service.get("read_only")
            or "ALL" not in service.get("cap_drop", [])
            or service.get("user", "").split(":")[0] in ("", "0", "root")
        ):
            raise ValueError(f"Missing batch isolation on {name}")
        outputs = [v["target"] for v in service["volumes"] if not v.get("read_only")]
        if outputs != ["/app/runs/" + BATCH[name]]:
            raise ValueError(f"Unexpected writable mounts on {name}")
        if service["build"]["target"] != OPTIONAL[name]:
            raise ValueError(f"Incorrect build target for {name}")


def check(services: dict) -> dict:
    if services.keys() != CORE | OPTIONAL.keys():
        raise ValueError("Missing or unreviewed Compose service")
    for name, service in services.items():
        check_service(name, service)
        profiles = service.get("profiles", [])
        if (name in CORE and profiles) or (name in OPTIONAL and OPTIONAL[name] not in profiles):
            raise ValueError(f"Unexpected profiles on {name}")
    if not services["gpu-worker"].get("gpus") or any(
        s.get("gpus") for k, s in services.items() if k != "gpu-worker"
    ):
        raise ValueError("Only the GPU worker should request devices")
    for name in ("migrate", "worker", "check-storage"):
        if services[name]["image"] != services["api"]["image"]:
            raise ValueError("Inconsistent worker and API images")
    # Python cleanup can outlast the HTTP server. Compose normalizes duration strings.
    for name in ("api", "worker", "tracking"):
        if services[name].get("stop_grace_period") not in {"1m0s", "1m", "60s"}:
            raise ValueError(f"{name} needs the tested one-minute shutdown window")
    return dict(
        services=len(services),
        core=len(CORE),
        profiles=sorted({p for s in services.values() for p in s.get("profiles", [])}),
    )


if __name__ == "__main__":
    config = subprocess.check_output(
        ["docker", "compose", "--profile", "*", "config", "--format", "json"]
    )
    print(json.dumps(check(json.loads(config)["services"]), indent=2))
