# /// script
# requires-python = ">=3.12"
# dependencies = ["jsonschema>=4.25,<5", "pyyaml>=6.0.3,<7"]
# ///
"""Offline schema and deployment checks. Never contact a live Kubernetes cluster."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import yaml
from jsonschema import Draft4Validator

SCHEMA_SHA256 = "a5ffd0509edb2be823776fd0432bd480de8d0783038331a8087435c8ac1de66f"


def schemas(path: Path) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SCHEMA_SHA256:
        raise ValueError("Expected the official Kubernetes 1.38.0 schema")
    definitions = json.loads(raw)["definitions"]
    # OpenAPI v2 represents Kubernetes union types with vendor annotations.
    for value in definitions.values():
        if value.get("format") == "int-or-string":
            value["type"] = ["integer", "string"]
        if value.get("properties") and "additionalProperties" not in value:
            value["additionalProperties"] = False
    return definitions


def validate(resource: dict, definitions: dict) -> None:
    version = resource["apiVersion"]
    group, _, short = version.rpartition("/")
    signature = dict(group=group, version=short, kind=resource["kind"])
    names = [
        name
        for name, d in definitions.items()
        if signature in d.get("x-kubernetes-group-version-kind", [])
    ]
    if len(names) != 1:
        raise ValueError(f"Unknown resource type {signature}")
    schema = {"definitions": definitions, "$ref": "#/definitions/" + names[0]}
    Draft4Validator(schema).validate(resource)


def inspect(resources: list[dict], require_digest: bool) -> dict:
    if sorted(r["kind"] for r in resources) != [
        "ConfigMap",
        "Deployment",
        "Deployment",
        "NetworkPolicy",
        "NetworkPolicy",
        "Service",
    ]:
        raise ValueError("Unexpected resource inventory")
    namespaces = {r["metadata"]["namespace"] for r in resources}
    if len(namespaces) != 1:
        raise ValueError("Use one isolated namespace")
    service = next(r["spec"] for r in resources if r["kind"] == "Service")
    if service["type"] != "ClusterIP" or service.get("externalIPs"):
        raise ValueError("Only an internal service is supported")
    cm = next(r for r in resources if r["kind"] == "ConfigMap")
    if cm["data"]["GEOMIND_JOB_MODE"] != "external":
        raise ValueError("Use shared queue and result storage")
    images = set()
    roles = set()
    for item in resources:
        if item["kind"] != "Deployment":
            continue
        template = item["spec"]["template"]
        pod = template["spec"]
        (container,) = pod["containers"]
        roles.add(container["name"])
        images.add(container["image"])
        if pod["automountServiceAccountToken"] or not pod["securityContext"]["runAsNonRoot"]:
            raise ValueError("Unexpected workload privileges")
        if container["envFrom"] != [{"configMapRef": {"name": cm["metadata"]["name"]}}]:
            raise ValueError("The two workloads must share the job configuration")
        for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
            if not container.get(probe):
                raise ValueError("Missing workload probe")
        values = {entry["name"]: entry for entry in container["env"]}
        web = container["name"] == "web"
        expected = {
            "GEOMIND_REDIS_URL",
            "GEOMIND_S3_ENDPOINT",
            "GEOMIND_S3_BUCKET",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_DEFAULT_REGION",
        }
        if web:
            expected |= {"GEOMIND_VIEWER_KEY", "GEOMIND_OPERATOR_KEY", "GEOMIND_METRICS_KEY"}
            if (
                values["GEOMIND_REQUIRE_AUTH"]["value"] != "true"
                or not service["selector"].items() <= template["metadata"]["labels"].items()
            ):
                raise ValueError("Web routing or authentication is missing")
        special = "GEOMIND_REQUIRE_AUTH" if web else "GEOMIND_WORKER_HEARTBEAT"
        if set(values) != expected | {special}:
            raise ValueError("Unexpected environment inputs")
        for key in expected:
            if values[key].get("valueFrom") != {
                "secretKeyRef": {"name": item["metadata"]["name"], "key": key}
            }:
                raise ValueError("Supply credentials from the per-role Secret")
    if roles != {"worker", "web"} or len(images) != 1:
        raise ValueError("Expected a worker and web container with matching images")
    image = images.pop()
    pinned = bool(
        re.fullmatch(r"[a-z0-9.-]+-docker\.pkg\.dev/[a-z0-9_./-]+@sha256:[0-9a-f]{64}", image)
    )
    if require_digest and not pinned:
        raise ValueError("Configure a verified Artifact Registry digest before deployment")
    return dict(
        objects=len(resources),
        namespace=namespaces.pop(),
        pinned=pinned,
        types=sorted({x["kind"] for x in resources}),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schema", type=Path)
    parser.add_argument("--directory", type=Path, default=Path(__file__).parent)
    parser.add_argument("--require-digest", action="store_true")
    args = parser.parse_args()
    data = subprocess.check_output(["kubectl", "kustomize", str(args.directory)])
    objects = list(yaml.safe_load_all(data))
    definitions = schemas(args.schema)
    for obj in objects:
        validate(obj, definitions)
    print(json.dumps(inspect(objects, args.require_digest), indent=2))
