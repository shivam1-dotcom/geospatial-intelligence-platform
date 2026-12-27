"""Kafka transport. Database state commits before the group offset advances."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from time import monotonic
from typing import Any, Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from geomind.streaming.events import Event
from geomind.streaming.store import MAX_BATCH, Channel, Consumer, Delivery, check_name


class Broker(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="GEOMIND_KAFKA_",
        extra="ignore",
        hide_input_in_errors=True,
        frozen=True,
    )
    bootstrap: str = Field(
        default="127.0.0.1:19092", max_length=1024, pattern=r"^[a-zA-Z0-9_.:,-]+$"
    )
    protocol: Literal["PLAINTEXT", "SSL", "SASL_SSL"] = "PLAINTEXT"
    username: SecretStr | None = None
    password: SecretStr | None = None
    mechanism: Literal["SCRAM-SHA-256", "SCRAM-SHA-512", "PLAIN"] = "SCRAM-SHA-512"
    ca: str | None = None

    @model_validator(mode="after")
    def validate_connection(self) -> Self:
        if self.protocol == "SASL_SSL":
            if not self.username or not self.password:
                raise ValueError("Configure the Kafka SASL identity and secret together")
        elif self.username or self.password:
            raise ValueError("A credentialed broker requires SASL_SSL")
        if self.protocol == "PLAINTEXT":
            for host in self.bootstrap.split(","):
                if host.split(":")[0] not in ("127.0.0.1", "localhost", "kafka", "redpanda"):
                    raise ValueError("Use a TLS connection outside the local study network")
        return self

    def options(self) -> dict[str, Any]:
        settings = {
            "bootstrap.servers": self.bootstrap,
            "security.protocol": self.protocol,
            "client.id": "geomind",
        }
        if self.ca:
            settings["ssl.ca.location"] = self.ca
        if self.username and self.password:
            settings.update(
                {
                    "sasl.mechanism": self.mechanism,
                    "sasl.username": self.username.get_secret_value(),
                    "sasl.password": self.password.get_secret_value(),
                }
            )
        return settings


def send(broker: Broker, topic: str, events: Iterable[Event], *, timeout: float = 30) -> dict:
    from confluent_kafka import Producer

    check_name(topic)
    if not 1 <= timeout <= 300:
        raise ValueError("Choose a delivery bound in seconds")
    producer = Producer(
        broker.options()
        | {
            "enable.idempotence": True,
            "acks": "all",
            "compression.type": "lz4",
            "delivery.timeout.ms": int(timeout * 1000),
            "queue.buffering.max.kbytes": 8192,
        }
    )
    sent = 0
    problems = 0
    partitions: Counter[int] = Counter()

    def receipt(error: Any, msg: Any) -> None:
        nonlocal problems
        if error is not None:
            problems += 1
        else:
            partitions[msg.partition()] += 1

    for event in events:
        subject, _, _ = event.measurement()
        key = "|".join((event.study, event.source, event.data.kind, subject)).encode()
        data = event.wire()
        deadline = monotonic() + timeout
        while not problems and monotonic() < deadline:
            try:
                producer.produce(topic, key=key, value=data, on_delivery=receipt)
                producer.poll(0)
                sent += 1
                break
            except BufferError:
                producer.poll(0.1)
        else:
            raise RuntimeError(
                "Kafka delivery failed. Inspect the broker and replay the same source IDs."
            )
    pending = producer.flush(timeout)
    if problems or pending or sum(partitions.values()) != sent:
        raise RuntimeError("Not all Kafka records were acknowledged")
    return dict(acknowledged=sent, partitions=dict(sorted(partitions.items())))


def drain(
    broker: Broker,
    topic: str,
    sink: Consumer,
    *,
    limit: int = 10000,
    batch_size: int = 500,
    idle_s: float = 10,
    after_local_commit: Callable[[], None] | None = None,
) -> dict:
    """Bounded poll with group membership. Resume from the broker to exercise crash recovery."""
    from confluent_kafka import Consumer as Reader
    from confluent_kafka import TopicPartition

    check_name(topic)
    if not (1 <= batch_size <= MAX_BATCH and limit >= 1 and 0.1 <= idle_s <= 600):
        raise ValueError("Invalid Kafka polling policy")
    reader = Reader(
        broker.options()
        | {
            "group.id": sink.name,
            "enable.auto.commit": False,
            "enable.auto.offset.store": False,
            "auto.offset.reset": "earliest",
            "isolation.level": "read_committed",
            "session.timeout.ms": 10000,
            "partition.assignment.strategy": "range",
            "fetch.message.max.bytes": 1048576,
            "queued.max.messages.kbytes": 8192,
        }
    )
    counts: Counter[str] = Counter()
    received = 0
    commits = 0
    deadline = monotonic() + idle_s
    assigned: set[int] = set()

    def check_assignment(client: Any, partitions: list) -> None:
        assigned.clear()
        previous = client.committed(partitions, timeout=min(10, idle_s))
        if not previous or any(p.error for p in previous):
            raise RuntimeError("Cannot validate the Kafka group offsets")
        for partition in previous:
            channel = Channel(topic, "kafka", partition.partition)
            local = sink.checkpoint(channel)
            # A missing state file must not silently resume in the middle of a prior group.
            if partition.offset > local + 1:
                raise RuntimeError(
                    "Broker checkpoint is ahead of local state. Restore the sink or use a new reader."
                )
            low, high = client.get_watermark_offsets(partition, timeout=min(10, idle_s))
            if local + 1 < low or local >= high:
                raise RuntimeError(
                    "The requested offsets are outside retained history. Rebuild this study from the archive."
                )
            assigned.add(partition.partition)

    try:
        reader.subscribe([topic], on_assign=check_assignment)
        while received < limit and (remaining := deadline - monotonic()) > 0:
            messages = reader.consume(
                num_messages=min(batch_size, limit - received), timeout=min(remaining, 0.5)
            )
            if not messages:
                continue
            grouped: dict[int, list[Delivery]] = defaultdict(list)
            for msg in messages:
                partition, offset = msg.partition(), msg.offset()
                if (
                    msg.error() is not None
                    or msg.topic() != topic
                    or partition is None
                    or offset is None
                    or partition not in assigned
                ):
                    raise RuntimeError(
                        "Unverified Kafka delivery. Check the subscription before retrying."
                    )
                grouped[partition].append(Delivery(offset, msg.value() or b""))
            commits_to_send = []
            for part, batch in grouped.items():
                channel = Channel(topic, "kafka", part)
                counts.update(sink.apply(channel, batch))
                commits_to_send.append(TopicPartition(topic, part, batch[-1].offset + 1))
            if after_local_commit:
                after_local_commit()
            offsets = reader.commit(offsets=commits_to_send, asynchronous=False)
            if not offsets or any(x.error is not None for x in offsets):
                raise RuntimeError(
                    "Local state committed. Kafka acknowledgement failed, resume with the same reader."
                )
            commits += 1
            received += len(messages)
            deadline = monotonic() + idle_s
    finally:
        reader.close()
    return dict(received=received, counts=dict(counts), commits=commits, idle=received < limit)
