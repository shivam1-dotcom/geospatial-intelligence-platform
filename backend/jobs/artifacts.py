"""Bounded JSON result files in a local directory or private S3-compatible bucket."""

import hashlib
import json
from pathlib import Path
from typing import Any

from geomind.io import staged

from .queue import Result

MAX_BYTES = 16_777_216


class Artifacts:
    def __init__(self, root: Path, bucket: str | None = None, endpoint: str | None = None):
        self.root = root
        self.bucket = bucket
        self.client: Any = None
        if bucket:
            import boto3
            from botocore.config import Config

            self.client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                config=Config(
                    signature_version="s3v4",
                    connect_timeout=4,
                    read_timeout=10,
                    retries={"max_attempts": 2},
                    s3={"addressing_style": "path"},
                ),
            )

    def put(self, value: dict) -> Result:
        payload = json.dumps(value, allow_nan=False, separators=(",", ":"), sort_keys=True).encode()
        if len(payload) > MAX_BYTES:
            raise ValueError("Result exceeds storage limit")
        ref = Result(sha256=hashlib.sha256(payload).hexdigest(), bytes=len(payload))
        key = f"jobs/{ref.sha256}.json"
        if self.client:
            self.client.put_object(
                Bucket=self.bucket, Key=key, Body=payload, ContentType="application/json"
            )
        else:
            with staged(self.root / key) as tmp:
                tmp.write_bytes(payload)
        return ref

    def get(self, ref: Result) -> bytes:
        key = f"jobs/{ref.sha256}.json"
        if self.client:
            stream = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
            try:
                raw = stream.read(MAX_BYTES + 1)
            finally:
                stream.close()
        else:
            with (self.root / key).open("rb") as handle:
                raw = handle.read(MAX_BYTES + 1)
        if len(raw) != ref.bytes or hashlib.sha256(raw).hexdigest() != ref.sha256:
            raise ValueError("Stored result failed integrity check")
        return raw
