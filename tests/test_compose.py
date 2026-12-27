"""Exercise boundaries of the offline Compose configuration audit."""

import pytest

from scripts.check_compose import check_service


def test_bind_and_image_rules():
    service = {
        "image": "apache/kafka:4.3.0@sha256:" + "a" * 64,
        "ports": [{"host_ip": "127.0.0.1"}],
    }
    check_service("kafka", service)
    for changed, reason in [
        (dict(ports=[{}]), "loopback"),
        (dict(ports=[dict(host_ip="0.0.0.0")]), "loopback"),
        (dict(image="apache/kafka:latest"), "Unpinned"),
        (dict(image="geomind-api:local"), "registry"),
        (dict(volumes=[dict(source="owner-key")]), "owner"),
        (dict(network_mode="host"), "host"),
        (dict(privileged=True), "host"),
    ]:
        with pytest.raises(ValueError, match=reason):
            check_service("kafka", dict(service, **changed))


def test_batch_write_and_network_limits():
    service = dict(
        image="geomind-spark:local",
        pull_policy="never",
        cap_drop=["ALL"],
        read_only=True,
        user="10001:10001",
        network_mode="none",
        build={"target": "spark"},
        volumes=[dict(target="/app/data", read_only=True), dict(target="/app/runs/spark")],
    )
    check_service("spark", service)
    for changed in (
        dict(user="0"),
        dict(network_mode="default"),
        dict(read_only=False),
        dict(volumes=[dict(target="/app/data")]),
        dict(build={"target": "gpu"}),
    ):
        with pytest.raises(ValueError):
            check_service("spark", dict(service, **changed))
